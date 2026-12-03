# The Sigma full-frame expansion series

This note records how the Sigma records were prepared, so a reviewer can repeat the work and check
every claim. It covers the scope the series took from
[issue #17](https://github.com/JunLin615/os-optics-lens/issues/17), the one source it uses, the
conversion method, the acceptance rule actually applied, the tooling fixed on the way, and the
limits a consumer should read before using a record.

- **Engine:** public `os-optics` **0.14.0**, catalog release **2026-11-25.1** (comparison only)
- **Format:** `csv-surface-table/1`, the only prescription format `0.14.0` reads
- **Batch:** `records/flaresim-sigma/batch-sigma-1.json`
- **Source:** the [FlareSim lens corpus](https://github.com/LocalStarlight/flaresim_nuke) at revision
  [`0e28ead9a3ec4898c7568f27b1ce8c0de6df7a08`](https://github.com/LocalStarlight/flaresim_nuke/tree/0e28ead9a3ec4898c7568f27b1ce8c0de6df7a08)
  (MIT), directory `lenses/lens_files/`

## Scope

The series targets Sigma-branded **full-frame photography lenses**. Each native Project represents
one optical position: a prime, or the position a zoom file states.

The corpus states **no format**, so the format is read from the product name, and only where the
name states it. Sigma's `DG` marks a full-frame design and its `DC` marks an APS-C design, so:

| Product name | Decision | Files |
|---|---|---|
| states `DC` | outside this series | 16, deferred `FORMAT_OUTSIDE_SERIES` |
| states `DG`, or states no format token | a full-frame series member | 78 |

The 16 APS-C (`DC`) designs are the subject of [issue #18](https://github.com/JunLin615/os-optics-lens/issues/18);
this batch defers them and does not model them at a full-frame field. A name that states no token
is not evidence of a format, so those 37 files stay in the series — the [limits](#known-limits)
name the few whose product line suggests a smaller sensor.

## One source, one kind of claim

The surface table is read from the corpus file; the corpus is the direct source of every record.
A patent number in a file header is a **citation the corpus supplies**, never a transcription this
batch performed, so a record never claims to reproduce a publication.

The corpus states no field, no format and no wavelength. The record therefore derives the modelled
field from the series format (§ Conversion method, step 5), states the C-d-F sampling set, and
claims no format facet: `image_format.format_basis` begins `NOT_STATED`.

The FlareSim corpus carries an MIT license. The records keep the source file's SHA-256, the pinned
revision and the file URL. [FlareSim MIT notice](../licenses/FlareSim-MIT.txt)

## Inventory

The pinned corpus revision holds **1370 `.lens` files**; **94** are Sigma-branded. The manifest has
one row per input, so the inventory, the accepted records and the deferrals reconcile.

| Outcome | Count |
|---|---|
| Inputs | 94 |
| Accepted records | 22 |
| Deferred, with a reason code | 72 |
| Conversion failed (the Engine refused the table) | 0 |

| Deferral reason | Count |
|---|---|
| `FIELD_NOT_TRACED` | 46 |
| `FORMAT_OUTSIDE_SERIES` | 16 |
| `FIELD_BEYOND_DESIGN` | 9 |
| `NO_SINGLE_STOP` | 1 |
| **Total deferred** | **72** |

No two inputs produced a byte-identical Project, so the manifest carries no `DUPLICATE_PROJECT` row.
The one `NO_SINGLE_STOP` row is the 600 mm f/8 mirror: a reflecting design states no stop plane the
sequential import can carry.

The 22 accepted records, by the focal length the source states:

| Source focal length | Accepted |
|---|---|
| Under 36 mm | 3 |
| 36 to under 86 mm | 7 |
| 86 to under 201 mm | 12 |

### The aperture the Project admits

The stop is sized so that the **paraxial** entrance pupil gives the f-number the product name
states. The clear apertures are then derived from the traceable beam, and where the fastest cone's
marginal ray does not clear a derived aperture, the Project admits a slower cone than the name
states. The record states both numbers, so the difference is visible rather than implied:

| | Meaning | Basis |
|---|---|---|
| `aperture.f_number` | the aperture ratio the product name states | `SOURCE_STATED` |
| `aperture.entrance_pupil_f_number` | the cone the committed Project admits at the vacuum d line, 587.721865 nm, as the contribution checker computes it | `PROJECT_DERIVED` |

Three of the 22 records admit the stated ratio (the stop is their limiting aperture). Nineteen
admit a slower one, by a factor of 1.01 to 1.78. A reader comparing a Project against a photograph
should use the admitted value.

## Conversion method

The conversion is source-specific preparation and lives in a scratch workspace outside this
checkout: a `.lens` reader, a model-glass fitter, an aperture synthesiser and a Project builder.
Only the native Projects and their metadata are committed.

Per file:

1. **Read the file.** The corpus prints, per surface, the radius, the axial thickness, the
   refractive index, the Abbe number, the element outline diameter and a coating column, plus one
   stop plane. A row with no index is air. A zero radius is a plane.
2. **Model the glass.** Each glass is a three-term Sellmeier fitted to a two-term Cauchy curve
   through the file's **own** `nd` and `vd`, written into the Project's inline `[materials]` table
   with `index_reference = AIR`. The nearest published catalog glass is recorded as a comparison and
   its difference, and is **never substituted** — the contribution contract forbids the swap this
   series' Nikon batch used.
3. **Read the stated aperture.** The f-number comes from the product name. Where a file is titled
   with a bare patent example and its `name:` line states no aperture (21 files), the f-number comes
   from the corpus file's own name, which carries the product designation. A name that states a
   range (`F4.5-5.6`) contributes its first value, which matches the position the file models: every
   such file prints the wide-end focal length in its `focal_length` header.
4. **Size the stop and derive the apertures.** The stop plane is the one the file marks; its
   opening is solved so the paraxial entrance pupil gives the stated f-number. Each surface's clear
   semi-diameter is then the unvignetted envelope of the axial marginal ray and the chief ray of the
   modelled field, with a 7 per cent mechanical allowance, capped where the steeper neighbouring
   surface sags half the glass thickness. A refused geometry is retried 7 per cent tighter per
   attempt. The Project's admitted entrance-pupil f-number is reported beside the stated one (§ The
   aperture the Project admits).
5. **Choose the modelled field.** The angle subtended by the **full-frame diagonal (43.2666 mm)** at
   the file's stated focal length, sampled at 0, 0.7 and 1.0 of that angle. The format is a series
   decision applied to every file, not a per-file guess.
6. **Place the image plane at the paraxial focus.** The exit vertex plus the paraxial back focal
   distance, not the sum of the printed thicknesses, so a collimated beam focuses on the plane.
7. **Import and check.** The surface table is imported as `csv-surface-table/1`; the Project is
   checked, the optical solids are inspected, and the paraxial focal length and back focal distance
   are computed **at the vacuum d line, 587.721865 nm**, the wavelength the record states
   ([Wavelength convention](#wavelength-convention)).
8. **Verify the fields.** Each field's chief ray is traced at F, d and C; its arrival at the image
   plane is the modelled image height, and the difference from `EFL · tan θ` is the distortion the
   record reports.

## What differs from the Nikon FX batch

| | Nikon FX (`nikon-fx-2`) | Sigma (`flaresim-sigma`) |
|---|---|---|
| Glass | the nearest catalog glass substitutes for the source glass | a Sellmeier is fitted to the file's own `nd` and `vd`; the catalog glass is a comparison only |
| Field | the nominal FX diagonal at the design focal length | the full-frame diagonal at the file's stated focal length, declared once for the series |
| Format evidence | file names (`DX`, `IX`, 1-series excluded) | file names (`DC` deferred to issue #18) |
| Paraxial check | at the d line the record declares | at 587.721865 nm (the vacuum d line) — the same label, now the same quantity |
| Record name | the product name | the product name, or the corpus file name where the header is a bare patent example |

The aperture derivation, the image-plane rule, the distortion gate and the record shape are the
same as the Nikon batch, which is what makes the two series comparable.

## The acceptance rule

A candidate becomes a record only when all four hold:

| Gate | Rule |
|---|---|
| Paraxial | the engine's focal length is within `atol + rtol · f` of the focal length the file states, with `atol = 1e-5 mm` and `rtol` the larger of half a unit in the last digit the file printed and 0.5 per cent |
| Project | the engine accepts the surface table and every field's source |
| Optical solids | every element body closes as a solid at the derived apertures |
| Field | the chief ray of every declared field reaches the image plane at some sampling wavelength |

The batch also screened for absolute distortion within **12 per cent** at the two off-axis samples.
The chief-ray and distortion gates describe these modelled samples; actual geometric coverage and
image quality remain unconfirmed. No gate was relaxed to raise the yield.

## Tooling fixed during this batch

These are repairs to the preparation tooling in the scratch workspace, not changes to the method.

1. **Stated aperture fell back to nothing** when a file's `name:` line was a bare patent example.
   The batch now reads the f-number from the corpus file's name in that case (21 inputs).
2. **The chief-ray solver gave up where a valid ray exists.** Its linear guess at the starting
   height can leave the prescription at a steep field; it now halves the guess towards the axis
   until the ray is defined and solves from there. The 0.7 field of 39 inputs traced after the fix;
   one input's outcome moved from `FIELD_NOT_TRACED` to `FIELD_BEYOND_DESIGN`. No input was accepted
   because of it, and no gate changed.
3. **The paraxial check was computed at 587.72 nm** (the vacuum d line) while the record labelled it
   587.5618 nm (air). It was then computed at the stated value; revision 2 states and computes the
   vacuum d line, 587.721865 nm ([Wavelength convention](#wavelength-convention)).
4. **Record text corrections:** the field basis now names the series diagonal rather than the file's
   own outline; the image-circle estimate is described as the traced image height it is; the format
   basis says nothing is claimed; a product name that spans a focal range marks the design as a zoom
   family; a file titled with a bare patent example takes its record name from the corpus file name.
5. **Every clear aperture was capped at 7.76 mm.** The sag scan that bounds a surface stopped at a
   fixed 8 mm, so a fast lens was clipped to a 15.5 mm barrel: the 85 mm f/1.4 Project admitted
   f/5.4. The scan now runs out to the beam the surface must carry. Every record was rebuilt; the
   accepted count did not change, the apertures did, and each record now also reports the
   entrance-pupil f-number its own apertures admit.
6. **The batch runner gained two screens** so the manifest accounts for every input: a
   `FORMAT_OUTSIDE_SERIES` row for a name that states a token outside the series, and a
   `DUPLICATE_PROJECT` row for a Project whose committed bytes repeat an earlier one (none occurred
   here).

## What the model supports

- The records contain first-order values, the material and aperture assumptions, and the sampled
  chief-ray distortion results. MTF, relative illumination, colour reproduction and CRA remain
  unconfirmed.
- The aperture is stated twice: the ratio the product name states, and the ratio the committed
  Project admits. Where they differ, the second is what the Project is.
- The stored image-circle estimate is twice the traced image height at the outer modelled angle. It
  is marked `DISCOVERY_ONLY`, excluded from the search index, and is not a coverage claim.
- `design.product_identification` records the source association. Independent product
  identification remains unconfirmed.

## Known limits

- **The corpus is a third party's reading.** Most headers state that the data was converted from an
  upstream optical dataset. A file can be mislabelled, which is why a corpus record never claims a
  transcription and a patent header stays a citation.
- **Format screening uses file names.** Sigma's `DG`/`DC` marking is reliable where it appears, but
  a name that states no token carries no evidence either way. Five accepted-or-deferred candidates
  are compact-camera files (`dp0`, `dp1x`, `dp2`, `dp2x`, `dp3`) whose bodies are smaller than full
  frame, and one is an Olympus M.Zuiko 25 mm f/1.8, a Four Thirds design. None of them became a
  record — all six were deferred by the field gates — but a later batch that admits them must not
  reuse this series' field.
- **`FIELD_NOT_TRACED` is a statement about the traced model.** The gate requires the field's chief
  ray to clear every surface at the derived apertures. In many of these files a deep concave
  surface sags more than the printed vertex spacing at the ray height the full-frame field needs, so
  the ray no longer meets the prescription; the file is deferred rather than given a smaller field.
  It is not proof that the product cannot cover full frame.
- **Derived apertures.** The `APERTURES_DERIVED` approximation describes the stop and clear-aperture
  assumptions; the corpus states one outline per element, not a clear aperture. Where the fastest
  cone's marginal ray does not clear the derived apertures, the Project is a slower lens than its
  name suggests: 19 of the 22 records admit less than the stated ratio, by up to 1.78×. The record
  reports both ratios, and no optical consequence beyond the aperture follows — the field, the image
  plane and the distortion samples come from the chief ray and do not depend on it.
- **Sampled distortion.** `performance[].value_percent` describes the modelled chief-ray distortion
  at its stated sample. Product distortion and full-field behaviour remain unconfirmed. The nine
  `FIELD_BEYOND_DESIGN` deferrals exceed 12 per cent at the modelled field, mostly wide angles and
  the two fisheye designs, whose equidistant projection the rectilinear reference cannot describe.
- **Single-position zoom models.** Each zoom Project holds the one position its source file
  represents, with `configuration_count` set to 1. A zoom range in the title identifies the family.

## Wavelength convention

`os-optics` reads `source_model.wavelength_nm` as a vacuum wavelength. Revision 1 of the 22 records
configured the air F, d and C values 486.1327, 587.5618 and 656.2725 nm there. Each fitted glass
states its law on air wavelengths with the air band 486.133–656.273 nm, which the engine lowers to
the vacuum band 486.267–656.451 nm. The 486.1327 nm source, 485.999 nm in air, was therefore stopped
at the first glass (`MATERIAL_DATA_OUTSIDE_RANGE`): imaging had no F result and the F paraxial
analysis was refused ([#154](https://github.com/JunLin615/os-optics-lens/issues/154)).

Record revision 2 changes the wavelength data and leaves the geometry as it was:

- **Sources.** The air lines are converted once to vacuum with the engine's air model
  (`air_to_vacuum_nm`, Edlén 1953 at the Project's 20 °C and 101325 Pa) and rounded to 1e-6 nm:
  486.266176, 587.721865 and 656.450687 nm. `spectrum.sampling_wavelengths_air_nm` keeps the air
  values for review.
- **Glass bands.** Each glass is fitted to its `nd` and `vd`, which are defined at the air F, d and
  C lines, so its air band is the air F and C lines rounded outward to the engine's 0.001 nm band
  quantum: 486.132–656.273 nm. Revision 1 rounded 486.1327 up to 486.133, which left the F line
  itself outside. The 0.0007 nm extension below F changes no fitted index by more than 4e-7. The
  engine lowers the band to 486.266–656.451 nm (vacuum), which is also the band of every
  surface-sequence model. The record's `materials.model_glasses[].valid_band_nm` states that vacuum
  band.
- **Facts.** EFL, BFL, `aperture.entrance_pupil_f_number` and the spectrum facts are recomputed at
  the vacuum wavelengths with the intake checker's own functions. So are the evidence notes that
  quote the engine focal length or a paraxial image-circle estimate. Across the 208 FlareSim
  records, EFL changes by at most 1.9e-5 relative, BFL by at most 2.3e-3 mm and the entrance-pupil
  f-number by at most 2.5e-5 relative. The paraxial image-circle estimate, `2·EFL·tan(half field)`,
  follows the new EFL. The notes that quote a traced estimate keep their revision 1 values (see
  Field evidence).
- **Field evidence.** The field check, the distortion samples and the traced image-circle estimates
  come from the intake tool's own chief-ray trace, which aims each field's chief ray at the stop
  centre. The tool is not in this repository. That trace was made on the revision 1 Project at the
  air F, d and C lines, and this revision does not repeat it. `os-optics` 0.14.0 has no stop-aimed
  chief-ray trace, and the chief ray of an `os-optics` run follows each field source's beam axis,
  which is a different ray. Its image height differs from the stored samples by more than 1
  percentage point of distortion in some records. The records therefore label each value by where
  it comes from:
  - **Field check.** `field.verification.state` is `NOT_CHECKED` at the vacuum wavelengths this
    revision configures. The revision 1 result (`MATCHED`, at the air lines) is kept under
    `field.verification.historical` with its wavelengths, Project revision and Project hash.
  - **Traced values.** Every distortion sample and every traced image-circle estimate keeps its
    revision 1 value and carries `trace_conditions`: `provenance: HISTORICAL`, the air d line
    587.5618 nm, the revision 1 Project hash and the revision 1 EFL used as the paraxial reference.
    The evidence note that quotes the traced estimate states the same conditions. Where that note
    had called the traced estimate paraxial, it now says traced.
  - **Paraxial values.** The paraxial image-circle estimate, `2·EFL·tan(half field)`, is
    recomputed from this revision's EFL at the vacuum d line and carries `calculation_conditions`
    (`provenance: PARAXIAL`). It is not a ray trace.

  The wavelength change itself is small. Where an `os-optics` run reproduces a stored distortion
  sample within 0.1 percentage points, moving to the vacuum d line changes the run's value by at most about
  0.0023 percentage points. This is an estimate of the effect, not a re-trace, and no stored
  value uses it.
- **Image plane.** The plane stays where revision 1 placed it, at the paraxial focus of the
  wavelength it then configured. It now lies at most 2.3e-3 mm from the paraxial focus at the vacuum
  d line, well inside the depth of focus. Total track is unchanged.

After the conversion, `project check` accepts all 208 Projects. None of their runs reports
`MATERIAL_DATA_OUTSIDE_RANGE`, and `results imaging` on sampled records gives `KNOWN` quantities at
F, d and C. F light now reaches the image plane, so the beam checks that already applied to d and C
also apply to F. In two records, an outer-field beam now meets an element edge
(`BEAM_PARTIALLY_INTERCEPTED`, `RAY_LEFT_ELEMENT_THROUGH_EDGE`). These are the vacuum C beam at the
full field of `flaresim-canon-canon-fd50mm-f1-8-sc` and the F beam at the 0.7 field of
`flaresim-sony-sony-fe-90mm-f2-8-macro-g-oss`. In revision 1, 55 other FlareSim records already
reported these findings for d or C light.

## Reproducing a record

```
os-optics project check   records/flaresim-sigma/flaresim-sigma-sigma-85mm-f1-4-dg-hsm-a/project.json
os-optics project solids  records/flaresim-sigma/flaresim-sigma-sigma-85mm-f1-4-dg-hsm-a/project.json
os-optics project paraxial records/flaresim-sigma/flaresim-sigma-sigma-85mm-f1-4-dg-hsm-a/project.json \
    --components LENS --wavelength-nm 587.721865
```

The record's `first_order.engine_check` states the values this run returns, and
`validation.evidence_notes` states the comparison in prose. `record_hash` recomputes from the
record's own JSON with `record_hash` and `record_hash_method` removed; `tests/test_flaresim_sigma_batch.py`
checks that, the Project hash, the four validation states, the modelled field against the series
diagonal, and the image-circle estimate for every committed record.

## Deferral reason codes

| Code | Meaning |
|---|---|
| `FORMAT_OUTSIDE_SERIES` | The product name states a format the series does not model (`DC`, APS-C). |
| `FIELD_NOT_TRACED` | The chief ray of a declared field no longer meets the prescription at any starting height, so no image height exists to compare. |
| `FIELD_BEYOND_DESIGN` | The traced distortion at the modelled field exceeds the 12 per cent acceptance limit. |
| `NO_SINGLE_STOP` | The file states no stop plane, or more than one; the sequential import needs exactly one. |
| `NO_STATED_APERTURE` | Neither the product name nor the file name states an f-number. |
| `PARAXIAL_DIFFERS` | The engine's focal length is outside the tolerance the file's digits support. |
| `OPTICAL_SOLIDS_INVALID` | The element bodies do not close as solids at the derived apertures. |
| `PROJECT_REFUSED`, `PARAXIAL_REFUSED`, `UNREADABLE_SOURCE`, `VALUE_INVALID` | The Engine refused the Project or its analysis, or the file did not parse; the row states which. |
| `DUPLICATE_PROJECT` | A Project with identical committed bytes is retained under `duplicate_of_record_id`. |
