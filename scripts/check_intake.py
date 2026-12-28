"""Run the repository's contribution checks and report native first-order facts."""

from __future__ import annotations

import argparse
import ast
import json
import math
import os
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path, PurePosixPath
from typing import Any

CHECKOUT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CHECKOUT / "src"))

from os_optics_lens.canonical import is_number  # noqa: E402
from os_optics_lens.corpus import NormalizedRecord, load_corpus, original_source_path  # noqa: E402
from os_optics_lens.errors import ERROR, WARNING, Finding, finding  # noqa: E402
from os_optics_lens.normalize import configuration_views  # noqa: E402
from os_optics_lens.paraxial_aperture import calculate  # noqa: E402
from os_optics_lens.project_facts import (  # noqa: E402
    PARAXIAL_F_NUMBER_CONVENTIONS, PROJECT_BASES, _axis, _basis, _dot, _native_spectrum, is_checked_paraxial_fact,
)

ENGINE_REPOSITORY = "https://github.com/JunLin615/os-optics"
ENGINE_REF = "main"
"""The engine the check runs on: a build of branch `ENGINE_REF` of `ENGINE_REPOSITORY`, installed from Git.

The corpus follows the engine's latest `main`, not a package-index release; versions are locked against each
other only at a joint release. The intake workflow resolves the branch to one commit for all of its jobs, and
the report names the version and commit it checked with.
"""
FIRST_ORDER = {"effective_focal_length_mm": "efl_mm", "back_focal_length_mm": "bfl_mm"}
WAVELENGTH_TOLERANCE_NM = 1e-6
RELATIVE_TOLERANCE = 1e-6
ABSOLUTE_TOLERANCE_MM = 1e-7
CHECKER_FILES = {"scripts/check_intake.py", ".github/workflows/intake.yml", "maintenance/solids.json"}
"""A change to one of these files re-checks every record."""
PYPROJECT = "pyproject.toml"
PYPROJECT_METADATA_KEYS = frozenset({
    "urls", "classifiers", "description", "readme", "keywords", "authors", "maintainers", "version",
})
"""`[project]` keys that describe the distribution and cannot change how a record is interpreted."""
PACKAGE = "os_optics_lens"
PACKAGE_DIR = f"src/{PACKAGE}/"
PACKAGE_INIT = f"{PACKAGE_DIR}__init__.py"
CORPUS_SHARD = 1
"""The shard that reports corpus-level findings (corpus loading and record layout)."""
CORPUS_INPUTS = ("records/", "licenses/", "maintenance/")
CORPUS_FILES = {"LICENSE", ".gitattributes"}
"""Paths whose change makes shard `CORPUS_SHARD` report the corpus-level findings even without selected records.

So does any other changed file that a record names, such as an evidence file elsewhere.
"""
UNIT_INPUTS = CHECKER_FILES | {
    "tests/test_contribution_check.py", "tests/test_build_foundation.py",
    "acceptance/mirrorless-18mm.json",  # read when test_build_foundation is imported
}
"""A change to one of these files runs the intake unit tests."""
RECORDS_PER_SHARD = 240
"""Selected records per shard job.

Full-sweep shard jobs on ubuntu-24.04 with `--jobs 0` checked about 0.81 s per record at the median and
1.46 s per record at worst (120 shard jobs, 2026-11-27 to 2026-12-04). At the worst rate 240 records take
about 6 minutes including setup, well under the 15-minute job-time diagnostic. The 2805 records of
2026-12-05 need 12 shards.
"""
NOMINAL_F_NUMBER_FIELDS = {
    *PARAXIAL_F_NUMBER_CONVENTIONS, "nominal_f_number", "f_number", "image_space_f_number", "working_f_number",
}
DEFAULT_POINT_REL = Decimal("0.005")
"""The engine's default relative tolerance for a single-wavelength (min == max) band
(`os_optics.local.validity`, `design_point_wavelength_rel`)."""
DEFAULT_RETARDER_POINT_REL = Decimal("0.0005")
"""The engine's default for a multi-order retarder's single-wavelength band (`design_point_retarder_wavelength_rel`)."""


def resolve_commit(root: Path, base: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}"], text=True,
    ).strip()


def comparison_commit(root: Path, base: str) -> str:
    """The commit a change is compared against: the merge base of `base` and HEAD (#303), so that a branch behind
    `base` is not charged with the files `base` changed since the branch point. Without a merge base, `base` itself."""
    commit = resolve_commit(root, base)
    found = subprocess.run(["git", "-C", str(root), "merge-base", commit, "HEAD"], capture_output=True, text=True)
    return found.stdout.strip() if found.returncode == 0 and found.stdout.strip() else commit


def changed_paths(root: Path, base: str) -> set[str]:
    """The files that differ between the comparison commit of `base` and the working tree."""
    commit = comparison_commit(root, base)
    data = subprocess.check_output(["git", "-C", str(root), "diff", "--name-only", "--no-renames", "-z", commit, "--"])
    return set(data.decode("utf-8").split("\0")) - {""}


def base_text(root: Path, base: str, path: str) -> str | None:
    """The file `path` as committed at the comparison commit of `base`, or None when it is absent or unreadable."""
    try:
        commit = comparison_commit(root, base)
        data = subprocess.run(["git", "-C", str(root), "cat-file", "blob", f"{commit}:{path}"],
                              capture_output=True, check=True).stdout
        return data.decode("utf-8")
    except (subprocess.CalledProcessError, UnicodeDecodeError):
        return None


def pyproject_metadata_only(before: str | None, after: str | None) -> bool:
    """True when two pyproject.toml texts differ at most in `PYPROJECT_METADATA_KEYS` of `[project]`.

    A missing side, a parse failure or a Python without `tomllib` answers False, so the caller keeps the
    full sweep.
    """
    if before is None or after is None:
        return False
    try:
        import tomllib
    except ImportError:
        return False
    try:
        documents = [tomllib.loads(text) for text in (before, after)]
    except (tomllib.TOMLDecodeError, ValueError):
        return False
    for document in documents:
        project = document.get("project")
        if isinstance(project, dict):
            for key in PYPROJECT_METADATA_KEYS:
                project.pop(key, None)
    return documents[0] == documents[1]


def _without_version(text: str) -> str | None:
    """The module's AST dump with the string of its one `__version__ = "..."` blanked, or None without one."""
    tree = ast.parse(text)
    found = [node for node in tree.body
             if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__version__"
                                                     for t in node.targets)]
    if len(found) != 1 or len(found[0].targets) != 1 or not (
            isinstance(found[0].value, ast.Constant) and isinstance(found[0].value.value, str)):
        return None
    found[0].value = ast.Constant("")
    return ast.dump(tree)


def version_only(before: str | None, after: str | None) -> bool:
    """True when two module texts differ at most in the string their one `__version__ = "..."` assigns.

    Adding, removing or computing `__version__`, a missing side or a parse failure answers False, so the caller
    keeps the full sweep.
    """
    if before is None or after is None:
        return False
    try:
        stripped = _without_version(before)
        return stripped is not None and stripped == _without_version(after)
    except (SyntaxError, ValueError):
        return False


def package_init_version_only(root: Path, base: str | None) -> bool:
    """Whether the package `__init__.py` differs from `base` only in `__version__`."""
    if base is None:
        return False
    try:
        after = (root / PACKAGE_INIT).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return version_only(base_text(root, base, PACKAGE_INIT), after)


_CLOSURE_PROBE = r"""
import ast, importlib, importlib.util, json, sys
script, package = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("_lens_intake_closure_probe", script)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def ours(name):
    return name == package or name.startswith(package + ".")

def imported_names(path, package_name):
    tree = ast.parse(open(path, "rb").read(), path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = (package_name or "").split(".")
                parent = ".".join(parts[:len(parts) - node.level + 1])
                target = f"{parent}.{node.module}" if node.module else parent
            else:
                target = node.module or ""
            yield target
            yield from (f"{target}.{alias.name}" for alias in node.names if alias.name != "*")

scanned = set()
while True:
    pending = [(script, None)] if script not in scanned else []
    pending += [(m.__file__, m.__package__) for name, m in list(sys.modules.items())
                if ours(name) and getattr(m, "__file__", None) and m.__file__ not in scanned]
    if not pending:
        break
    for path, package_name in pending:
        scanned.add(path)
        for name in imported_names(path, package_name):
            if not ours(name) or name in sys.modules:
                continue
            try:
                found = importlib.util.find_spec(name) is not None
            except (ImportError, ValueError):
                found = False  # an attribute imported from a module, not a submodule
            if found:
                importlib.import_module(name)
print(json.dumps(sorted({m.__file__ for name, m in sys.modules.items()
                          if ours(name) and getattr(m, "__file__", None)})))
"""


def import_closure(script: Path, package: str, root: Path) -> frozenset[str] | None:
    """Root-relative paths of the `package` modules that running `script` can load, or None if unknown.

    A fresh interpreter imports `script`, then follows every `package` import statement in it and in each
    loaded module, including imports inside functions, until no new module appears.
    """
    try:
        output = subprocess.run([sys.executable, "-I", "-c", _CLOSURE_PROBE, str(script), package],
                                capture_output=True, check=True, text=True, timeout=120).stdout
        files = json.loads(output)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    paths = set()
    for name in files:
        try:
            paths.add(Path(name).resolve().relative_to(root.resolve()).as_posix())
        except ValueError:
            return None
    return frozenset(paths) or None


@lru_cache(maxsize=None)
def intake_closure() -> frozenset[str] | None:
    """Checkout-relative paths of the os_optics_lens modules this check can execute, or None if unknown.

    The closure is computed from the checked-out code each time the check runs, so it follows modules
    as they are added, split or reorganized.
    """
    closure = import_closure(Path(__file__).resolve(), PACKAGE, CHECKOUT)
    return closure if closure is not None and f"{PACKAGE_DIR}__init__.py" in closure else None


def _string_segments(path: Path) -> set[str]:
    segments = set()
    for node in ast.walk(ast.parse(path.read_bytes(), str(path))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            segments.update(node.value.replace("\\", "/").split("/"))
    return segments


def package_data_read(path: str, closure: frozenset[str]) -> bool:
    """Whether the intake check may read the package data file `path` (a non-Python file).

    Conservatively, every file directly in the package directory counts, and so does a file whose
    top-level package subdirectory is named by a string literal in a module of the intake closure.
    """
    relative = PurePosixPath(path).relative_to(PACKAGE_DIR)
    if len(relative.parts) == 1:
        return True
    try:
        literals = set().union(*(_string_segments(CHECKOUT / module) for module in closure))
    except (OSError, SyntaxError, ValueError):
        return True
    return relative.parts[0] in literals


def full_sweep_reason(paths: set[str] | None, root: Path = CHECKOUT, base: str | None = None) -> str | None:
    """Why every record must be checked for this change, or None when the changed records suffice.

    - no comparison base, or a change to the check itself (`CHECKER_FILES`);
    - a pyproject.toml change outside the metadata-only `[project]` keys, compared against `base`;
    - a change to a module of `intake_closure()` or to package data that closure can read, except a change
      of the package `__init__.py` that only sets another `__version__`, compared against `base`.
    """
    if paths is None:
        return "no comparison base"
    for path in sorted(paths & CHECKER_FILES):
        return f"{path} changed"
    if PYPROJECT in paths:
        try:
            after = (root / PYPROJECT).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            after = None
        before = base_text(root, base, PYPROJECT) if base is not None else None
        if not pyproject_metadata_only(before, after):
            return f"{PYPROJECT} changed beyond [project] metadata"
    package_paths = sorted(path for path in paths if path.startswith(PACKAGE_DIR))
    if package_paths:
        closure = intake_closure()
        if closure is None:
            return "the intake import closure could not be determined"
        for path in package_paths:
            if path.endswith(".py"):
                if path == PACKAGE_INIT and package_init_version_only(root, base):
                    continue
                if path in closure:
                    return f"{path} is imported by the intake check"
            elif package_data_read(path, closure):
                return f"{path} is package data the intake check may read"
    return None


def selected_records(records: list[NormalizedRecord], paths: set[str] | None, *,
                     root: Path = CHECKOUT, base: str | None = None) -> list[NormalizedRecord]:
    if full_sweep_reason(paths, root, base) is not None:
        return records
    return changed_records(records, paths)


def changed_records(records: list[NormalizedRecord], paths: set[str]) -> list[NormalizedRecord]:
    changed_directories = {PurePosixPath(path).parent.as_posix() for path in paths}
    return [record for record in records if (
        PurePosixPath(record.file).parent.as_posix() in changed_directories
        or original_source_path(record.record_id) in paths
        or record.project_path in paths
        or any(ref.path in paths for ref in record.evidence_refs)
    )]


def corpus_check(paths: set[str] | None, full_sweep: str | None, root: Path = CHECKOUT) -> bool:
    """Whether shard `CORPUS_SHARD` must run to report corpus-level findings for this change.

    Besides `CORPUS_INPUTS` and `CORPUS_FILES`, a changed file that a record names counts: a record whose
    evidence file broke fails to load, so `changed_records` cannot select it.
    """
    if paths is None or full_sweep is not None:
        return True
    if any(path.startswith(CORPUS_INPUTS) or path in CORPUS_FILES for path in paths):
        return True
    for record in (root / "records").glob("*/*/record.json"):
        text = record.read_text(encoding="utf-8", errors="replace")
        if any(path in text for path in paths):
            return True
    return False


def shard_count(selected: int, corpus_check: bool) -> int:
    """Shard jobs for `selected` records: none when nothing is selected and no corpus-level check is due."""
    if selected == 0 and not corpus_check:
        return 0
    return max(1, math.ceil(selected / RECORDS_PER_SHARD))


def unit_reason(paths: set[str] | None, full_sweep: str | None, root: Path = CHECKOUT,
                base: str | None = None) -> str | None:
    """Why the intake unit tests must run for this change, or None when they need not."""
    if paths is None:
        return "no comparison base"
    if full_sweep is not None:
        return full_sweep
    for path in sorted(paths & UNIT_INPUTS):
        return f"{path} changed"
    for path in sorted(paths):
        # The unit tests also import the retrieval modules (build, query, store).
        if path.startswith(PACKAGE_DIR) and path.endswith(".py"):
            if path == PACKAGE_INIT and package_init_version_only(root, base):
                continue
            return f"{path} changed"
    return None


def plan(root: Path, paths: set[str] | None, base: str | None) -> dict[str, Any]:
    """The jobs the intake workflow runs for this change: shard count, matrix and whether unit tests run."""
    corpus = load_corpus(root)
    reason = full_sweep_reason(paths, root, base)
    selected = len(corpus.records) if reason is not None else len(changed_records(corpus.records, paths))
    corpus_level = corpus_check(paths, reason, root)
    shards = shard_count(selected, corpus_level)
    unit = unit_reason(paths, reason, root, base)
    return {
        "base": comparison_commit(root, base) if base is not None else None,
        "full_sweep": reason, "corpus_records": len(corpus.records), "records": selected,
        "corpus_check": corpus_level, "records_per_shard": RECORDS_PER_SHARD,
        "shards": shards, "matrix": list(range(1, shards + 1)),
        "unit": unit is not None, "unit_reason": unit,
    }


def print_plan(result: dict[str, Any]) -> None:
    records, shards = result["records"], result["shards"]
    print(f"Lens intake plan: {records} record{'s' * (records != 1)} selected, "
          f"{shards} shard{'s' * (shards != 1)}; unit tests: {'yes' if result['unit'] else 'no'}.")
    if result["full_sweep"]:
        print(f"Checking every record: {result['full_sweep']}.")
    if result["corpus_check"] and not records:
        print("Shard 1 reports the corpus-level findings.")
    if result["unit_reason"]:
        print(f"Unit tests: {result['unit_reason']}.")


def parse_shard(text: str) -> tuple[int, int]:
    index, sep, count = text.partition("/")
    try:
        shard = int(index), int(count)
    except ValueError:
        shard = (0, 0)
    if not sep or not 1 <= shard[0] <= shard[1]:
        raise argparse.ArgumentTypeError("use K/N with 1 <= K <= N, for example 2/8")
    return shard


def shard_records(records: list[NormalizedRecord], index: int, count: int) -> list[NormalizedRecord]:
    """Shard `index` of `count`: the selected records at 1-based positions index, index+count, index+2*count, ...

    Positions follow the record-ID order of the selection, so the shards are disjoint, cover the
    selection, differ in size by at most one and depend only on the selected set.
    """
    ordered = sorted(records, key=lambda record: record.record_id)
    return ordered[index - 1::count]


def duplicate_projects(records: list[NormalizedRecord], selected: set[str]) -> list[Finding]:
    by_digest: dict[str, list[NormalizedRecord]] = defaultdict(list)
    for record in records:
        by_digest[record.project_sha256].append(record)
    problems = []
    for copies in by_digest.values():
        if len(copies) < 2:
            continue
        for record in copies:
            if record.record_id in selected:
                other_ids = ", ".join(item.record_id for item in copies if item is not record)
                problems.append(finding(ERROR, "DUPLICATE_PROJECT", record.record_id, record.file,
                                        "native_project.sha256", f"Identical Project already appears in {other_ids}."))
    return problems


def compare_first_order(record: NormalizedRecord, configuration_id: str | None,
                        results: list[dict[str, Any]]) -> list[Finding]:
    view = next((view for view in record.views if view.configuration_id == configuration_id), None)
    if view is None:
        return []
    primary = view.view.get("spectrum", {}).get("primary_wavelength_nm")
    if primary is None and configuration_id is None:
        primary = record.record.get("spectrum", {}).get("primary_wavelength_nm")
    fields = {f"first_order.{name}": name for name in FIRST_ORDER}
    problems = []
    for item in record.facts[view.configuration_key]:
        name = fields.get(item["fact_key"])
        value = item["value_num"]
        if name is None or item["basis_class"] != "ENGINE_COMPUTED" or not is_number(value):
            continue
        conditions = json.loads(item["conditions_json"] or "{}")
        wavelength = conditions.get("wavelength_nm")
        if wavelength is None:
            wavelength = results[0]["wavelength_nm"] if len(results) == 1 else primary
        field = item["json_path"]
        if configuration_id is not None:
            field = f"configuration {configuration_id}: {field}"
        sample = next((sample for sample in results if is_number(wavelength) and math.isclose(
            sample["wavelength_nm"], wavelength, rel_tol=0, abs_tol=WAVELENGTH_TOLERANCE_NM,
        )), None)
        if sample is None or name not in sample:
            problems.append(finding(ERROR, "FIRST_ORDER_UNCONFIRMED", record.record_id, record.file, field,
                                    f"No native result at the declared vacuum wavelength ({wavelength} nm). "
                                    "Correct the conditions or omit the claim."))
        elif not math.isclose(sample[name], value, rel_tol=RELATIVE_TOLERANCE, abs_tol=ABSOLUTE_TOLERANCE_MM):
            problems.append(finding(ERROR, "FIRST_ORDER_MISMATCH", record.record_id, record.file, field,
                                    f"Stored value differs from the Engine result at {sample['wavelength_nm']} nm.",
                                    expected=sample[name], actual=value))
    return problems


def native_first_order(project: Any, payload: dict[str, Any], configuration_id: str | None,
                       paraxial_analysis: Any) -> list[dict[str, Any]]:
    components = payload["components"]
    train = [c for c in components if c.get("optical_role") in ("lens", "filter")]
    if not train:
        return []
    if len(train) > 1:
        # Use configured poses. A lens can face backwards and the design axis need not be world +Z.
        # The Engine checks coaxiality, vertex order and consistency with the illuminating sources.
        axis = _axis(train[0]["nominal_pose"])
        if axis is None:
            return []
        for source in components:
            if source.get("source_model"):
                direction = _axis(source["nominal_pose"])
                if direction and abs(_dot(axis, direction)) > 1 - 1e-9:
                    axis = direction
                    break
        train.sort(key=lambda c: _dot(c["nominal_pose"]["position_mm"], axis))
    lenses = [c["instance_id"] for c in train]
    wavelengths = _native_spectrum(payload, None).get("sampling_wavelengths_nm", [])
    results = []
    for wavelength in wavelengths:
        request = {"components": lenses, "wavelength_nm": wavelength}
        if configuration_id is not None:
            request["configuration_id"] = configuration_id
        analysis = paraxial_analysis(project, request)
        row = {"wavelength_nm": wavelength}
        if analysis["ok"]:
            row.update({name: analysis["system"][key] for name, key in FIRST_ORDER.items()
                        if is_number(analysis["system"].get(key))})
        else:
            row["unconfirmed"] = analysis["error"]
        results.append(row)
    return results


FLUSH_STOP_WARNING_REL = 0.01
"""Relative f-number change at or above which `FLUSH_STOP_LIMITS_ENGINE_CONE` warns (#302). A smaller change stays
in the report as the sample's `flush_stop_limit`."""


def flush_stop_warnings(record: NormalizedRecord, configuration_id: str | None, report: dict) -> list[Finding]:
    """Warn once per aperture fact and stop plate where a plate that ends at its opening would set a cone slower by at
    least `FLUSH_STOP_WARNING_REL` in the Engine's trace, naming each wavelength sample and the largest change."""
    prefix = f"configuration {configuration_id}: " if configuration_id is not None else ""
    groups: dict[tuple[str, str], list[dict]] = {}
    for sample in report.get("samples", []):
        limit = sample.get("flush_stop_limit")
        if limit is not None:
            groups.setdefault((sample["fact"], limit["limiting_aperture"]), []).append(sample)
    problems = []
    for (fact, plate), samples in groups.items():
        changes = [abs(s["flush_stop_limit"]["value"] - s["data"]["value"]) / abs(s["data"]["value"]) for s in samples]
        largest = max(range(len(samples)), key=changes.__getitem__)
        if changes[largest] < FLUSH_STOP_WARNING_REL:
            continue
        worst = samples[largest]
        wavelengths = ", ".join(str(s["data"]["conditions"]["wavelength_nm"]) for s in samples)
        problems.append(finding(
            WARNING, "FLUSH_STOP_LIMITS_ENGINE_CONE", record.record_id, record.file, f"{prefix}aperture.{fact}",
            f"At {wavelengths} nm stop {plate} ends at its opening and the Engine does not follow a pupil ray outside "
            f"it. The largest change is at {worst['data']['conditions']['wavelength_nm']} nm: the admitted cone gives "
            f"{worst['data']['value']:.4g} (limited at {worst['limiting_aperture']}) and the plate "
            f"{worst['flush_stop_limit']['value']:.4g} ({changes[largest]:.1%}). Extend the plate beyond its opening if "
            "it is meant to block light, or size the opening to the admitted pupil."))
    return problems


def check_aperture(record: NormalizedRecord, configuration_id: str | None, raw_view: dict,
                   report: dict, require_fact: bool) -> list[Finding]:
    aperture = raw_view.get("aperture") or {}
    prefix = f"configuration {configuration_id}: " if configuration_id is not None else ""
    nominal = {key: fact["value"] for key, fact in aperture.items() if key in NOMINAL_F_NUMBER_FIELDS
               and isinstance(fact, dict) and _basis(fact.get("basis")) == "SOURCE_STATED"
               and is_number(fact.get("value")) and fact["value"] > 0}
    if nominal:
        report["nominal_f_numbers"] = nominal
    samples = report.get("samples", [])
    comparisons = []
    for key, value in nominal.items():
        declared = aperture[key].get("conditions")
        if not isinstance(declared, dict):
            continue
        for sample in samples:
            data = sample["data"]
            comparable = {k: v for k, v in data["conditions"].items() if k != "method"}
            if comparable.keys() <= declared.keys() and same_aperture_conditions(
                comparable, {k: declared[k] for k in comparable},
            ):
                comparisons.append({"nominal_field": key, "fact": sample["fact"], "conditions": comparable,
                                    "nominal": value, "computed": data["value"]})
    if comparisons:
        report["nominal_comparisons"] = comparisons
    indexed = {item["fact_key"]: item for item in record.facts.get(configuration_id or "", ())
               if is_number(item["value_num"]) and item["eligible_for"] != "DISCOVERY_ONLY"}
    problems = []
    verified = set()
    for key in PARAXIAL_F_NUMBER_CONVENTIONS:
        fact = aperture.get(key)
        if not isinstance(fact, dict) or _basis(fact.get("basis")) not in PROJECT_BASES:
            continue
        field = f"{prefix}aperture.{key}"
        sample = None
        fact_key = f"aperture.{key}"
        if fact_key in indexed and is_checked_paraxial_fact(fact_key, fact):
            conditions = fact["conditions"]
            sample = next((s for s in samples if s["fact"] == key
                           and same_aperture_conditions(s["data"]["conditions"], conditions)), None)
        if sample is None:
            problems.append(finding(ERROR, "PARAXIAL_F_NUMBER_UNCONFIRMED", record.record_id, record.file, field,
                                    "No searchable native f-number under these conditions. "
                                    "Use a supported paraxial_aperture sample from the report or omit the value."))
        elif not math.isclose(sample["data"]["value"], fact["value"], rel_tol=RELATIVE_TOLERANCE, abs_tol=1e-8):
            problems.append(finding(ERROR, "PARAXIAL_F_NUMBER_MISMATCH", record.record_id, record.file, field,
                                    "The stored f-number differs from the admitted paraxial cone of the native Project.",
                                    expected=sample["data"]["value"], actual=fact["value"]))
        else:
            verified.add(key)
    if require_fact and nominal and samples and not verified and not problems:
        key = samples[0]["fact"]
        problems.append(finding(ERROR, "PARAXIAL_F_NUMBER_REQUIRED", record.record_id, record.file,
                                f"{prefix}aperture.{key}",
                                "The Project has a supported f-number calculation. Store its per-configuration "
                                "paraxial_aperture sample under the matching aperture field."))
    return problems


def same_aperture_conditions(expected: dict, actual: dict) -> bool:
    if expected.keys() != actual.keys():
        return False
    for key, value in expected.items():
        other = actual[key]
        if key in ("wavelength_nm", "object_distance_mm"):
            tolerance = WAVELENGTH_TOLERANCE_NM if key == "wavelength_nm" else ABSOLUTE_TOLERANCE_MM
            if not is_number(other) or not math.isclose(value, other, rel_tol=0, abs_tol=tolerance):
                return False
        elif value != other:
            return False
    return True


def engine_decimal(value: Any) -> Decimal:
    """A wavelength as the engine compares it: the decimal of the float's shortest repr."""
    return Decimal(repr(float(value)))


def source_lines(source_model: Any, field: str) -> list[tuple[str, Decimal]]:
    """(field path, wavelength) for every line a native source model emits."""
    if not isinstance(source_model, dict):
        return []
    lines = []
    if is_number(source_model.get("wavelength_nm")):
        lines.append((f"{field}.wavelength_nm", engine_decimal(source_model["wavelength_nm"])))
    spectral = source_model.get("spectral_lines")
    for index, line in enumerate(spectral if isinstance(spectral, list) else []):
        if isinstance(line, dict) and is_number(line.get("wavelength_nm")):
            lines.append((f"{field}.spectral_lines[{index}].wavelength_nm", engine_decimal(line["wavelength_nm"])))
    return lines


def is_number_text(value: Any) -> bool:
    try:
        return Decimal(str(value)).is_finite() and not isinstance(value, bool)
    except ArithmeticError:
        return False


def in_band(band: dict[str, Any], wavelength: Decimal, point_rel: Decimal) -> bool:
    low, high = Decimal(str(band["min_nm"])), Decimal(str(band["max_nm"]))
    if low <= wavelength <= high:
        return True
    return low == high and abs(wavelength - low) <= point_rel * low


def point_tolerance(design_point: Any, key: str, default: Decimal) -> Decimal:
    """The `numerical_settings.design_point` tolerance `key`: `default` when absent or null, the value when the engine
    reads it as a number in [0, 1) (a number or numeric text, not a bool), and otherwise 0, an exact match: the
    strictest reading of a value the engine refuses, which it reports as a refused Project."""
    value = design_point.get(key) if isinstance(design_point, dict) else None
    if value is None:
        return default
    try:
        number = Decimal(str(value)) if isinstance(value, (int, float, str)) and not isinstance(value, bool) else None
    except ArithmeticError:
        number = None
    return number if number is not None and number.is_finite() and 0 <= number < 1 else Decimal(0)


def band_tolerance(model: dict[str, Any], wavelength_rel: Decimal, retarder_rel: Decimal) -> Decimal:
    """The relative tolerance within which the engine matches a single-wavelength `valid_band_nm` of a declared model
    (`os_optics.local.validity.wavelength_tolerance` without a coating): `retarder_rel` for a multi-order retarder (a
    `POLARIZATION_ELEMENT` with `retardance_waves` and without the `RETARDANCE_INVERSE_WAVELENGTH` approximation),
    else `wavelength_rel`. The engine's exact match for filters keys on a catalog product's category, which a declared
    model does not have."""
    approximations = model.get("approximations")
    if (model.get("model_kind") == "POLARIZATION_ELEMENT" and model.get("retardance_waves") is not None
            and "RETARDANCE_INVERSE_WAVELENGTH" not in (approximations if isinstance(approximations, list) else [])):
        return retarder_rel
    return wavelength_rel


def design_point_of(document: dict[str, Any]) -> dict[str, Any]:
    """The `numerical_settings.design_point` block of a Project or configuration, or an empty one."""
    settings = document.get("numerical_settings")
    point = settings.get("design_point") if isinstance(settings, dict) else None
    return point if isinstance(point, dict) else {}


def band_violations(project: dict[str, Any]) -> list[dict[str, Any]]:
    """Each source line, in a source state the engine runs, that lies outside a declared optical-model band.

    The engine runs the base Project when it has no configurations, and otherwise each configuration: the base sources
    with the configuration's `source_models` in place of theirs. Every declared band counts, whatever its status and
    whether or not that state's light reaches the model, so this is a superset of the engine's run check
    (`MODEL_WAVELENGTH_OUTSIDE_BAND`), which stays authoritative. It reads only the bands of declared optical models, not
    those of catalog products or coatings. A single-wavelength band admits the engine's tolerance (`band_tolerance`)
under the design point of that state: the Project's, with a configuration's own `numerical_settings.design_point`
values in place of the Project's where it states them, as `merge_numerical_settings` does."""
    base_point = design_point_of(project)
    components = [c for c in project.get("components", []) if isinstance(c, dict)]
    base = {c.get("instance_id"): (f"components[{i}].source_model", c.get("source_model"))
            for i, c in enumerate(components) if isinstance(c.get("source_model"), dict)}
    configurations = project.get("configurations")
    configurations = [c for c in configurations if isinstance(c, dict)] if isinstance(configurations, list) else []
    states = [] if configurations else [(base, base_point)]
    for ci, configuration in enumerate(project.get("configurations") or []):
        if not isinstance(configuration, dict):
            continue
        point = dict(base_point)
        point.update({key: value for key, value in design_point_of(configuration).items() if value is not None})
        replaced = dict(base)
        for si, entry in enumerate(configuration.get("source_models") or []):
            if isinstance(entry, dict) and isinstance(entry.get("source_model"), dict):
                replaced[entry.get("instance_id")] = (f"configurations[{ci}].source_models[{si}].source_model",
                                                     entry["source_model"])
        states.append((replaced, point))
    bands = []
    for entry in project.get("optical_models", []):
        model = entry.get("model") if isinstance(entry, dict) else None
        band = model.get("valid_band_nm") if isinstance(model, dict) else None
        if isinstance(band, dict) and is_number_text(band.get("min_nm")) and is_number_text(band.get("max_nm")):
            bands.append((entry.get("model_id"), band, model))
    violations, seen = [], set()
    for sources, point in states:
        wavelength_rel = point_tolerance(point, "single_wavelength_rel", DEFAULT_POINT_REL)
        retarder_rel = point_tolerance(point, "multi_order_retarder_rel", DEFAULT_RETARDER_POINT_REL)
        for instance_id, (field, model) in sources.items():
            for line_field, wavelength in source_lines(model, field):
                for model_id, band, band_model in bands:
                    point_rel = band_tolerance(band_model, wavelength_rel, retarder_rel)
                    key = (line_field, model_id)
                    if key in seen or in_band(band, wavelength, point_rel):
                        continue
                    seen.add(key)
                    violations.append({
                        "field": line_field, "instance_id": instance_id, "wavelength_nm": wavelength,
                        "model_id": model_id, "min_nm": Decimal(str(band["min_nm"])),
                        "max_nm": Decimal(str(band["max_nm"])),
                    })
    return violations


AIR_LINES_NM = {Decimal("486.1327"): "F", Decimal("587.5618"): "d", Decimal("656.2725"): "C"}
"""The air F, d and C wavelengths. A source wavelength is a vacuum wavelength, so no source emits one (#154)."""


def air_line_sources(project: dict[str, Any]) -> list[dict[str, Any]]:
    """Each source line, in the base Project or a configuration's source models, set to an air F, d or C value."""
    models = [(c.get("instance_id"), f"components[{i}].source_model", c.get("source_model"))
              for i, c in enumerate(project.get("components") or []) if isinstance(c, dict)]
    for ci, configuration in enumerate(project.get("configurations") or []):
        for si, entry in enumerate((configuration.get("source_models") or []) if isinstance(configuration, dict) else []):
            if isinstance(entry, dict):
                models.append((entry.get("instance_id"), f"configurations[{ci}].source_models[{si}].source_model",
                               entry.get("source_model")))
    return [{"field": line_field, "instance_id": instance_id, "wavelength_nm": wavelength,
             "line": AIR_LINES_NM[wavelength]}
            for instance_id, field, model in models
            for line_field, wavelength in source_lines(model, field) if wavelength in AIR_LINES_NM]


CONIC_SLIP_LIMIT = Decimal("1e-6")
"""A conic constant this small (but not zero) has no visible optical effect: a likely column slip (#157, #210)."""


def conic_slips(project: dict[str, Any]) -> list[dict[str, Any]]:
    """Each surface of a declared surface model whose nonzero `conic` equals one of its own `aspheric_coefficients` or
    is smaller in magnitude than `CONIC_SLIP_LIMIT`: the signature of an aspheric term transcribed into the conic column.
    Such a conic passes the engine because it barely changes the surface."""
    slips = []
    for mi, entry in enumerate(project.get("optical_models") or []):
        model = entry.get("model") if isinstance(entry, dict) else None
        surfaces = model.get("surfaces") if isinstance(model, dict) else None
        for si, surface in enumerate(surfaces if isinstance(surfaces, list) else []):
            if not isinstance(surface, dict) or not is_number_text(surface.get("conic")):
                continue
            conic = Decimal(str(surface["conic"]))
            terms = surface.get("aspheric_coefficients")
            terms = [Decimal(str(t)) for t in terms if is_number_text(t)] if isinstance(terms, list) else []
            if conic == 0:
                continue
            reason = ("equals aspheric coefficient A{}".format(4 + 2 * terms.index(conic)) if conic in terms
                      else f"is nonzero but smaller in magnitude than {CONIC_SLIP_LIMIT}"
                      if abs(conic) < CONIC_SLIP_LIMIT else None)
            if reason:
                slips.append({"field": f"optical_models[{mi}].model.surfaces[{si}].conic",
                              "model_id": entry.get("model_id"), "surface_id": surface.get("surface_id"),
                              "conic": conic, "reason": reason})
    return slips


ENVELOPE_TOLERANCE_MM = 1e-6
"""The engine's distance tolerance for a member reaching outside its unit's envelope (`optical_solids.checks`)."""
SAG_SAMPLES = 512
"""Radial samples per surface before the extremes are refined."""


def _even_asphere_sag(surface: dict[str, Any], radius: float) -> float | None:
    """The sag of a conic or even-asphere surface at `radius` (A4, A6, ... on r^4, r^6, ...), or None beyond the conic's
    reach."""
    sag = 0.0
    if surface.get("radius_mm") is not None:
        curvature = 1.0 / float(surface["radius_mm"])
        conic = float(surface.get("conic") or 0)
        root = 1.0 - (1.0 + conic) * curvature * curvature * radius * radius
        if root < 0:
            return None
        sag = curvature * radius * radius / (1.0 + math.sqrt(root))
    for index, term in enumerate(surface.get("aspheric_coefficients") or ()):
        sag += float(term) * radius ** (4 + 2 * index)
    return sag


def _sag_extremes(surface: dict[str, Any], reach: float) -> tuple[float, float] | None:
    """The smallest and largest sag over radii 0 to `reach`: the larger of `SAG_SAMPLES` samples, refined by a
    golden-section search between the neighbours of each extreme sample. None when a sample has no sag."""
    radii = [reach * i / SAG_SAMPLES for i in range(SAG_SAMPLES + 1)]
    values = [_even_asphere_sag(surface, r) for r in radii]
    if any(v is None for v in values):
        return None
    found = []
    for sign in (1.0, -1.0):
        best = max(range(len(values)), key=lambda i: sign * values[i])
        low, high = radii[max(best - 1, 0)], radii[min(best + 1, SAG_SAMPLES)]
        value = sign * values[best]
        ratio = (math.sqrt(5) - 1) / 2
        for _ in range(60):
            a, b = high - ratio * (high - low), low + ratio * (high - low)
            fa, fb = (sign * _even_asphere_sag(surface, x) for x in (a, b))  # inside the sampled reach
            value = max(value, fa, fb)
            if fa >= fb:
                high = b
            else:
                low = a
        found.append(sign * value)
    return found[1], found[0]


PLAIN_PROFILE = frozenset({"surface_id", "vertex_z_mm", "radius_mm", "conic", "aspheric_coefficients",
                           "clear_radius_mm", "edge_radius_mm", "coating_id", "traced", "status"})
"""The surface fields of a rotationally symmetric conic or even asphere centred on the axis."""


def outline_corner(model: dict[str, Any]) -> float | None:
    """The corner radius sqrt(hx^2 + hy^2) of a model's rectangular `edge_half_widths_mm` outline, or None (#298). A
    surface without its own edge reaches the element outline, and a rotationally symmetric sag takes every radius from
    0 to the corner over a centred rectangle."""
    widths = model.get("edge_half_widths_mm")
    if not (isinstance(widths, list) and len(widths) == 2 and all(map(is_number_text, widths))):
        return None
    return math.hypot(float(widths[0]), float(widths[1])) or None


def envelope_overshoots(project: dict[str, Any]) -> list[dict[str, Any]]:
    """Each member surface of a compound unit whose sag reaches past the unit envelope's `z_min_mm` or `z_max_mm` by
    more than `ENVELOPE_TOLERANCE_MM`, without the engine (#248).

    It reads members placed on the unit axis without rotation, and their surface models' rotationally symmetric conic
    and even-asphere surfaces, over the radius each surface reaches: its `edge_radius_mm`, else the model's outline (the
    model's `edge_radius_mm`, or the corner radius of its rectangular `edge_half_widths_mm`), else its clear radius. The engine's optical-solids check (`MEMBER_OUTSIDE_ENVELOPE`) samples the whole member body and
    stays authoritative; this finds an axial overshoot of a surface it reads to well under a nanometre."""
    models = {entry.get("model_id"): entry.get("model") for entry in project.get("optical_models") or []
              if isinstance(entry, dict) and isinstance(entry.get("model"), dict)}
    overshoots = []
    for ui, entry in enumerate(project.get("optical_models") or []):
        unit = entry.get("model") if isinstance(entry, dict) else None
        envelope = unit.get("envelope") if isinstance(unit, dict) and unit.get("model_kind") == "COMPOUND" else None
        if not (isinstance(envelope, dict) and is_number_text(envelope.get("z_min_mm"))
                and is_number_text(envelope.get("z_max_mm"))):
            continue
        z_min, z_max = float(envelope["z_min_mm"]), float(envelope["z_max_mm"])
        for member in unit.get("members") or []:
            pose = member.get("pose") if isinstance(member, dict) else None
            position = pose.get("position_mm") if isinstance(pose, dict) else None
            model = models.get(member.get("model_id")) if isinstance(member, dict) else None
            if (not isinstance(position, list) or len(position) != 3 or not all(map(is_number, position))
                    or position[0] or position[1] or pose.get("quaternion_wxyz", [1, 0, 0, 0]) != [1, 0, 0, 0]
                    or not isinstance(model, dict) or model.get("model_kind") != "SURFACE_SEQUENCE"):
                continue
            for surface in model.get("surfaces") or []:
                if not isinstance(surface, dict) or not set(surface) <= PLAIN_PROFILE:
                    continue
                reach = (surface.get("edge_radius_mm") or model.get("edge_radius_mm") or outline_corner(model)
                         or surface.get("clear_radius_mm"))
                if not (is_number_text(reach) and is_number_text(surface.get("vertex_z_mm", 0))
                        and all(map(is_number_text, [surface.get("radius_mm", 0), surface.get("conic", 0),
                                                     *(surface.get("aspheric_coefficients") or ())]))):
                    continue
                extremes = _sag_extremes(surface, float(reach))
                if extremes is None:
                    continue
                offset = float(position[2]) + float(surface.get("vertex_z_mm") or 0)
                for plane, limit, reached in (("z_min_mm", z_min, offset + extremes[0]),
                                              ("z_max_mm", z_max, offset + extremes[1])):
                    beyond = limit - reached if plane == "z_min_mm" else reached - limit
                    if beyond > ENVELOPE_TOLERANCE_MM:
                        overshoots.append({"field": f"optical_models[{ui}].model.envelope.{plane}",
                                           "unit_id": entry.get("model_id"), "member_id": member.get("member_id"),
                                           "surface_id": surface.get("surface_id"), "plane": plane,
                                           "limit_mm": limit, "reached_mm": reached, "beyond_mm": beyond})
    return overshoots


def check_surface_geometry(record: NormalizedRecord) -> list[Finding]:
    """A warning for each likely conic column slip and an error for each member surface outside its unit envelope."""
    try:
        project = json.loads(record.project_bytes)
    except ValueError:
        return []  # the corpus loader reports an unreadable Project
    if not isinstance(project, dict):
        return []
    return [finding(WARNING, "CONIC_SUSPECT", record.record_id, record.project_path, item["field"],
                    f"Surface {item['surface_id']} of optical model {item['model_id']} has conic {item['conic']}, "
                    f"which {item['reason']}. Check the source table for an aspheric term read as the conic.")
            for item in conic_slips(project)] + [
        finding(ERROR, "MEMBER_SAG_OUTSIDE_ENVELOPE", record.record_id, record.project_path, item["field"],
                f"Surface {item['surface_id']} of member {item['member_id']} reaches {item['reached_mm']:.9f} mm, "
                f"{item['beyond_mm'] * 1e6:.1f} nm beyond the envelope's {item['plane']} {item['limit_mm']:g} mm of "
                f"unit {item['unit_id']}. Move the envelope plane and its port out to the surface extreme.")
            for item in envelope_overshoots(project)]


def check_model_bands(record: NormalizedRecord) -> list[Finding]:
    """A finding for each native source line outside one of the Project's declared optical-model bands, and for each
    source line set to an air F, d or C wavelength."""
    try:
        project = json.loads(record.project_bytes)
    except ValueError:
        return []  # the corpus loader reports an unreadable Project
    if not isinstance(project, dict):
        return []
    return [finding(ERROR, "SOURCE_OUTSIDE_MODEL_BAND", record.record_id, record.project_path, item["field"],
                    f"Source {item['instance_id']} emits {item['wavelength_nm']} nm, outside the "
                    f"{item['min_nm']}-{item['max_nm']} nm band of optical model {item['model_id']}. The engine "
                    "reports that light outside the model's scope.")
            for item in band_violations(project)] + [
        finding(ERROR, "SOURCE_AIR_LINE", record.record_id, record.project_path, item["field"],
                f"Source {item['instance_id']} emits {item['wavelength_nm']} nm, the air {item['line']} line. The "
                "engine reads source wavelengths as vacuum wavelengths; convert the air line to vacuum.")
        for item in air_line_sources(project)]


def check_plate(record: NormalizedRecord, stops: list[dict]) -> list[Finding]:
    """The plate can block rays even when a different aperture limits the axial cone."""
    design = record.record.get("design")
    validity = design.get("aperture_validity") if isinstance(design, dict) else None
    if not isinstance(validity, dict) or len(stops) > 1:
        return []
    flags = ("stop_blocks_light", "eligible_for_stop_dependent_evaluation")
    state = validity.get("state")
    field = "design.aperture_validity"
    if not stops:
        claims = [key for key in flags if validity.get(key) is True]
        if (isinstance(state, str) and state.upper() != "NO_STOP") or claims:
            return [finding(ERROR, "STOP_STATE_WITHOUT_STOP", record.record_id, record.file, field,
                            f"State {state!r} conflicts with a Project that declares no APERTURE_STOP model. "
                            "Use state NO_STOP with stop_blocks_light and eligible_for_stop_dependent_evaluation "
                            "false, or model the stop.")]
        return []
    opening, edge = (stops[0].get(key) for key in ("opening_radius_mm", "edge_radius_mm"))
    if not (is_number_text(opening) and is_number_text(edge)):
        return []
    blocking = float(edge) > float(opening)
    expected = "STOP_BLOCKING" if blocking else "STOP_NOT_BLOCKING"
    if ((state is not None and str(state).upper() != expected)
            or any(validity.get(key, blocking) is not blocking for key in flags)):
        return [finding(ERROR, "STOP_PLATE_STATE_MISMATCH", record.record_id, record.file, field,
                        f"The stop has opening radius {opening} mm and edge radius {edge} mm. Use {expected} with "
                        f"stop_blocks_light and eligible_for_stop_dependent_evaluation {str(blocking).lower()}.")]
    return []


def check_stop_state(record: NormalizedRecord) -> list[Finding]:
    """Check recorded plate behavior and attribution of solved openings."""
    try:
        project = json.loads(record.project_bytes)
    except ValueError:
        return []  # the corpus loader reports an unreadable Project
    if not isinstance(project, dict) or not isinstance(record.record, dict):
        return []
    models = project.get("optical_models")
    stops = [m["model"] for m in models if isinstance(m, dict) and isinstance(m.get("model"), dict)
             and m["model"].get("model_kind") == "APERTURE_STOP"] if isinstance(models, list) else []
    findings = check_plate(record, stops)
    notes = record.record.get("approximations")
    if not isinstance(notes, list) or not any(isinstance(n, dict) and n.get("code") == "STOP_FROM_DERIVED_APERTURE"
                                              for n in notes):
        return findings
    sections = [("aperture", record.record.get("aperture"))]
    configs = record.record.get("configurations")
    if isinstance(configs, list):
        sections.extend((f"configurations[{i}].aperture", config.get("aperture"))
                        for i, config in enumerate(configs) if isinstance(config, dict))
    for prefix, section in sections:
        diameter = section.get("stop_opening_diameter_mm") if isinstance(section, dict) else None
        if not isinstance(diameter, dict):
            continue
        field = f"{prefix}.stop_opening_diameter_mm"
        if _basis(diameter.get("basis")) == "SOURCE_STATED":
            findings.append(finding(
                ERROR, "SOLVED_STOP_SOURCE_STATED", record.record_id, record.file, field,
                "STOP_FROM_DERIVED_APERTURE describes a solved opening. Separate the printed target from "
                "the modeled diameter or correct the modeling note."))
        if (len(stops) == 1 and is_number_text(stops[0].get("opening_radius_mm"))
                and is_number(diameter.get("value"))
                and diameter["value"] != 2 * float(stops[0]["opening_radius_mm"])):
            findings.append(finding(
                ERROR, "SOLVED_STOP_DIAMETER_MISMATCH", record.record_id, record.file, field,
                "Store twice the native opening radius as the modeled diameter."))
    return findings


def check_native(record: NormalizedRecord, require_aperture_fact: bool = False) -> tuple[dict[str, Any], list[Finding]]:
    from os_optics.local import load_project
    from os_optics.local.json_api import check_project, paraxial_analysis

    bands = check_model_bands(record) + check_surface_geometry(record) + check_stop_state(record)
    result = check_project(record.project_bytes)
    report = {"record_id": record.record_id, "project_sha256": record.project_sha256, "configurations": []}
    if not result["ok"]:
        report["engine_error"] = result["error"]
        return report, [*bands, finding(ERROR, "PROJECT_REFUSED", record.record_id, record.project_path, "",
                                        "Engine refused the native Project. See the engine error in the report.")]
    problems = bands
    project = load_project(result["project"])
    raw_views = {view.configuration_id: view.view for view in configuration_views(record.record, project.payload())}
    for state in result.get("configurations", [result]):
        cid = state.get("configuration_id")
        solids = state.get("optical_solids")
        row = {"configuration_id": cid, "solids": None if solids is None else solids["status"]}
        if solids is not None:
            row["solids_findings"] = solids_finding_keys(solids.get("issues"))
            if solids.get("issues"):
                row["solids_measurements"] = [{k: v for k, v in issue.items() if k not in ("message", "location")}
                                              for issue in solids["issues"]]
        report["configurations"].append(row)
        if not state["ok"] or (solids is not None and solids["status"] != "VALID"):
            row["engine_error"] = state.get("problems") or solids
            problems.append(finding(ERROR, "CONFIGURATION_REFUSED", record.record_id, record.project_path,
                                    cid or "", "Engine did not accept this configuration and its optical solids."))
            continue
        configured = project.configured(cid) if cid is not None else project
        payload = configured.payload()
        samples = native_first_order(project, payload, cid, paraxial_analysis)
        row["first_order"] = samples
        if not samples:
            row["first_order_unconfirmed"] = "Expected an optical train of lenses or filters with a resolved axis and a native source wavelength."
        problems.extend(compare_first_order(record, cid, samples))
        raw_view = raw_views.get(cid, {})
        conjugate = raw_view.get("design", {}).get("conjugate") or ""
        wavelengths = _native_spectrum(payload, None).get("sampling_wavelengths_nm", [])
        aperture = calculate(configured, payload, conjugate.lower(), wavelengths)
        row["paraxial_aperture"] = aperture
        problems.extend(check_aperture(record, cid, raw_view, aperture, require_aperture_fact))
        problems.extend(flush_stop_warnings(record, cid, aperture))
    stored = (record.record.get("validation") or {}).get("solids_findings")
    report["stored_solids_findings"] = solids_finding_keys(stored)
    measured = [key for row in report["configurations"] for key in row.get("solids_findings", [])]
    if not all("solids_findings" in row for row in report["configurations"]):
        comparison = "NOT_MEASURED"
    elif not isinstance(stored, list):
        comparison = "NOT_RECORDED"
    else:
        comparison = compare_solids(report["stored_solids_findings"], measured)
    report["solids_comparison"] = comparison
    report["solids_findings_differ"] = {"DIFFER": True, "MATCH": False}.get(comparison)
    return report, problems


SOLIDS_KEY = ("code", "instance_id", "member_id", "surface_id", "other_instance_id", "other_member_id", "other_surface_id")


def compare_solids(stored: list[list[Any]], measured: list[list[Any]]) -> str:
    """Compare the union over configurations. A legacy key can only confirm the fields it records."""
    def compatible(old: list[Any], new: list[Any]) -> bool:
        return old[0] == new[0] and all(a is None or a == b for a, b in zip(old[1:], new[1:]))

    if (any(not any(compatible(old, new) for new in measured) for old in stored)
            or any(not any(compatible(old, new) for old in stored) for new in measured)):
        return "DIFFER"
    if any(new not in stored for new in measured) or any(old not in measured for old in stored):
        return "LOCATION_UNCONFIRMED"
    return "MATCH"


def solids_finding_keys(issues: Any) -> list[list[Any]]:
    """Sorted, distinct codes and component, member and surface identifiers on both bodies."""
    keys = {tuple(issue.get(name) for name in SOLIDS_KEY)
            for issue in (issues if isinstance(issues, list) else []) if isinstance(issue, dict)}
    return [list(key) for key in sorted(keys, key=lambda key: tuple("" if v is None else str(v) for v in key))]


def compare_solids_snapshot(root: Path, reports: list[dict[str, Any]]) -> None:
    """Prefer a measured baseline for identical bytes. Keep the original record comparison for review."""
    path = root / "maintenance" / "solids.json"
    if not path.is_file():
        return
    snapshot = json.loads(path.read_bytes())
    if (snapshot.get("schema") != "opensci.lens.solids_snapshot" or snapshot.get("schema_version") != "1.0"
            or not _is_commit(snapshot.get("engine_commit"))):
        raise ValueError("Expected a version 1.0 optical-solids snapshot with an Engine commit.")
    for report in reports:
        prior = snapshot["observations"].get(report["record_id"])
        if (prior is None or prior["project_sha256"] != report["project_sha256"]
                or report.get("solids_comparison") in (None, "NOT_MEASURED")):
            continue
        report["historical_solids_comparison"] = report["solids_comparison"]
        report["solids_reference"] = {
            "engine_version": snapshot["engine_version"], "engine_commit": snapshot["engine_commit"],
            "record_revision": prior["record_revision"], "project_sha256": prior["project_sha256"],
            "configurations": prior["configurations"],
        }
        expected = {row["configuration_id"]: solids_finding_keys(row["issues"]) for row in prior["configurations"]}
        measured = {row["configuration_id"]: row["solids_findings"] for row in report["configurations"]}
        report["solids_findings_differ"] = expected != measured
        report["solids_comparison"] = "MATCH" if expected == measured else "DIFFER"


def engine_requirement(revision: str = ENGINE_REF) -> str:
    """The pip requirement that installs os-optics at `revision`, a branch or commit of `ENGINE_REPOSITORY`."""
    return f"os-optics @ git+{ENGINE_REPOSITORY}@{revision}"


def resolve_engine_commit(ref: str = ENGINE_REF) -> str:
    """The commit that branch `ref` of `ENGINE_REPOSITORY` names now. Needs Git and network access."""
    listed = subprocess.run(["git", "ls-remote", ENGINE_REPOSITORY, f"refs/heads/{ref}"], check=True,
                            capture_output=True, text=True).stdout.split()
    if len(listed) != 2 or not _is_commit(listed[0]):
        raise RuntimeError(f"cannot resolve branch {ref!r} of {ENGINE_REPOSITORY}")
    return listed[0]


def _is_commit(text: Any) -> bool:
    return isinstance(text, str) and len(text) == 40 and all(c in "0123456789abcdef" for c in text)


def _repository_key(url: Any) -> str | None:
    if not isinstance(url, str):
        return None
    url = url.removeprefix("git+").rstrip("/")
    return url.removesuffix(".git").lower()


def installed_engine() -> dict[str, Any] | None:
    """The installed os-optics, or None: its `version` and the Git `commit` and `source` URL it was built from.

    Both come from the install record pip writes (`direct_url.json`). `commit` is None for a package-index
    release or a build from a local directory.
    """
    try:
        dist = distribution("os-optics")
    except PackageNotFoundError:
        return None
    try:
        direct = json.loads(dist.read_text("direct_url.json") or "{}")
    except ValueError:
        direct = {}
    direct = direct if isinstance(direct, dict) else {}
    vcs = direct.get("vcs_info") if isinstance(direct.get("vcs_info"), dict) else {}
    commit = vcs.get("commit_id") if vcs.get("vcs") == "git" else None
    source = direct.get("url")
    return {"version": dist.version, "commit": commit if _is_commit(commit) else None,
            "source": source if isinstance(source, str) else None}


def engine_problem(engine: dict[str, Any] | None) -> str | None:
    """Why `engine` (see `installed_engine`) is not a build this check runs on, or None when it is one."""
    install = f'python -m pip install "{engine_requirement()}"'
    if engine is None:
        return f"Install os-optics from the {ENGINE_REF} branch of {ENGINE_REPOSITORY} before running this check: {install}"
    if engine["commit"] is None or _repository_key(engine["source"]) != _repository_key(ENGINE_REPOSITORY):
        origin = engine["source"] or "a package index"
        return (f"The check runs on a Git build of {ENGINE_REPOSITORY}, found os-optics {engine['version']} "
                f"from {origin}. Install the {ENGINE_REF} branch: {install}")
    return None


def _limit_worker_threads() -> None:
    # Each worker process gets one core; keep numerical libraries from oversubscribing it.
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(name, "1")


def run(root: Path, paths: set[str] | None, *, base: str | None = None, jobs: int = 1,
        shard: tuple[int, int] | None = None) -> dict[str, Any]:
    """Check the records selected by `paths` and return the report.

    With `shard=(K, N)` only the records of `shard_records(selected, K, N)` are checked. Corpus-level
    findings (corpus loading and record layout) belong to shard `CORPUS_SHARD`; a duplicate-Project
    finding belongs to the shard that checks its record. Each finding therefore appears in exactly one
    shard, and `merge_reports` over all N shards reproduces the unsharded report. `jobs` checks records
    in that many processes without changing the report.
    """
    engine = installed_engine()
    corpus = load_corpus(root)
    reason = full_sweep_reason(paths, root, base)
    selected = corpus.records if reason is not None else changed_records(corpus.records, paths)
    checked = selected if shard is None else shard_records(selected, *shard)
    findings: list[Finding] = []
    if shard is None or shard[0] == CORPUS_SHARD:
        findings.extend(corpus.findings)
    findings.extend(duplicate_projects(corpus.records, {record.record_id for record in checked}))
    requires = [paths is not None and record.project_path in paths for record in checked]
    if jobs > 1 and len(checked) > 1:
        with ProcessPoolExecutor(max_workers=min(jobs, len(checked)), initializer=_limit_worker_threads) as pool:
            results = list(pool.map(check_native, checked, requires))
    else:
        results = [check_native(record, require) for record, require in zip(checked, requires)]
    reports = []
    for report, problems in results:
        reports.append(report)
        findings.extend(problems)
    compare_solids_snapshot(root, reports)
    result = summarize(len(corpus.records), findings, reports,
                       {"full_sweep": reason, "records": len(selected)}, engine)
    if shard is not None:
        result["shard"] = {"index": shard[0], "count": shard[1],
                           "records": [record.record_id for record in checked]}
    return result


def finding_order(item: dict[str, Any]) -> tuple[str, ...]:
    """A total order of reported findings: `Finding.sort_key`, then the remaining content."""
    return (item["file"], item["field"], item["code"], item["record_id"] or "", item["message"],
            item["severity"], json.dumps(item, sort_keys=True))


def summarize(corpus_records: int, findings: list[Finding], reports: list[dict[str, Any]],
              selection: dict[str, Any], engine: dict[str, Any] | None) -> dict[str, Any]:
    items = sorted((f.to_dict() for f in findings), key=finding_order)
    return report_dict(corpus_records, items, reports, selection,
                       {key: (engine or {}).get(key) for key in ("version", "commit")})


def report_dict(corpus_records: int, findings: list[dict[str, Any]], reports: list[dict[str, Any]],
                selection: dict[str, Any], engine: dict[str, Any]) -> dict[str, Any]:
    """The report; `engine` gives the `version` and Git `commit` of the os-optics build that checked it."""
    errors = sum(item["severity"] == ERROR for item in findings)
    return {
        "ok": errors == 0, "engine_version": engine["version"], "engine_commit": engine["commit"],
        "corpus_records": corpus_records, "selection": selection, "projects_checked": len(reports),
        "errors": errors, "warnings": len(findings) - errors,
        "findings": findings,
        "projects": reports,
    }


class MergeError(ValueError):
    """Shard reports that do not form one complete, consistent set."""


def merge_reports(shards: list[dict[str, Any]]) -> dict[str, Any]:
    """Combine the reports of shards 1..N of one run into the report of the unsharded run.

    Raises `MergeError` when a shard is missing or repeated, or when the shards disagree on the corpus,
    the selection or the engine build.
    """
    if not shards:
        raise MergeError("no shard reports")
    for item in shards:
        if not isinstance(item.get("shard"), dict):
            raise MergeError("a report without shard information cannot be merged")
    count = shards[0]["shard"]["count"]
    indexes = sorted(item["shard"]["index"] for item in shards)
    if any(item["shard"]["count"] != count for item in shards) or indexes != list(range(1, count + 1)):
        raise MergeError(f"expected shards 1..{count} exactly once, got {indexes}")
    for key in ("engine_version", "engine_commit", "corpus_records", "selection"):
        if any(item.get(key) != shards[0].get(key) for item in shards):
            raise MergeError(f"shard reports disagree on {key}")
    owned = [record_id for item in shards for record_id in item["shard"]["records"]]
    projects = [project for item in shards for project in item["projects"]]
    if (len(set(owned)) != len(owned) or len(owned) != shards[0]["selection"]["records"]
            or sorted(owned) != sorted(project["record_id"] for project in projects)):
        raise MergeError("shard reports do not cover the selected records exactly once")
    findings = sorted((finding for item in shards for finding in item["findings"]), key=finding_order)
    projects.sort(key=lambda project: project["record_id"])  # the corpus order of an unsharded report
    return report_dict(shards[0]["corpus_records"], findings, projects, shards[0]["selection"],
                       {"version": shards[0].get("engine_version"), "commit": shards[0].get("engine_commit")})


def print_summary(result: dict[str, Any]) -> None:
    for item in result["findings"]:
        location = f"{item['file']} {item['field']}".rstrip()
        print(f"{item['severity']}: {location}: {item['code']}: {item['message']}")
    selection = result.get("selection") or {}
    scope = "" if result.get("shard") is None else f" in shard {result['shard']['index']}/{result['shard']['count']}"
    if selection.get("full_sweep"):
        print(f"Lens intake: checking every record ({selection['full_sweep']}).")
    print(f"Lens intake: os-optics {result.get('engine_version') or 'none'}, commit {result.get('engine_commit') or 'unknown'}.")
    print(f"Lens intake: {result['projects_checked']} Projects checked{scope}, "
          f"{result['errors']} errors, {result['warnings']} warnings.")


def write_report(path: Path | None, result: dict[str, Any]) -> None:
    if path:
        path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=CHECKOUT, help="directory containing records/")
    parser.add_argument("--base", help="limit Engine checks to records changed since the merge base of this Git "
                                       "commit and HEAD")
    parser.add_argument("--output", type=Path, help="write the full JSON report to this file")
    parser.add_argument("--jobs", type=int, default=1, metavar="N",
                        help="check records in N processes (0: one per CPU); the report does not change")
    parser.add_argument("--shard", type=parse_shard, metavar="K/N",
                        help="check only shard K of N of the selected records; merge the N reports with --merge")
    parser.add_argument("--merge", type=Path, nargs="+", metavar="REPORT",
                        help="combine the reports of shards 1..N into one report instead of checking")
    parser.add_argument("--plan", action="store_true",
                        help="print the jobs CI would start instead of checking; --output writes the plan as JSON")
    args = parser.parse_args()
    if args.plan and (args.shard or args.merge):
        parser.error("--plan takes no --shard or --merge")
    if args.merge:
        if args.shard or args.base is not None:
            parser.error("--merge takes no --shard or --base")
        try:
            result = merge_reports([json.loads(path.read_text(encoding="utf-8")) for path in args.merge])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.error(f"cannot merge shard reports: {exc}")
        write_report(args.output, result)
        print_summary(result)
        return 0 if result["ok"] else 1
    if args.jobs < 0:
        parser.error("--jobs must be 0 or more")
    jobs = args.jobs or getattr(os, "process_cpu_count", os.cpu_count)() or 1
    problem = engine_problem(installed_engine())
    if problem:
        parser.error(problem)
    if not (args.corpus / "records").is_dir():
        parser.error(f"no records/ directory in {args.corpus}")
    try:
        paths = changed_paths(args.corpus, args.base) if args.base is not None else None
    except subprocess.CalledProcessError:
        parser.error(f"could not compare the corpus against {args.base!r}")
    if args.plan:
        result = plan(args.corpus, paths, args.base)
        write_report(args.output, result)
        print_plan(result)
        return 0
    result = run(args.corpus, paths, base=args.base, jobs=jobs, shard=args.shard)
    write_report(args.output, result)
    print_summary(result)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
