# Review a donor and audit a material substitution

Use `os_optics_lens.reuse` for a deliberate source review before adapting a prescription.
The functions work offline with the [existing index](INDEX_SCHEMA.md). They leave the
corpus, search results and exported Project unchanged.

## Review the source and terms

Pin a record ID and revision from the selected candidate. Supply `configuration` for a
multi-configuration Project, even when the record indexes just one of its native
configurations. A single native configuration is selected automatically. A Project
with none returns `configuration_id=None`.

```python
from os_optics_lens.reuse import inspect_donor
from os_optics_lens.store import open_index

with open_index() as index:
    review = inspect_donor(index, "lens-00219ae7141e", revision=2)
    donor = review["result"]
    print(donor["provenance"], donor["license"], donor["unconfirmed"])
    if donor["license"]:
        notices = index.licenses()
        for path in donor["license"]["notice_paths"]:
            print(notices[path])
```

Read the original citation, locator, attribution, redistribution terms and applicable
notices before reuse. Verify that they cover the intended use. A citation alone gives
no permission. Keep required notices with a distribution. A source may describe a
starting topology or a derived design. Check the locator before claiming that the native
surfaces match a particular published table.

An omitted publication locator or an absent notice association is listed in
`unconfirmed`. A malformed citation, broken notice link or disagreement between
the indexed record, Project and configuration identities raises `INDEX_UNAVAILABLE`.
The review checks the stored record hash against the indexed record metadata.
The index builder verifies that hash against the full record at build time.

The response includes the index snapshot and a `result` with the following fields.

| Field | Meaning |
| --- | --- |
| `record_id`, `revision`, `record_hash`, `configuration_id` | Identity of the indexed donor and the selected state. |
| `native_project` | SHA-256 of the LF-normalized Project bytes and the recorded engine version. |
| `provenance` | The [original source](../CONTRIBUTING.md#identify-the-original-source) and any supplied publication details and locator. |
| `license` | This record's `attribution`, `redistribution` and `notice_paths`, or null when no association exists. |
| `unconfirmed` | Missing publication locator, missing license association or absence of native medium intervals, listed by field name. |
| `material_validation` | Always `NOT_PERFORMED`. Lens compares declared records. The engine validates optical data. |
| `media` | One row for each gap between consecutive surfaces in each native `SURFACE_SEQUENCE` model, in Project order. |

Each gap carries `model_id`, `from_surface_id`, `to_surface_id` and `material_id`.
Surface IDs are local to the model. The gap between the first two surfaces is
`media[0]` in that model. Multiple instances of one model share its assignments.
Native IDs do not imply published surface numbers or a global ray traversal order.
Configurations share the model definitions. This review does not evaluate their poses.

`material_sha256` fingerprints the entire declared `model_materials` entry, serialized
as UTF-8 with Lens `canonical_json`. A change of edition, description or optical law
can change that fingerprint. The reserved media `AIR` and `VACUUM` have null
fingerprints and cannot be redeclared. An omitted or null `model_materials` or
`optical_models` library contributes no entries. Every other medium used by a
sequence must have a declaration. The native `copied_from` fields are present when
supplied.

## Check one requested gap

After review, use the same index snapshot, ID, revision and configuration for the
native Project and its audit. The example checks an unchanged export as a control.
For an actual substitution, pass the edited Project bytes and requested material ID.

```python
from os_optics_lens.query import project_bytes
from os_optics_lens.reuse import audit_material_substitution, inspect_donor
from os_optics_lens.store import open_index

with open_index() as index:
    record_id = "lens-00219ae7141e"
    review = inspect_donor(index, record_id, revision=2)
    gap = review["result"]["media"][0]
    data = project_bytes(index, record_id, revision=2)
    report = audit_material_substitution(
        index, record_id, revision=2, model_id=gap["model_id"],
        from_surface_id=gap["from_surface_id"], requested_material_id=gap["material_id"],
        candidate_project=data,
    )
    assert report["result"]["substitution"]["status"] == "UNCHANGED"
```

Provide exactly one of `candidate_project` (native JSON bytes) and `failure` (a nonempty
reason from an unsuccessful attempt). The result retains the donor identity, source
and terms. In place of `media` it contains `substitution`, including the requested ID,
the original gap in `before` and the status.

| Status | Meaning |
| --- | --- |
| `CHANGED` | The gap has the requested ID and its assignment or material fingerprint changed. |
| `UNCHANGED` | The requested ID was present and the fingerprint stayed the same. |
| `MISMATCH` | The observed material ID differs from the requested ID. |
| `FAILED` | The caller supplied a failure reason. The report keeps `reason` and makes no claim about a resulting Project. |

A candidate adds the LF-normalized `candidate_project_sha256`, observed gap in `after`
and `other_changes` with before and after rows for every other affected gap. This
catches changes shared across models even when the material ID stays the same.

`definition_changes` lists every added, changed or removed material declaration by
`material_id`. Each row gives `before_sha256` and `after_sha256`, with null for an
absent declaration. The flags `referenced_before` and `referenced_after` show whether
any surface-sequence gap used that ID. An unused addition can leave the requested
gap `UNCHANGED`. Preserve both Projects to recover full records.

The selected gap's `source_catalog_version` and `target_catalog_version` come from
`copied_from.catalog_version` when available. Supply the same-named arguments for
known external versions, including a failed attempt's target. Conflicts with a native
version are rejected. Unknown versions are null and listed in `unconfirmed`.
Retain the report for each attempt with the downstream study, including failures.

All Project content outside `model_materials` and surface-sequence `media` must remain
equal, including list order. Audit the material step before any geometry or focus
adjustment. Each declaration must give a vacuum wavelength interval with
`0 < min_nm < max_nm`. Lens compares decimal strings exactly. It checks finite
numeric data and matching series for `CONSTANT_INDEX`, `SELLMEIER`, `TABULATED`,
`POWER_SERIES`, `HERZBERGER` and `TEMPERATURE_SELLMEIER`. These checks cover
declaration structure only. Run material resolution and full Project validation
with the engine before first-order recovery or ray tracing.
`CHANGED` establishes no optical equivalence or performance.

Both functions use the [retrieval output budget](RETRIEVAL.md) through
`max_output_bytes` and raise `LensError` on malformed requests, unavailable records,
damaged Project bytes or oversized output. An envelope with `ok=True` means that the
report was produced. Check the substitution status and missing information separately.
