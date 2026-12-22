"""Explicit source review and material changes to an exported native Project.

The indexed Project stays authoritative. No material is resolved here and no report is
written to the corpus. A caller can keep a report alongside a downstream design attempt.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from . import output
from .canonical import JsonFormatError, canonical_json, json_equal, loads_strict, sha256_lf, sha256_text
from .corpus import PROJECT_SCHEMA
from .errors import LensError
from .project_facts import _number
from .query import project_bytes
from .store import Index

__all__ = ["inspect_donor", "audit_material_substitution"]


def _invalid(message: str) -> LensError:
    return LensError("INVALID_REQUEST", message)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _invalid(f"{name} must be a nonempty string")
    return value


def _by_id(items: Any, key: str) -> dict[str, dict[str, Any]]:
    """Preserve native order and reject ambiguous addresses before comparing Projects."""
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


def _numeric_data(value: Any) -> bool:
    if isinstance(value, list):
        return bool(value) and all(_numeric_data(item) for item in value)
    return _number(value) is not None


def _material(definition: dict[str, Any]) -> dict[str, Any]:
    """Require a declared law, data and band. The engine checks the law and its validity."""
    dispersion = definition.get("dispersion")
    if not isinstance(dispersion, dict) or not any(
            _numeric_data(value) for key, value in dispersion.items() if key != "kind"):
        raise _invalid(f"{definition['material_id']!r} has no numeric dispersion data")
    _text(dispersion.get("kind"), "dispersion.kind")
    band = definition.get("valid_band_nm")
    if not isinstance(band, dict):
        raise _invalid("expected valid_band_nm for each declared material")
    low, high = _number(band.get("min_nm")), _number(band.get("max_nm"))
    if low is None or high is None or not 0 < low <= high:
        raise _invalid("expected positive ordered valid_band_nm endpoints")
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
    if not isinstance(project, dict) or project.get("schema") != PROJECT_SCHEMA:
        raise _invalid(f"expected a {PROJECT_SCHEMA} document")
    entries = _by_id(project.pop("model_materials", []), "material_id")
    materials = {key: _material(value) for key, value in entries.items()}
    gaps = []
    for model_id, entry in _by_id(project.get("optical_models", []), "model_id").items():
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
            if definition is None and material_id not in ("AIR", "VACUUM"):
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


def _notice(index: Index, record_id: str) -> dict[str, Any] | None:
    """Expose only the fields of this donor's distribution notice."""
    licenses = index.licenses()
    try:
        association = json.loads(licenses.get("licenses/attributions.json", "{}")).get(record_id)
        if association is None:
            return None
        notice = {key: association[key] for key in ("attribution", "redistribution", "notice_paths")}
        if any(path not in licenses for path in notice["notice_paths"]):
            raise LensError("INDEX_UNAVAILABLE", "the donor's distribution notice is missing")
        return notice
    except (AttributeError, KeyError, TypeError, json.JSONDecodeError):
        raise LensError("INDEX_UNAVAILABLE", "the distribution notice association is damaged") from None


def _donor(
    index: Index, record_id: str, revision: int, configuration: str | None,
) -> tuple[dict[str, Any], _Project]:
    _text(record_id, "record_id")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        raise _invalid("revision must be a positive integer")
    record = index.get_record(record_id, revision)
    pk = record["record_pk"]
    # A record can index just one of several native configurations.
    if configuration is None and len(index.project(pk)["native_configuration_ids"]) > 1:
        raise _invalid("select a configuration for a multi-configuration donor")
    config = index.configuration(pk, configuration)
    data = project_bytes(index, record_id, revision=revision)
    expected = record["record"]["native_project"]["sha256"]
    if sha256_lf(data) != expected or record["project_sha256"] != expected:
        raise LensError("INDEX_UNAVAILABLE", "the Project does not match the donor record")
    project = _split_project(data)
    source = index.original_source(pk)
    notice = _notice(index, record_id)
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
