"""Corpus discovery, loading and validation (spec §2 with amendments 10.4, 10.5, 10.21).

`load_corpus(root)` discovers `records/<shard>/<record_id>/record.json`, validates every
record, its native Project and its evidence references, normalizes valid records into configuration
views, facets and typed facts, and returns everything the index builder writes plus every finding.
It never raises for corpus problems: those are findings. Errors make the build fail; warnings are
stored in the index.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterator

from .canonical import HEX64, JsonFormatError, corpus_relative_path, is_number, lf, loads_strict, record_hash, sha256_hex
from .errors import ERROR, WARNING, Finding, LensError, finding, sort_findings
from .normalize import (
    ConfigView,
    FacetValue,
    Issue,
    NativeConfiguration,
    check_configurations,
    configuration_facets,
    configuration_views,
    extract_facts,
    iter_source_refs,
    native_configurations,
    record_facets,
    system_aperture_names,
)
from .project_facts import analysis_applies, project_view
from .vocabulary import Vocabulary, load_vocabulary

RECORD_SCHEMA = "opensci.lens.record"
PROJECT_SCHEMA = "opensci.project"
EVIDENCE_SCHEMA = "opensci.lens.evidence_extract"
SUPPORTED_SCHEMA_VERSIONS = ("1.0", "1.1")
RECORD_ID = re.compile(r"lens-[0-9a-f]{12}")
FAMILY_ID = re.compile(r"fam-[0-9a-f]{12}")
EVIDENCE_PATH = re.compile(r"records/([0-9a-f]{2})/lens-\1[0-9a-f]{10}/(?:evidence|extract)(?:-[0-9]+)?\.json")
SOURCE_TYPES = {"self_built", "patent", "paper", "textbook"}
# A publication number may include a year/serial separator, a JP era or US series code, and a kind code.
PATENT_PUBLICATION = re.compile(r"[A-Z]{2}\s*(?:[A-Z]{1,2}\s*)?[0-9]+(?:[-/,][0-9]+)*(?:\s*[A-Z][0-9]{0,2})?",
                                re.ASCII | re.IGNORECASE)
# Optical exchange files, downloaded archives and explicitly labelled intake groups are not citations.
INTAKE_REFERENCE = re.compile(
    r"\.(?:zmx|zos|seq|osd|agf|zip|7z|tar(?:\.gz)?|tgz|rar)(?=$|[^a-z0-9])"
    r"|(?:^|[/:\s])mirrors?\.[a-z0-9-]+(?:[./:]|$)"
    r"|(?:file|smb)://"
    r"|(?:^|[/:\s])(?:[a-z0-9-]+\.)*(?:github\.com|githubusercontent\.com|gitlab\.com|bitbucket\.org"
    r"|drive\.google\.com|dropbox\.com|box\.com|1drv\.ms|onedrive\.live\.com|sharepoint\.com)(?=[/:?\#\s]|$)"
    r"|\b(?:collection[_ -]id|intake[_ -](?:batch|archive)|batch[_ -]manifest)\s*[:=]",
    re.ASCII | re.IGNORECASE,
)
TITLE_INTAKE_LABEL = re.compile(
    r"(?i:(?:https?|ftp)://|\bwww\.|\.(?:csv|json|pdf|txt|xlsx?)(?=$|[^a-z0-9]))"
    r"|(?<![A-Za-z0-9])(?:[A-Z]{2}\s*(?:[A-Z]{1,2})?(?:[0-9]{5,}|[0-9]{4}[-/][0-9]{3,})"
    r"(?:[-/][0-9]+)?(?:[A-Z][0-9]{0,2})?)(?![A-Za-z0-9])"
)
SOURCE_EXCEPTIONS = "maintenance/source-exceptions.json"
RECORD_FIELDS = {
    "schema", "record_schema_version", "record_id", "record_revision", "record_hash", "record_hash_method",
    "title", "design", "native_project", "spectrum", "image_format", "first_order", "aperture", "field",
    "materials", "approximations", "unsupported_constructs", "validation", "object_space", "performance",
    "configurations", "application_facts", "cost_proxy", "analysis_evidence", "evidence_extract",
}
INTAKE_FIELDS = {
    "collection", "collection_id", "provenance", "source_input", "source_revision", "source_reference",
    "source_url", "source_links", "source_locator", "source_input_sha256", "original_publication",
    "attribution", "redistribution", "upstream", "upstream_archive",
}


MAX_REVISION = 2**63 - 1
"""Largest record_revision (the index stores it in an SQLite INTEGER column)."""

RESOLVED = "RESOLVED"
FILE_MISSING = "FILE_MISSING"
HASH_MISMATCH = "HASH_MISMATCH"
SECTION_MISSING = "SECTION_MISSING"
MALFORMED = "MALFORMED"
PATH_ESCAPES = "PATH_ESCAPES"

EVIDENCE_CODES = {
    FILE_MISSING: "EVIDENCE_FILE_MISSING",
    HASH_MISMATCH: "EVIDENCE_HASH_MISMATCH",
    SECTION_MISSING: "EVIDENCE_SECTION_MISSING",
    MALFORMED: "EVIDENCE_MALFORMED",
}
PERFORMANCE_NUMERIC = re.compile(r"(value(_[a-z_]+)?|(min|max)_[a-z_]+)")

OBJECT_SECTIONS = ("aperture", "cost_proxy", "field", "first_order", "image_format", "spectrum")
"""Sections that, when present and not null, must be objects (design is required separately)."""
TEXT_MEMBERS = ("basis", "condition", "definition", "eligible_for", "state")
"""Members of a section or fact object that are indexed as text."""
_UNREADABLE = object()
"""`load_json` result for a file that could not be read or parsed (its finding is already made)."""


def original_source_path(record_id: str) -> str:
    return f"maintenance/provenance/{record_id[5:7]}/{record_id}.json"


def intake_fields(value: Any, path: str = "") -> Iterator[str]:
    """Find intake metadata embedded inside a record's optical sections."""
    if isinstance(value, dict):
        for key, child in value.items():
            field = f"{path}.{key}" if path else key
            if key in INTAKE_FIELDS:
                yield field
            else:
                yield from intake_fields(child, field)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from intake_fields(child, f"{path}[{index}]")


def _is_object(value: Any) -> bool:
    return isinstance(value, dict)


def _is_text(value: Any) -> bool:
    return isinstance(value, str)


def _iso_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _json_type(value: Any) -> str:
    for kind, name in ((bool, "a boolean"), ((int, float), "a number"), (str, "a string"), (list, "a list"),
                       (dict, "an object")):
        if isinstance(value, kind):
            return name
    return "null"


def evidence_extract_problem(data: Any) -> tuple[str, str] | None:
    """(field, problem) when parsed evidence breaks the extract contract of docs/RECORD_FORMAT.md
    (object root, `schema`, a non-empty `sections` object without null members), else None.
    `field` is '' for the whole document."""
    if not isinstance(data, dict):
        return "", f"the root must be a JSON object, not {_json_type(data)}"
    for key in ("source", "license"):
        if key in data:
            return key, "Evidence cannot contain intake or release metadata."
    extra = next(intake_fields(data), None)
    if extra is not None:
        return extra, "Evidence cannot contain intake metadata."
    if data.get("schema") != EVIDENCE_SCHEMA:
        return "schema", f"schema must be {EVIDENCE_SCHEMA!r}"
    sections = data.get("sections")
    if not isinstance(sections, dict) or not sections:
        return "sections", "sections must be a non-empty object"
    for name in sorted(sections):
        if sections[name] is None:
            return f"sections.{name}", f"sections.{name} must not be null"
    return None


def non_object_sources(value: Any, path: str) -> Iterator[str]:
    """Dotted locations, at any depth under `value` (found at `path`), of members named `source`
    that are neither null nor an object: broken evidence references that name nothing."""
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}.{key}" if path else key
            if key == "source" and item is not None and not isinstance(item, dict):
                yield where
            else:
                yield from non_object_sources(item, where)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from non_object_sources(item, f"{path}[{index}]")


def evidence_owner_problem(data: dict[str, Any], rid: str) -> str | None:
    """Why the extract `data` cannot be the `evidence_extract` of record `rid` (its
    top-level `record_id` must be that string), else None."""
    owner = data.get("record_id")
    if isinstance(owner, str) and owner == rid:
        return None
    if "record_id" not in data:
        found = "it is missing"
    elif isinstance(owner, str):
        found = f"it is {owner[:128]!r}"
    else:
        found = f"it is {_json_type(owner)}"
    return f"field record_id: a record's evidence_extract must name that record ({rid!r}), but {found}"


@dataclass
class EvidenceRef:
    """One evidence reference of a record.

    `field` is the location of the reference in record.json (`performance[4].source`,
    `evidence_extract`). `path` is the path as written
    (None when not a string). `kind` is `source` or `evidence_extract`.
    """

    field: str
    kind: str
    path: str | None
    sha256: str | None
    section: str | None
    status: str


@dataclass
class NormalizedRecord:
    """A valid record ready to be indexed."""

    file: str
    record: dict[str, Any]
    record_id: str
    revision: int
    schema_version: str
    title: str
    original_source: dict[str, str]
    family_id: str | None
    design_scope: str | None
    record_hash: str
    project_path: str
    project_sha256: str
    project_bytes: bytes
    engine_version: str | None
    natives: list[NativeConfiguration]
    views: list[ConfigView]
    record_facets: list[FacetValue]
    config_facets: dict[str, list[FacetValue]]
    facts: dict[str, list[dict[str, Any]]]
    evidence_refs: list[EvidenceRef]


@dataclass
class Corpus:
    """The loaded corpus: indexable records (sorted by record_id), verified evidence files
    (normalized path -> (sha256, LF bytes)), license texts (path -> LF text) and all findings."""

    root: Path
    records: list[NormalizedRecord]
    evidence_files: dict[str, tuple[str, bytes]]
    licenses: dict[str, str]
    findings: list[Finding] = field(default_factory=list)

    @property
    def errors(self) -> list[Finding]:
        """Error findings."""
        return [item for item in self.findings if item.severity == ERROR]

    @property
    def warnings(self) -> list[Finding]:
        """Warning findings."""
        return [item for item in self.findings if item.severity == WARNING]


def pointer_to_field(pointer: str | None) -> str:
    """Convert a JSON pointer (`/performance/2/value`) to the dotted finding form
    (`performance[2].value`)."""
    if not pointer or pointer == "/":
        return ""
    out = ""
    for token in pointer.lstrip("/").split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if token.isdigit():
            out += f"[{token}]"
        else:
            out += f".{token}" if out else token
    return out


@dataclass
class _FileState:
    """Cached state of a referenced file (keyed by normalized path)."""

    exists: bool
    escapes: bool
    content: bytes | None = None
    sha256: str | None = None
    parsed: Any = None
    problem: str | None = None


class _Loader:
    def __init__(self, root: Path, allow_unresolved_evidence: bool, vocabulary: Vocabulary) -> None:
        self.root = root
        self.resolved_root = root.resolve()
        self.allow = allow_unresolved_evidence
        self.vocab = vocabulary
        self.findings: list[Finding] = []
        self.files: dict[str, _FileState] = {}
        self.evidence_files: dict[str, tuple[str, bytes]] = {}
        self.declared_evidence: set[str] = set()
        self.licenses: dict[str, str] = {}

    # Helpers ------------------------------------------------------------------------------

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def add(self, severity: str, code: str, record_id: str | None, file: str, field_path: str, message: str,
            **compare: Any) -> None:
        self.findings.append(finding(severity, code, record_id, file, field_path, message, **compare))

    def file_state(self, rel_path: str) -> _FileState:
        state = self.files.get(rel_path)
        if state is not None:
            return state
        target = self.root / rel_path
        try:
            resolved = target.resolve()
            escapes = resolved != self.resolved_root and self.resolved_root not in resolved.parents
        except (OSError, RuntimeError):
            escapes = True
        if escapes:
            state = _FileState(exists=False, escapes=True)
        elif not target.is_file():
            state = _FileState(exists=False, escapes=False)
        else:
            content = lf(target.read_bytes())
            state = _FileState(exists=True, escapes=False, content=content, sha256=sha256_hex(content))
        self.files[rel_path] = state
        return state

    def parsed_evidence(self, state: _FileState) -> None:
        """Parse an evidence file once; sets `parsed` (a conforming evidence extract) or `problem`."""
        if state.parsed is not None or state.problem is not None or state.content is None:
            return
        try:
            data = loads_strict(state.content, reject_duplicate_keys=True)
        except JsonFormatError as exc:
            state.problem = exc.message
            return
        broken = evidence_extract_problem(data)
        if broken is not None:
            name, problem = broken
            state.problem = f"field {name}: {problem}" if name else problem
            return
        state.parsed = data

    # Discovery ----------------------------------------------------------------------------

    def source_exceptions(self) -> set[str]:
        path = self.root / SOURCE_EXCEPTIONS
        if not path.exists():
            return set()
        data = self.load_json(path)
        if data is _UNREADABLE:
            return set()
        if isinstance(data, dict) and set(data) == {"record_ids"}:
            ids = data["record_ids"]
            if (isinstance(ids, list) and all(isinstance(i, str) and RECORD_ID.fullmatch(i) for i in ids)
                    and len(ids) == len(set(ids))):
                return set(ids)
        self.add(ERROR, "INVALID_FIELD", None, SOURCE_EXCEPTIONS, "record_ids",
                 "The exception list must contain distinct record IDs.")
        return set()

    def original_source(self, rid: str, exceptions: set[str]) -> dict[str, str]:
        """Validate the same closed source schema for each record, including individually waived types."""
        file = original_source_path(rid)
        path = self.root / file
        if not path.is_file():
            self.add(ERROR, "MISSING_SOURCE", rid, file, "", "An original-source record is required.")
            return {}
        data = self.load_json(path, rid)
        if data is _UNREADABLE:
            return {}
        if rid in exceptions:
            if data == {"type": "other"}:
                return data
            self.add(ERROR, "INVALID_FIELD", rid, SOURCE_EXCEPTIONS, "record_ids",
                     "Remove this exception when the original source is identified.")
        members = {"type", "reference", "locator"}
        if isinstance(data, dict) and data.get("type") == "patent":
            members.update(("assignee", "title", "publication_date", "priority_date"))
        if not isinstance(data, dict) or set(data) - members:
            self.add(ERROR, "INVALID_FIELD", rid, file, "", "Unexpected fields in the original-source record.")
            return {}
        self.require(data, "type", lambda v: isinstance(v, str) and v in SOURCE_TYPES,
                     "one of self_built, patent, paper, textbook", rid, file)
        for member in ("reference", "locator", "assignee", "title"):
            if member == "reference" or member in data:
                value = self.require(data, member, lambda v: isinstance(v, str) and v.strip(),
                                     "a nonempty string", rid, file)
                if isinstance(value, str) and INTAKE_REFERENCE.search(value):
                    self.add(ERROR, "INVALID_FIELD", rid, file, member,
                             "An intake file, mirror or batch label cannot identify the original work.")
        for member in ("publication_date", "priority_date"):
            if member in data:
                self.require(data, member, _iso_date, "a valid YYYY-MM-DD date", rid, file)
        if (data.get("type") == "patent" and isinstance(data.get("reference"), str)
                and not PATENT_PUBLICATION.fullmatch(data["reference"].strip())):
            self.add(ERROR, "INVALID_FIELD", rid, file, "reference",
                     "A patent reference must be a publication number with its issuing authority.")
        return data

    # Record validation --------------------------------------------------------------------

    def load_json(self, path: Path, record_id: str | None = None) -> Any:
        file = self.rel(path)
        try:
            return loads_strict(path.read_bytes(), reject_duplicate_keys=True)
        except JsonFormatError as exc:
            self.add(ERROR, "MALFORMED_JSON", record_id, file, pointer_to_field(exc.pointer), exc.message)
        except OSError as exc:
            self.add(ERROR, "MALFORMED_JSON", record_id, file, "", f"cannot read file: {exc.strerror}")
        return _UNREADABLE

    def require(self, record: dict[str, Any], dotted: str, check, expectation: str, rid: str | None,
                file: str, missing_severity: str = ERROR, missing_code: str = "MISSING_FIELD") -> Any:
        """Check a required field; returns its value when valid, else None (with a finding)."""
        container: Any = record
        parts = dotted.split(".")
        for part in parts[:-1]:
            container = container.get(part) if isinstance(container, dict) else None
        if not isinstance(container, dict) or parts[-1] not in container:
            self.add(missing_severity, missing_code, rid, file, dotted, f"{dotted} is required ({expectation})")
            return None
        value = container[parts[-1]]
        if not check(value):
            self.add(ERROR, "INVALID_FIELD", rid, file, dotted, f"{dotted} must be {expectation}",
                     expected=expectation, actual=value)
            return None
        return value

    def validate_record(self, record: dict[str, Any], file: str) -> str | None:
        """Required-field checks (§2.2). Returns the record id when it is valid."""
        rid_value = record.get("record_id")
        rid = rid_value if isinstance(rid_value, str) else None
        if "schema" not in record:
            self.add(ERROR, "MISSING_FIELD", rid, file, "schema", f"schema is required ({RECORD_SCHEMA!r})")
        elif record["schema"] != RECORD_SCHEMA:
            self.add(ERROR, "INVALID_FIELD", rid, file, "schema", f"schema must be {RECORD_SCHEMA!r}",
                     expected=RECORD_SCHEMA, actual=record["schema"])
        if "record_schema_version" not in record:
            self.add(ERROR, "MISSING_FIELD", rid, file, "record_schema_version",
                     "record_schema_version is required (" + " or ".join(SUPPORTED_SCHEMA_VERSIONS) + ")")
        elif record["record_schema_version"] not in SUPPORTED_SCHEMA_VERSIONS:
            self.add(ERROR, "UNSUPPORTED_SCHEMA_VERSION", rid, file, "record_schema_version",
                     f"record_schema_version {record['record_schema_version']!r} is not supported",
                     expected=list(SUPPORTED_SCHEMA_VERSIONS), actual=record["record_schema_version"])
        valid_id = self.require(record, "record_id", lambda v: isinstance(v, str) and RECORD_ID.fullmatch(v),
                                "lens- followed by 12 lower-case hex characters", rid, file)
        self.require(record, "record_revision",
                     lambda v: isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= MAX_REVISION,
                     f"an integer from 1 to {MAX_REVISION}", rid, file)
        for key in sorted(record.keys() - RECORD_FIELDS):
            self.add(ERROR, "INVALID_FIELD", rid, file, key, f"{key!r} is not a prescription record field")
        for field_path in intake_fields({k: v for k, v in record.items() if k in RECORD_FIELDS}):
            self.add(ERROR, "INVALID_FIELD", rid, file, field_path, "Intake metadata is not a prescription field.")
        title = self.require(record, "title", lambda v: isinstance(v, str) and v.strip(), "a nonempty string",
                             rid, file)
        if title and (TITLE_INTAKE_LABEL.search(title) or INTAKE_REFERENCE.search(title)):
            self.add(ERROR, "INVALID_FIELD", rid, file, "title",
                     "Use an optical display name without a publication identifier, URL or intake filename.")
        if self.require(record, "design", lambda v: isinstance(v, dict), "an object", rid, file) is not None:
            self.require(record, "design.design_family_id", lambda v: isinstance(v, str) and FAMILY_ID.fullmatch(v),
                         "fam- followed by 12 lower-case hex characters", rid, file, missing_severity=WARNING, missing_code="MISSING_FAMILY")
            design = record["design"]
            for member in ("lens_type", "design_scope", "conjugate"):
                self.optional(design, member, _is_text, "a string or null", f"design.{member}", rid, file)
            self.optional(design, "aperture_validity", _is_object, "an object or null", "design.aperture_validity",
                          rid, file)
            if "module_role" in design and not (isinstance(design["module_role"], str)
                                                and design["module_role"].strip()):
                self.add(ERROR, "INVALID_FIELD", rid, file, "design.module_role",
                         "design.module_role must be a non-empty string")
            for member in ("function_tags", "application_tags", "structure_tags"):
                self.check_string_list(design, member, f"design.{member}", rid, file)
            if "configuration_count" in design and not (
                    isinstance(design["configuration_count"], int) and not isinstance(design["configuration_count"], bool)):
                self.add(ERROR, "INVALID_FIELD", rid, file, "design.configuration_count",
                         "design.configuration_count must be an integer")
        self.require(record, "native_project", lambda v: isinstance(v, dict), "an object", rid, file)
        self.require(record, "native_project.path", lambda v: isinstance(v, str) and v, "a non-empty string", rid, file)
        self.require(record, "native_project.sha256", lambda v: isinstance(v, str) and HEX64.fullmatch(v),
                     "64 lower-case hex characters", rid, file)
        if self.require(record, "spectrum", lambda v: isinstance(v, dict), "an object", rid, file) is not None:
            self.check_string_list(record["spectrum"], "band_facets", "spectrum.band_facets", rid, file)
        if isinstance(record.get("image_format"), dict):
            self.check_string_list(record["image_format"], "format_facets", "image_format.format_facets", rid, file)
        self.require(record, "record_hash", lambda v: isinstance(v, str) and HEX64.fullmatch(v),
                     "64 lower-case hex characters", rid, file)
        self.require(record, "record_hash_method", lambda v: isinstance(v, str), "a string", rid, file)
        self.check_record_members(record, rid, file)
        self.check_numeric_values(record, "", rid, file)
        self.check_member_types(record, "", rid, file)
        entries = record.get("configurations")
        if isinstance(entries, list):
            for index, entry in enumerate(entries):
                if isinstance(entry, dict):
                    prefix = f"configurations[{index}]."
                    self.check_numeric_values(entry, prefix, rid, file)
                    self.check_member_types(entry, prefix, rid, file)
                    for section, member in (("spectrum", "band_facets"), ("image_format", "format_facets")):
                        if isinstance(entry.get(section), dict):
                            self.check_string_list(entry[section], member, f"{prefix}{section}.{member}", rid, file)
        self.check_source_members(record, rid, file)
        return valid_id if isinstance(valid_id, str) else None

    def optional(self, container: dict[str, Any], member: str, check, expectation: str, dotted: str,
                 rid: str | None, file: str) -> None:
        """An optional member: absent, null or accepted by `check`; else INVALID_FIELD."""
        value = container.get(member)
        if value is not None and not check(value):
            self.add(ERROR, "INVALID_FIELD", rid, file, dotted, f"{dotted} must be {expectation}",
                     expected=expectation, actual=value)

    def check_record_members(self, record: dict[str, Any], rid: str | None, file: str) -> None:
        """Types of the record-level members outside the sections."""
        native = record.get("native_project")
        if isinstance(native, dict):
            self.optional(native, "engine_version", _is_text, "a string or null", "native_project.engine_version",
                          rid, file)
        self.optional(record, "validation", _is_object, "an object or null", "validation", rid, file)
        if isinstance(record.get("validation"), dict):
            for member in ("paraxial", "field", "project_check"):
                self.optional(record["validation"], member, _is_text, "a string or null", f"validation.{member}",
                              rid, file)

    def check_member_types(self, container: dict[str, Any], prefix: str, rid: str | None, file: str) -> None:
        """Types of every section and fact-object member the builder indexes or the query layer
        iterates, in a record or in one `configurations[]` entry."""
        rules = self.vocab.fact_extraction
        skipped = set(rules.get("skip_members", [])) | set(rules.get("check_members", []))
        for section in (*OBJECT_SECTIONS, "analysis_evidence", "design"):
            if section in OBJECT_SECTIONS or section == "analysis_evidence":
                self.optional(container, section, _is_object, "an object or null", f"{prefix}{section}", rid, file)
            content = container.get(section)
            if not isinstance(content, dict) or (prefix and section == "design"):
                continue
            where = f"{prefix}{section}"
            if section != "analysis_evidence":
                self.check_fact_object(content, where, rid, file)
            for member, value in content.items():
                if member.endswith("_basis"):
                    self.optional(content, member, _is_text, "a string or null", f"{where}.{member}", rid, file)
                if member in skipped:
                    continue
                if section == "analysis_evidence":
                    self.optional(content, member, _is_object, "an object or null (a study)", f"{where}.{member}",
                                  rid, file)
                    if isinstance(value, dict):
                        self.optional(value, "status", _is_text, "a string or null", f"{where}.{member}.status",
                                      rid, file)
                if isinstance(value, dict):
                    self.check_fact_object(value, f"{where}.{member}", rid, file)
        performance = container.get("performance")
        if isinstance(performance, list):
            for index, entry in enumerate(performance):
                if isinstance(entry, dict):
                    self.check_fact_object(entry, f"{prefix}performance[{index}]", rid, file)

    def check_fact_object(self, obj: dict[str, Any], where: str, rid: str | None, file: str) -> None:
        for member in TEXT_MEMBERS:
            self.optional(obj, member, _is_text, "a string or null", f"{where}.{member}", rid, file)
        self.optional(obj, "conditions", lambda v: isinstance(v, (dict, str)), "an object, a string or null",
                      f"{where}.conditions", rid, file)
        self.optional(obj, "system_aperture", lambda v: isinstance(v, bool), "true, false or null",
                      f"{where}.system_aperture", rid, file)
        self.optional(obj, "sampled_field_fractions",
                      lambda v: isinstance(v, list) and bool(v) and all(is_number(item) for item in v),
                      "a non-empty list of finite numbers or null", f"{where}.sampled_field_fractions", rid, file)

    def check_source_members(self, record: dict[str, Any], rid: str | None, file: str) -> None:
        """A `source` anywhere in the fact data (every member outside `non_fact_sections`, and the
        `configurations[]` entries; any depth, lists included) is an evidence reference object or
        null. Material metadata is outside these fact sections."""
        non_fact = set(self.vocab.fact_extraction.get("non_fact_sections", []))
        facts = {key: value for key, value in record.items() if key not in non_fact}
        locations = list(non_object_sources(facts, ""))
        if isinstance(record.get("configurations"), list):
            locations.extend(non_object_sources(record["configurations"], "configurations"))
        for where in locations:
            self.evidence_problem(MALFORMED, rid, file, where,
                                  f"{where} must be an evidence reference object {{path, sha256, section}}")

    def check_string_list(self, container: dict[str, Any], member: str, dotted: str, rid: str | None, file: str) -> None:
        if member in container and not (isinstance(container[member], list)
                                         and all(isinstance(item, str) for item in container[member])):
            self.add(ERROR, "INVALID_FIELD", rid, file, dotted, f"{dotted} must be a list of strings")

    def check_numeric_values(self, record: dict[str, Any], prefix: str, rid: str | None, file: str) -> None:
        """Numeric fact values that are present must be finite numbers (not bool) or null."""
        rules = self.vocab.fact_extraction
        skip_sections = set(rules.get("non_fact_sections", [])) | {"performance", "analysis_evidence"}
        for section, content in record.items():
            if section in skip_sections or not isinstance(content, dict):
                continue
            for member, value in content.items():
                if not isinstance(value, dict):
                    continue
                for key, item in value.items():
                    numeric_key = key == "value" or (section == "spectrum" and key in ("min_nm", "max_nm"))
                    if numeric_key and item is not None and not is_number(item):
                        self.add(ERROR, "INVALID_FIELD", rid, file, f"{prefix}{section}.{member}.{key}",
                                 f"{section}.{member}.{key} must be a finite number or null")
        performance = record.get("performance")
        if "performance" in record and not isinstance(performance, list):
            self.add(ERROR, "INVALID_FIELD", rid, file, f"{prefix}performance", "performance must be a list")
            return
        for index, entry in enumerate(performance or []):
            where = f"{prefix}performance[{index}]"
            if not isinstance(entry, dict):
                self.add(ERROR, "INVALID_FIELD", rid, file, where, "a performance entry must be an object")
                continue
            if not isinstance(entry.get("metric"), str) or not entry.get("metric"):
                self.add(ERROR, "MISSING_FIELD" if "metric" not in entry else "INVALID_FIELD", rid, file,
                         f"{where}.metric", "a performance entry needs a non-empty string metric")
            for key, item in entry.items():
                if PERFORMANCE_NUMERIC.fullmatch(key) and not key.endswith("_basis") and item is not None \
                        and not is_number(item):
                    self.add(ERROR, "INVALID_FIELD", rid, file, f"{where}.{key}",
                             f"performance value {key} must be a finite number or null")

    # Project and evidence -----------------------------------------------------------------

    def load_project(self, record: dict[str, Any], rid: str, file: str) -> tuple[str | None, bytes | None, Any]:
        """Validate the native Project reference. Returns (normalized path, LF bytes, parsed)."""
        native = record.get("native_project")
        if not isinstance(native, dict) or not isinstance(native.get("path"), str):
            return None, None, None
        raw_path = native["path"]
        rel_path = corpus_relative_path(raw_path)
        if rel_path is None or self.file_state(rel_path).escapes:
            self.add(ERROR, "PROJECT_PATH_ESCAPES", rid, file, "native_project.path",
                     f"native_project.path {raw_path!r} must be a relative path inside the corpus")
            return None, None, None
        expected = file.rsplit("/", 1)[0] + "/project.json"
        if raw_path != expected:
            self.add(ERROR, "PROJECT_PATH_MISMATCH", rid, file, "native_project.path",
                     "Put project.json next to record.json.", expected=expected, actual=raw_path)
        state = self.file_state(rel_path)
        if not state.exists:
            self.add(ERROR, "PROJECT_MISSING", rid, file, "native_project.path",
                     f"native Project {rel_path} does not exist")
            return None, None, None
        stated = native.get("sha256")
        if isinstance(stated, str) and HEX64.fullmatch(stated) and stated != state.sha256:
            self.add(ERROR, "PROJECT_HASH_MISMATCH", rid, file, "native_project.sha256",
                     f"SHA-256 of {rel_path} (LF-normalized) differs from native_project.sha256",
                     expected=state.sha256, actual=stated)
        try:
            project = loads_strict(state.content or b"", reject_duplicate_keys=True)
        except JsonFormatError as exc:
            self.add(ERROR, "PROJECT_MALFORMED", rid, file, "native_project.path",
                     f"native Project {rel_path} is not valid JSON: {exc.message}")
            return rel_path, state.content, None
        if not isinstance(project, dict) or project.get("schema") != PROJECT_SCHEMA:
            self.add(ERROR, "PROJECT_MALFORMED", rid, file, "native_project.path",
                     f"native Project {rel_path} must be a JSON object with schema {PROJECT_SCHEMA!r}")
            return rel_path, state.content, None
        return rel_path, state.content, project

    def evidence_problem(self, severity_status: str, rid: str, file: str, field_path: str, message: str,
                         **compare: Any) -> None:
        code = EVIDENCE_CODES[severity_status]
        self.add(WARNING if self.allow else ERROR, code, rid, file, field_path, message, **compare)

    def resolve_ref(self, ref_field: str, kind: str, obj: dict[str, Any], rid: str, file: str) -> EvidenceRef:
        """Resolve one evidence reference (amendment 10.4) and report problems."""
        raw_path, digest, section = obj.get("path"), obj.get("sha256"), obj.get("section")
        ref = EvidenceRef(ref_field, kind, raw_path if isinstance(raw_path, str) else None,
                          digest if isinstance(digest, str) else None,
                          section if isinstance(section, str) else None, MALFORMED)
        if isinstance(raw_path, str) and raw_path:
            rel_path = corpus_relative_path(raw_path)
            if rel_path is None or self.file_state(rel_path).escapes:
                ref.status = PATH_ESCAPES
                self.add(ERROR, "PROJECT_PATH_ESCAPES", rid, file, f"{ref_field}.path",
                         f"evidence path {raw_path!r} must be a relative path inside the corpus")
                return ref
        else:
            self.evidence_problem(MALFORMED, rid, file, f"{ref_field}.path", "an evidence path must be a non-empty string")
            return ref
        self.declared_evidence.add(rel_path)
        if raw_path != rel_path or (self.file_state(rel_path).exists and not EVIDENCE_PATH.fullmatch(rel_path)):
            self.add(ERROR, "INVALID_RECORD_LAYOUT", rid, file, f"{ref_field}.path",
                     "Use a neutral evidence filename beside a prescription.")
            return ref
        if not (isinstance(digest, str) and HEX64.fullmatch(digest)):
            self.evidence_problem(MALFORMED, rid, file, f"{ref_field}.sha256",
                                  "an evidence sha256 must be 64 lower-case hex characters")
            return ref
        if kind == "source" and not (isinstance(section, str) and section):
            self.evidence_problem(MALFORMED, rid, file, f"{ref_field}.section", "an evidence section must be a non-empty string")
            return ref
        state = self.file_state(rel_path)
        if not state.exists:
            ref.status = FILE_MISSING
            self.evidence_problem(FILE_MISSING, rid, file, f"{ref_field}.path", f"evidence file {rel_path} does not exist")
            return ref
        if state.sha256 != digest:
            ref.status = HASH_MISMATCH
            self.evidence_problem(HASH_MISMATCH, rid, file, f"{ref_field}.sha256",
                                  f"SHA-256 of {rel_path} (LF-normalized) differs from the reference",
                                  expected=state.sha256, actual=digest)
            return ref
        self.parsed_evidence(state)
        if state.parsed is None:
            ref.status = MALFORMED
            self.evidence_problem(MALFORMED, rid, file, f"{ref_field}.path",
                                  f"evidence file {rel_path} is malformed: {state.problem}")
            return ref
        if ref_field == "evidence_extract":
            # Checked before the file is stored: the hash proves which bytes are pinned, only the
            # extract's record_id says they are this record's. Section sources may name any file.
            broken = evidence_owner_problem(state.parsed, rid)
            if broken is not None:
                ref.status = MALFORMED
                self.evidence_problem(MALFORMED, rid, file, f"{ref_field}.path",
                                      f"evidence file {rel_path} is malformed: {broken}")
                return ref
        self.evidence_files[rel_path] = (state.sha256, state.content or b"")
        if kind == "source" and state.parsed["sections"].get(section) is None:
            ref.status = SECTION_MISSING
            self.evidence_problem(SECTION_MISSING, rid, file, f"{ref_field}.section",
                                  f"evidence file {rel_path} has no section {section!r}")
            return ref
        ref.status = RESOLVED
        return ref

    def collect_refs(self, record: dict[str, Any], rid: str, file: str) -> list[EvidenceRef]:
        refs: list[EvidenceRef] = []
        for ref_field, obj in iter_source_refs(record):
            refs.append(self.resolve_ref(ref_field, "source", obj, rid, file))
        extract = record.get("evidence_extract")
        if "evidence_extract" in record and not isinstance(extract, dict):
            self.evidence_problem(MALFORMED, rid, file, "evidence_extract",
                                  "evidence_extract must be an object {path, sha256}")
        if isinstance(extract, dict):
            if set(extract) - {"path", "sha256"}:
                self.evidence_problem(MALFORMED, rid, file, "evidence_extract",
                                      "Only path and sha256 are accepted in evidence_extract.")
            refs.append(self.resolve_ref("evidence_extract", "evidence_extract", extract, rid, file))
        refs.sort(key=lambda ref: ref.field)
        return refs

    # Licenses -----------------------------------------------------------------------------

    def load_licenses(self) -> None:
        candidates = [self.root / "LICENSE"]
        licenses_dir = self.root / "licenses"
        if licenses_dir.is_dir():
            candidates.extend(sorted(p for p in licenses_dir.rglob("*") if p.is_file()))
        for path in candidates:
            if not path.is_file():
                continue
            rel_path = self.rel(path)
            try:
                self.licenses[rel_path] = lf(path.read_bytes()).decode("utf-8")
            except UnicodeDecodeError:
                self.add(ERROR, "LICENSE_UNREADABLE", None, rel_path, "", f"{rel_path} is not UTF-8 text")

    def check_attributions(self, present: set[str]) -> None:
        """Check release notice associations, independently of an original-source citation."""
        file = "licenses/attributions.json"
        if file not in self.licenses:
            return
        data = self.load_json(self.root / file)
        if data is _UNREADABLE:
            return
        if not isinstance(data, dict):
            self.add(ERROR, "INVALID_FIELD", None, file, "", "Expected a map of record IDs to release notices.")
            return
        for rid, entry in data.items():
            if rid not in present or not isinstance(entry, dict):
                self.add(ERROR, "INVALID_FIELD", rid, file, rid,
                         "A notice association must name an existing record and contain an object.")
                continue
            for key in ("attribution", "redistribution"):
                if not isinstance(entry.get(key), str) or not entry[key].strip():
                    self.add(ERROR, "INVALID_FIELD", rid, file, f"{rid}.{key}", "Expected release notice text.")
            paths = entry.get("notice_paths")
            if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
                self.add(ERROR, "INVALID_FIELD", rid, file, f"{rid}.notice_paths", "Expected a list of notice paths.")
                continue
            for index, path in enumerate(paths):
                if path not in self.licenses or path == file:
                    self.add(ERROR, "LICENSE_NOTICE_MISSING", rid, file, f"{rid}.notice_paths[{index}]",
                             f"The referenced notice {path!r} is absent from the distribution.")

    # Whole corpus -------------------------------------------------------------------------

    def run(self) -> Corpus:
        if not (self.root / "records").is_dir():
            raise LensError(
                "INVALID_REQUEST",
                f"corpus root {self.root} has no records/ directory",
                hint="Pass --corpus with the directory that contains records/ (the repository root).",
                details={"corpus": str(self.root)},
            )
        corpus_files = sorted(p for p in (self.root / "records").rglob("*") if p.is_file())
        record_files = [p for p in corpus_files if p.name == "record.json"]
        exceptions = self.source_exceptions()
        loaded: list[tuple[str, dict[str, Any], str | None]] = []
        for path in record_files:
            file = self.rel(path)
            if len(path.relative_to(self.root).parts) != 4:
                self.add(ERROR, "INVALID_RECORD_LAYOUT", None, file, "",
                         "Use records/<shard>/<record_id>/record.json.")
                continue
            data = self.load_json(path)
            if data is _UNREADABLE:
                continue
            if not isinstance(data, dict):
                self.add(ERROR, "MALFORMED_JSON", None, file, "",
                         f"a record must be a JSON object, not {_json_type(data)}")
                continue
            loaded.append((file, data, self.validate_record(data, file)))

        by_id: dict[str, list[str]] = {}
        for file, data, rid in loaded:
            if rid is not None:
                by_id.setdefault(rid, []).append(file)
        for rid, files in by_id.items():
            if len(files) > 1:
                for file in files:
                    others = ", ".join(other for other in files if other != file)
                    self.add(ERROR, "DUPLICATE_RECORD_ID", rid, file, "record_id",
                             f"record_id {rid!r} is also used by {others}; neither is indexed")

        # A malformed record already has its own diagnostic. Its physically present dependencies
        # are not orphans merely because its record_id could not be decoded.
        present = set(by_id)
        for path in record_files:
            rid = path.parent.name
            if (RECORD_ID.fullmatch(rid) and self.rel(path) == f"records/{rid[5:7]}/{rid}/record.json"):
                present.add(rid)
        expected_sources = {original_source_path(rid) for rid in present}
        for source in sorted((self.root / "maintenance/provenance").rglob("*.json")):
            if self.rel(source) not in expected_sources:
                self.add(ERROR, "ORPHAN_SOURCE", None, self.rel(source), "", "This source has no matching record.")
        for rid in sorted(exceptions - present):
            self.add(ERROR, "INVALID_FIELD", rid, SOURCE_EXCEPTIONS, "record_ids", "No record has this ID.")

        normalized: list[NormalizedRecord] = []
        for file, data, rid in loaded:
            if rid is None:
                continue
            original_source = self.original_source(rid, exceptions)
            item = self.check_record(file, data, rid, original_source)
            failed = any(f.severity == ERROR and (f.file == file or f.record_id == rid) for f in self.findings)
            if item is not None and not failed:
                normalized.append(item)

        self.check_record_files(corpus_files, record_files)
        self.check_manifests(present)
        self.load_licenses()
        self.check_attributions(present)
        normalized.sort(key=lambda rec: rec.record_id)
        evidence = dict(sorted(self.evidence_files.items()))
        return Corpus(self.root, normalized, evidence, dict(sorted(self.licenses.items())),
                      sort_findings(self.findings))

    def analysis_document(self, reference: Any) -> dict[str, Any] | None:
        if not isinstance(reference, dict):
            return None
        path = corpus_relative_path(reference.get("path"))
        if path is None:
            return None
        state = self.file_state(path)
        if state.sha256 != reference.get("sha256") or state.content is None:
            return None
        self.parsed_evidence(state)
        return state.parsed if isinstance(state.parsed, dict) and state.problem is None else None

    def check_record(self, file: str, record: dict[str, Any], rid: str,
                     original_source: dict[str, str]) -> NormalizedRecord | None:
        """Identity, hash, Project, configuration, evidence and normalization checks for one record."""
        parts = file.split("/")
        shard, record_dir = parts[1], parts[2]
        if record_dir != rid:
            self.add(ERROR, "RECORD_DIR_MISMATCH", rid, file, "record_id",
                     f"record directory {record_dir!r} differs from record_id", expected=rid, actual=record_dir)
        if shard != rid[5:7]:
            self.add(ERROR, "INVALID_RECORD_LAYOUT", rid, file, "record_id",
                     "The shard must match the first two hexadecimal digits of the record ID.",
                     expected=rid[5:7], actual=shard)
        stated_hash = record.get("record_hash")
        if isinstance(stated_hash, str) and HEX64.fullmatch(stated_hash):
            computed = record_hash(record)
            if computed != stated_hash:
                self.add(ERROR, "RECORD_HASH_MISMATCH", rid, file, "record_hash",
                         "record_hash differs from the hash recomputed from the parsed record",
                         expected=computed, actual=stated_hash)

        project_path, project_bytes, project = self.load_project(record, rid, file)
        natives, project_issues = native_configurations(project)
        issues = list(project_issues) + check_configurations(record, natives)
        refs = self.collect_refs(record, rid, file)

        views = configuration_views(record, project)
        design = record.get("design") if isinstance(record.get("design"), dict) else {}
        count = design.get("configuration_count")
        if isinstance(count, int) and not isinstance(count, bool) and count != len(views):
            issues.append(Issue(ERROR, "CONFIGURATION_COUNT_MISMATCH", "design.configuration_count",
                                f"design.configuration_count is {count} but the record indexes {len(views)} "
                                "configuration(s)"))
        config_facets: dict[str, list[FacetValue]] = {}
        facts: dict[str, list[dict[str, Any]]] = {}
        project_digest = sha256_hex(project_bytes) if project_bytes is not None else None
        revision = record.get("record_revision")
        extract = self.analysis_document(record.get("evidence_extract"))
        for view in views:
            def applies(reference: dict[str, Any]) -> bool:
                document = self.analysis_document(reference)
                return document is None or analysis_applies(document, project_digest, view.configuration_id, revision)

            camera_evidence = (extract is not None and extract.get("native_project_sha256") == project_digest
                               and extract.get("record_id") == rid
                               and analysis_applies(extract, project_digest, view.configuration_id, revision))
            declares_aperture = bool(system_aperture_names(view.view))
            view.view = project_view(view.view, project, as_written=not natives,
                                     applies=applies, camera_evidence=camera_evidence)
            values, view_issues = configuration_facets(view.view, self.vocab)
            config_facets[view.configuration_key] = values
            issues.extend(view_issues)
            facts[view.configuration_key] = extract_facts(view.view, self.vocab)
            if not declares_aperture and not system_aperture_names(view.view):
                issues.append(Issue(WARNING, "NO_SYSTEM_APERTURE", "aperture",
                                    "no aperture fact is marked system_aperture: true"
                                    + (f" in configuration {view.configuration_id}" if view.configuration_id else "")))
            for fact in facts[view.configuration_key]:
                if fact["value_num"] is not None and fact["unit"] is None and not fact["fact_key"].startswith("design."):
                    issues.append(Issue(WARNING, "UNIT_UNKNOWN", fact["fact_key"],
                                        f"no unit can be inferred for numeric fact {fact['fact_key']}"))
        facets, facet_issues = record_facets(views[0].view if views else record, self.vocab)
        for issue in (*issues, *facet_issues):
            issue_file = project_path if issue.in_project and project_path else file
            self.add(issue.severity, issue.code, rid, issue_file, issue.field, issue.message)

        if project_path is None or project_bytes is None or project is None:
            return None
        native = record["native_project"]
        return NormalizedRecord(
            file=file,
            record=record,
            record_id=rid,
            revision=record.get("record_revision"),
            schema_version=record.get("record_schema_version"),
            title=record.get("title"),
            original_source=original_source,
            family_id=design.get("design_family_id") if isinstance(design.get("design_family_id"), str) else None,
            design_scope=design.get("design_scope") if isinstance(design.get("design_scope"), str) else None,
            record_hash=stated_hash,
            project_path=project_path,
            project_sha256=sha256_hex(project_bytes),
            project_bytes=project_bytes,
            engine_version=native.get("engine_version") if isinstance(native.get("engine_version"), str) else None,
            natives=natives,
            views=views,
            record_facets=facets,
            config_facets=config_facets,
            facts=facts,
            evidence_refs=refs,
        )

    def check_record_files(self, files: list[Path], record_files: list[Path]) -> None:
        folders = {path.parent for path in record_files}
        invalid = {f.file for f in self.findings if f.severity == ERROR}
        for path in files:
            if path.name == "record.json":
                continue  # checked during discovery and record validation
            file = self.rel(path)
            parts = path.relative_to(self.root).parts
            if len(parts) == 4 and path.name == "project.json":
                if path.parent not in folders:
                    self.add(ERROR, "ORPHAN_PROJECT", None, file, "", "Add record.json next to this Project.")
            elif not EVIDENCE_PATH.fullmatch(file):
                self.add(ERROR, "INVALID_RECORD_LAYOUT", None, file, "",
                         "Each prescription directory contains record.json, project.json and its referenced evidence.")
            elif file not in self.declared_evidence and self.rel(path.with_name("record.json")) not in invalid:
                self.add(ERROR, "ORPHAN_EVIDENCE", None, file, "", "This evidence is not referenced by a record.")

    def check_manifests(self, present: set[str]) -> None:
        for path in sorted((self.root / "maintenance/manifests").glob("*.json")):
            file = self.rel(path)
            if not re.fullmatch(r"intake-[0-9]{4,}\.json", path.name):
                self.add(ERROR, "INVALID_FIELD", None, file, "", "Use a numbered intake manifest filename.")
            data = self.load_json(path)
            if data is _UNREADABLE:
                continue
            if not isinstance(data, dict):
                self.add(ERROR, "MALFORMED_JSON", None, file, "", "An intake manifest must be a JSON object.")
                continue
            if set(data) - {"accepted_record_ids", "counts", "reason_counts"}:
                self.add(ERROR, "INVALID_FIELD", None, file, "", "Unexpected intake manifest fields.")
                continue
            ids = self.require(data, "accepted_record_ids",
                               lambda v: isinstance(v, list) and all(isinstance(i, str) for i in v),
                               "a list of record IDs", None, file)
            if ids is None:
                continue
            counts = data.get("counts")
            count_keys = {"inputs", "accepted", "deferred", "conversion_failed"}
            if (not isinstance(counts, dict) or set(counts) != count_keys
                    or any(type(v) is not int or v < 0 for v in counts.values())):
                self.add(ERROR, "INVALID_FIELD", None, file, "counts", "Expected nonnegative intake outcome counts.")
            elif (counts["accepted"] != len(ids)
                  or counts["inputs"] != counts["accepted"] + counts["deferred"] + counts["conversion_failed"]):
                self.add(ERROR, "BATCH_MANIFEST_MISMATCH", None, file, "counts",
                         "Outcome counts must account for the inputs and accepted record IDs.")
            reasons = data.get("reason_counts", {})
            if not isinstance(reasons, dict) or any(type(v) is not int or v < 0 for v in reasons.values()):
                self.add(ERROR, "INVALID_FIELD", None, file, "reason_counts", "Expected nonnegative reason counts.")
            seen: set[str] = set()
            for index, rid in enumerate(ids):
                if rid not in present or rid in seen:
                    self.add(ERROR, "BATCH_MANIFEST_MISMATCH", rid, file, f"accepted_record_ids[{index}]",
                             "The record ID must name an existing record once per manifest.")
                seen.add(rid)


def load_corpus(root: Path | str, *, allow_unresolved_evidence: bool = False,
                vocabulary: Vocabulary | None = None) -> Corpus:
    """Discover, validate and normalize the corpus under `root` (the directory containing records/).

    Corpus problems are returned as findings (sorted by file, field, code); only a missing records/
    directory raises (`INVALID_REQUEST`). With `allow_unresolved_evidence`, broken evidence
    references become warnings and are stored with their failure status.
    """
    return _Loader(Path(root), allow_unresolved_evidence, vocabulary or load_vocabulary()).run()
