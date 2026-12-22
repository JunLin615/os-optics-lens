"""Explicit source review and material changes to an exported native Project.

The indexed Project stays authoritative. No material is resolved here and no report is
written to the corpus. A caller can keep a report alongside a downstream design attempt.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from . import corpus, output
from .canonical import HEX64, JsonFormatError, canonical_json, json_equal, loads_strict, sha256_lf, sha256_text
from .errors import LensError
from .normalize import native_configurations
from .store import Index

__all__ = ["inspect_donor", "audit_material_substitution"]


def _invalid(message: str) -> LensError:
    return LensError("INVALID_REQUEST", message)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _invalid(f"{name} must be a nonempty string")
    return value


def _by_id(items: Any, key: str, *, nullable: bool = False) -> dict[str, dict[str, Any]]:
    """Preserve native order and reject ambiguous addresses before comparing Projects."""
    if items is None and nullable:
        return {}
    if not isinstance(items, list):
        raise _invalid(f"expected an array of objects with {key}")
    result = {}
    for item in items:
        if not isinstance(item, dict):
            raise _invalid(f"expected an object with {key}")
        name = _text(item.get(key), key)
        if name in result:
            raise _invalid(f"duplicate {key} {name!r}")
        result[name] = item
    return result


_AMBIENT = ("AIR", "VACUUM")
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _decimal(value: Any) -> Decimal:
    """Keep native decimal strings exact, even for limits closer than a float can distinguish."""
    if isinstance(value, (int, float, str)) and _DECIMAL.fullmatch(str(value)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            pass
    raise _invalid("expected a finite decimal number in the material declaration")


def _series(values: Any, *, rows: bool = False) -> int:
    if not isinstance(values, list) or not values:
        raise _invalid("expected nonempty arrays of dispersion data")
    for value in values:
        if rows:
            _series(value)
        else:
            _decimal(value)
    return len(values)


def _dispersion(law: Any) -> None:
    """Check the numeric fields the declared law uses, without evaluating the law."""
    if not isinstance(law, dict):
        raise _invalid("expected a dispersion object")
    kind = _text(law.get("kind"), "dispersion.kind")
    if kind == "CONSTANT_INDEX":
        _decimal(law.get("refractive_index"))
        return
    if kind == "HERZBERGER":
        if _series(law.get("coefficients")) != 6:
            raise _invalid("expected six Herzberger coefficients")
        return
    if kind == "SELLMEIER":
        keys = ("b", "c_um2")
    elif kind == "TABULATED":
        keys = ("wavelength_nm", "refractive_index")
        if law.get("max_interpolation_error") is not None:
            _decimal(law["max_interpolation_error"])
    elif kind == "POWER_SERIES":
        keys = ("coefficients", "exponents")
    elif kind == "TEMPERATURE_SELLMEIER":
        keys = ("s_coefficients", "pole_coefficients_um")
        if _series(law.get("temperature_k_range")) != 2:
            raise _invalid("expected a temperature range with two endpoints")
        _decimal(law.get("reference_temperature_k"))
    else:
        raise _invalid(f"unsupported dispersion.kind {kind!r}")
    left, right = (_series(law.get(key), rows=kind == "TEMPERATURE_SELLMEIER") for key in keys)
    if left != right or (kind == "TABULATED" and left < 2):
        raise _invalid(f"expected matching {keys[0]} and {keys[1]} series for {kind}")
    if kind == "POWER_SERIES" and any(type(e) is not int for e in law["exponents"]):
        raise _invalid("expected integer exponents for POWER_SERIES")


def _material(definition: dict[str, Any]) -> dict[str, Any]:
    """Fingerprint the original declaration. The engine checks physical validity."""
    if definition["material_id"] in _AMBIENT:
        raise _invalid("AIR and VACUUM are reserved media")
    _dispersion(definition.get("dispersion"))
    crystal = definition.get("birefringence")
    if crystal is not None:
        if not isinstance(crystal, dict):
            raise _invalid("expected a birefringence object")
        _dispersion(crystal.get("extraordinary"))
    band = definition.get("valid_band_nm")
    if not isinstance(band, dict) or not 0 < _decimal(band.get("min_nm")) < _decimal(band.get("max_nm")):
        raise _invalid("expected 0 < min_nm < max_nm in valid_band_nm")
    result: dict[str, Any] = {"material_sha256": sha256_text(canonical_json(definition))}
    copy = definition.get("copied_from")
    if copy is not None:
        if not isinstance(copy, dict):
            raise _invalid("expected a native copied_from object")
        result["copied_from"] = {key: _text(copy.get(key), key)
                                 for key in ("catalog_version", "material_id", "source_edition")}
    return result


@dataclass(frozen=True)
class _Project:
    fixed: dict[str, Any]
    gaps: list[dict[str, Any]]
    definitions: dict[str, str]


def _split_project(data: bytes) -> _Project:
    """Separate material assignments from everything that must stay fixed during this step.

    Work only on the fresh parse. A surface id is local to its model. Multiple uses of one
    model share the same assignment. Configurations override poses and sources, not media.
    """
    if not isinstance(data, bytes):
        raise _invalid("expected native Project bytes")
    try:
        project = loads_strict(data, reject_duplicate_keys=True)
    except JsonFormatError as exc:
        raise _invalid(f"invalid native Project: {exc.message}") from None
    if not isinstance(project, dict) or project.get("schema") != corpus.PROJECT_SCHEMA:
        raise _invalid(f"expected a {corpus.PROJECT_SCHEMA} document")
    entries = _by_id(project.pop("model_materials", None), "material_id", nullable=True)
    materials = {key: _material(value) for key, value in entries.items()}
    gaps = []
    for model_id, entry in _by_id(project.get("optical_models"), "model_id", nullable=True).items():
        model = entry.get("model")
        if not isinstance(model, dict):
            raise _invalid(f"missing native model for {model_id!r}")
        if _text(model.get("model_kind"), "model_kind") != "SURFACE_SEQUENCE":
            continue
        surfaces = list(_by_id(model.get("surfaces"), "surface_id"))
        media = model.pop("media", [])
        if not isinstance(media, list) or len(media) != len(surfaces) - 1:
            raise _invalid(f"{model_id!r} must have one medium per pair of consecutive surfaces")
        for i, material_id in enumerate(media):
            _text(material_id, "material_id")
            definition = materials.get(material_id)
            if definition is None and material_id not in _AMBIENT:
                raise _invalid(f"{model_id!r} references an undefined material {material_id!r}")
            gaps.append({
                "model_id": model_id, "from_surface_id": surfaces[i], "to_surface_id": surfaces[i + 1],
                "material_id": material_id, **(definition or {"material_sha256": None}),
            })
    return _Project(project, gaps, {key: value["material_sha256"] for key, value in materials.items()})


def _definition_changes(before: _Project, after: _Project) -> list[dict[str, Any]]:
    """Include edited, added or removed declarations even when no sequence gap uses them."""
    old, new = before.definitions, after.definitions
    used_before = {gap["material_id"] for gap in before.gaps}
    used_after = {gap["material_id"] for gap in after.gaps}
    return [
        {"material_id": key, "before_sha256": old.get(key), "after_sha256": new.get(key),
         "referenced_before": key in used_before, "referenced_after": key in used_after}
        for key in sorted(old.keys() | new.keys()) if old.get(key) != new.get(key)
    ]


def _source(index: Index, pk: int) -> dict[str, Any]:
    """Check the citation fields returned by the store against the corpus rules."""
    source = index.original_source(pk)
    kind = source["type"]
    if kind not in corpus.SOURCE_TYPES:
        raise LensError("INDEX_UNAVAILABLE", "invalid original source type")
    for key in ("reference", "locator", "assignee", "title"):
        if key == "reference" or key in source:
            value = _text(source.get(key), key)
            if corpus.INTAKE_REFERENCE.search(value):
                raise LensError("INDEX_UNAVAILABLE", "invalid original source citation")
    if kind == "patent" and not corpus.PATENT_PUBLICATION.fullmatch(source["reference"].strip()):
        raise LensError("INDEX_UNAVAILABLE", "invalid patent reference")
    for key in ("publication_date", "priority_date"):
        if key in source and not corpus._iso_date(source[key]):
            raise LensError("INDEX_UNAVAILABLE", "invalid original source date")
    return source


def _notice(index: Index, record_id: str) -> dict[str, Any] | None:
    """Validate and expose only this donor's optional distribution notice."""
    licenses = index.licenses()
    file = "licenses/attributions.json"
    associations = loads_strict(licenses.get(file, "{}"), reject_duplicate_keys=True)
    if not isinstance(associations, dict):
        raise LensError("INDEX_UNAVAILABLE", "invalid distribution notice associations")
    if record_id not in associations:
        return None
    entry = associations[record_id]
    paths = entry["notice_paths"]
    if not isinstance(paths, list) or any(
            not isinstance(path, str) or path == file or path not in licenses for path in paths):
        raise LensError("INDEX_UNAVAILABLE", "invalid distribution notice paths")
    return {"attribution": _text(entry["attribution"], "attribution"),
            "redistribution": _text(entry["redistribution"], "redistribution"), "notice_paths": paths}


def _indexed_project(index: Index, row: dict[str, Any]) -> _Project:
    """Cross-check the retained record identity, native Project and configuration views."""
    pk = row["record_pk"]
    record = row["record"]
    native = record["native_project"]
    info = index.project(pk)
    if (not isinstance(native, dict) or record["record_id"] != row["record_id"]
            or type(record["record_revision"]) is not int
            or record["record_revision"] != row["revision"] or record["record_hash"] != row["record_hash"]
            or not HEX64.fullmatch(row["record_hash"]) or native.get("engine_version") != row["engine_version"]
            or native["sha256"] != row["project_sha256"] or info["sha256"] != row["project_sha256"]):
        raise LensError("INDEX_UNAVAILABLE", "the donor record and Project metadata disagree")
    # The store verifies the Project bytes against info["sha256"] on every read.
    project = _split_project(index.project_bytes(pk))
    natives, issues = native_configurations(project.fixed)
    ids = [native.configuration_id for native in natives]
    configs = index.configurations(pk)
    if (issues or ids != info["native_configuration_ids"] or not configs
            or len(configs) != row["configuration_count"]):
        raise LensError("INDEX_UNAVAILABLE", "the donor's indexed configurations disagree with the Project")
    for config in configs:
        cid = config["configuration_id"]
        view = config["view"]
        if (cid not in (ids or [None]) or config["native"] != bool(ids)
                or view["record_id"] != row["record_id"] or not json_equal(view["record_revision"], row["revision"])
                or view["configuration"]["configuration_id"] != cid
                or view["configuration"]["native"] is not config["native"]):
            raise LensError("INDEX_UNAVAILABLE", "invalid donor configuration identity")
    return project


def _donor(
    index: Index, record_id: str, revision: int, configuration: str | None,
) -> tuple[dict[str, Any], _Project]:
    _text(record_id, "record_id")
    if type(revision) is not int or not 1 <= revision <= corpus.MAX_REVISION:
        raise _invalid(f"revision must be an integer from 1 to {corpus.MAX_REVISION}")
    if configuration is not None:
        _text(configuration, "configuration")
    try:
        record = index.get_record(record_id, revision)
        pk = record["record_pk"]
        project = _indexed_project(index, record)
        config = index.configuration(pk, configuration)
        source = _source(index, pk)
        notice = _notice(index, record_id)
    except LensError as exc:
        if exc.code not in ("INVALID_REQUEST", "INTERNAL"):
            raise
        raise LensError("INDEX_UNAVAILABLE", f"invalid indexed donor: {exc.message}") from None
    except (KeyError, TypeError, ValueError, sqlite3.Error):
        raise LensError("INDEX_UNAVAILABLE", "the indexed donor metadata is damaged") from None
    # A record can index just one of several native configurations.
    if configuration is None and len(project.fixed.get("configurations") or []) > 1:
        raise _invalid("select a configuration for a multi-configuration donor")
    unconfirmed = []
    if source["type"] != "self_built" and "locator" not in source:
        unconfirmed.append("provenance.locator")
    if notice is None:
        unconfirmed.append("license")
    if not project.gaps:
        unconfirmed.append("media")
    result = {
        "record_id": record_id, "revision": revision, "record_hash": record["record_hash"],
        "configuration_id": config["configuration_id"],
        "native_project": {"sha256": record["project_sha256"], "engine_version": record["engine_version"]},
        "provenance": source, "license": notice, "unconfirmed": unconfirmed,
        "material_validation": "NOT_PERFORMED",
    }
    return result, project


def _response(index: Index, result: dict[str, Any], max_output_bytes: int | None) -> dict[str, Any]:
    budget = output.check_max_output_bytes(max_output_bytes, "max_output_bytes")
    return output.finalize({"ok": True, "snapshot": output.snapshot_info(index), "result": result}, budget)


def inspect_donor(index: Index, record_id: str, *, revision: int, configuration: str | None = None,
                  max_output_bytes: int | None = None) -> dict[str, Any]:
    """Review a pinned donor's original citation, distribution terms and native media.

    A notice is supplied for review and does not establish permission for any specific use.
    Select a configuration explicitly when the donor has more than one.
    """
    result, project = _donor(index, record_id, revision, configuration)
    result["media"] = project.gaps
    return _response(index, result, max_output_bytes)


def _version(gap: dict[str, Any] | None, declared: str | None, name: str) -> str | None:
    native = gap.get("copied_from", {}).get("catalog_version") if gap else None
    if declared is not None:
        _text(declared, name)
        if native is not None and declared != native:
            raise _invalid(f"{name} conflicts with the Project's copied_from.catalog_version")
    return native or declared


def audit_material_substitution(
    index: Index, record_id: str, *, revision: int, model_id: str, from_surface_id: str,
    requested_material_id: str, configuration: str | None = None, candidate_project: bytes | None = None,
    failure: str | None = None, source_catalog_version: str | None = None, target_catalog_version: str | None = None,
    max_output_bytes: int | None = None,
) -> dict[str, Any]:
    """Compare a material-only edit with the pinned Project, or retain a failed attempt.

    Supply exactly one of candidate_project (native JSON bytes) and failure (reason).
    Catalog versions supplement missing native metadata. They cannot override it.
    The status compares declarations for the requested gap. It never certifies material
    validity or optical performance. Other affected gaps and definition changes are reported.
    """
    if (candidate_project is None) == (failure is None):
        raise _invalid("supply exactly one of candidate_project and failure")
    _text(requested_material_id, "requested_material_id")
    _text(model_id, "model_id")
    _text(from_surface_id, "from_surface_id")
    result, donor = _donor(index, record_id, revision, configuration)
    gaps = donor.gaps
    position = next((i for i, gap in enumerate(gaps)
                     if gap["model_id"] == model_id and gap["from_surface_id"] == from_surface_id), None)
    if position is None:
        raise _invalid("the donor has no medium at the requested model_id and from_surface_id")
    before = gaps[position]
    after = None
    attempt: dict[str, Any] = {"requested_material_id": requested_material_id, "before": before}
    if candidate_project is None:
        attempt.update(status="FAILED", reason=_text(failure, "failure"))
    else:
        candidate = _split_project(candidate_project)
        if not json_equal(donor.fixed, candidate.fixed):
            raise _invalid("only media and model_materials may change in a material substitution")
        updated = candidate.gaps
        after = updated[position]
        if after["material_id"] != requested_material_id:
            status = "MISMATCH"
        elif before == after:
            status = "UNCHANGED"
        else:
            status = "CHANGED"
        attempt.update(
            status=status, candidate_project_sha256=sha256_lf(candidate_project), after=after,
            definition_changes=_definition_changes(donor, candidate),
            other_changes=[{"before": old, "after": new} for i, (old, new) in enumerate(zip(gaps, updated))
                           if i != position and old != new],
        )
    for key, gap, version in (("source_catalog_version", before, source_catalog_version),
                              ("target_catalog_version", after, target_catalog_version)):
        attempt[key] = _version(gap, version, key)
        if attempt[key] is None:
            result["unconfirmed"].append(f"substitution.{key}")
    result["substitution"] = attempt
    return _response(index, result, max_output_bytes)
