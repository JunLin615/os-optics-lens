# The FlareSim Sony FE batch

This note records how the `flaresim-sony` records were prepared, so a reviewer can repeat the work and
check every claim. It covers the scope the series took from
[issue #13](https://github.com/JunLin615/os-optics-lens/issues/13), the one source it uses, the
conversion method, the acceptance rule actually applied, and the limits a consumer should read before
using a record.

- **Engine:** public `os-optics` **0.14.0**, catalog release **2026-11-25.1**
- **Format:** `csv-surface-table/1`, the only prescription format `0.14.0` reads
- **Batch:** `records/flaresim-sony/batch-sony-1.json`
- **Inputs:** the 52 `Sony*` files of the FlareSim corpus

## Scope and the format decision

The series targets Sony-branded **full-frame photography lenses** at the 135-format diagonal,
**43.2666 mm**. One format per batch, as the Nikon FX series was scoped to FX. The manifest states the
scope, and the modelled field of every record comes from that diagonal and the file's own focal length.

The corpus file name is the only place the format appears, so the format is read from it and nowhere
else:

| Name states | Files | Decision |
|---|---|---|
| `FE` (Sony's full-frame mount) | 23 | in series |
| `E` without `FE`, or `DT` (APS-C) | 16 | deferred, `FORMAT_OUTSIDE_SERIES` |
| no format at all | 13 | in series; the series diagonal supplies the field |

The 13 files that name no format are the two teleconverters, eight whose `name:` line keeps only a
patent example (seven examples of JP 2020-016755 and one of US 8,964,096 — the product name was lost
upstream and only the file name carries it), and three A-mount designs (Vario-Sonnar 24-70 mm f/2.8 ZA
SSM, Planar 50 mm f/1.4 ZA SSM, 70-400 mm f/4-5.6 G SSM II) that name their mount in no other way. None
of them states a smaller format, so none contradicts the series; the note says so once instead of
labelling every record. `FORMAT_OUTSIDE_SERIES` is not a judgement about the design: it says the file
names a format this batch does not model, and an APS-C prescription traced at the full-frame corner
would produce a field no product has.

## Source and revision

[LocalStarlight/flaresim_nuke](https://github.com/LocalStarlight/flaresim_nuke/tree/0e28ead9a3ec4898c7568f27b1ce8c0de6df7a08)
at revision `0e28ead9a3ec4898c7568f27b1ce8c0de6df7a08`, MIT. The pinned revision holds **1370 `.lens`
files**; 52 are Sony-branded. Each file states `name`, `focal_length` and a surface table (radius,
thickness, ior, Abbe number, element outline, coating flag) with `stop` in place of the stop plane's
radius. A comment header often cites a patent and says the data was converted from
photonstophotos.net Optical Bench data; the records repeat that as attribution.

The corpus states **no field, no format and no wavelength**. This batch therefore claims none of them
as source facts.

[FlareSim MIT notice](../licenses/FlareSim-MIT.txt)

## Conversion method

The conversion is source-specific preparation and lives in a scratch workspace outside this checkout: a
`.lens` reader, a model-glass fitter, an aperture synthesiser and a Project builder. Only the native
Projects and their metadata are committed.

Per file:

1. **Read the file.** A row with no index is air, a zero radius is a plane, and the `stop` token marks
   the single stop plane. The f-number is the one the product name states; when the corpus kept only a
   patent example as the `name:` line, the file name — the corpus's own label for the prescription —
   states it instead.
2. **Model the glass.** Each glass is a two-term Cauchy curve through the file's own `nd` and `vd`,
   refitted as a three-term Sellmeier over 486–656 nm and written into the CSV `[materials]` table with
   `index_reference = AIR`. The nearest published catalog glass is recorded as a comparison only. No
   catalog glass is substituted.
3. **Size the stop.** The stop semi-diameter is solved so the entrance pupil gives the f-number the
   product name states.
4. **Derive the apertures.** The corpus states one outline per element and no clear aperture, so the
   outline is not used as the aperture. Each surface's clear semi-diameter is the unvignetted envelope
   of the axial marginal ray and the chief ray of the modelled field, capped at the radius where that
   surface's own profile turns vertical (past which it is no longer a single-valued surface), and
   trimmed 10 per cent per attempt when the Engine refuses the body geometry.
5. **Place the image plane at the paraxial focus.** The plane is the exit vertex plus the paraxial back
   focal distance, not the sum of the printed thicknesses, so a collimated beam focuses on it.
6. **Model the field.** The field is the angle the **series full-frame diagonal (43.2666 mm)** subtends
   at the file's own focal length, sampled at 0, 0.7 and 1.0 of the half field. Each field's beam is
   aimed so its chief ray crosses the stop centre.
7. **Import and check.** The table is imported as `csv-surface-table/1`, the Project is checked, the
   optical solids are inspected, and the paraxial focal length is computed from the committed Project.
8. **Verify the field.** Every declared field is traced at F, d and C; the difference between the traced
   image height and `EFL · tan θ` is the distortion the record reports.

Wavelengths are the Fraunhofer C, d and F lines in air (486.1327, 587.5618, 656.2725 nm), d primary.
The corpus states no wavelength, so the set is derived from the `nd`/`vd` definition and every
comparison is made in air.

## What differs from the Nikon FX batch

| Decision | Nikon FX batch 2 | This batch |
|---|---|---|
| Glass | nearest catalog glass substituted, dispersion curve taken from the catalog | each glass modelled from the source's own `nd` and `vd`; the catalog glass is compared, never substituted |
| Field | angle the file's own image-side outline subtends | angle the **series format diagonal** subtends at the source's focal length |
| Format claim | `image_format.format_facets = ["full_frame"]` | no format facet; `image_format.format_basis` says the source states no format |
| Stop, apertures, image plane, chief-ray aim, distortion gate | as recorded there | unchanged |

The Nikon batch could substitute a catalog glass because its own note says so; this batch must not, and
the record's `materials.model_glasses` therefore carries the fitted Sellmeier coefficients rather than a
material identifier. The field change follows from the series decision: the corpus's own outline is an
element outline, not an image circle, and the earlier reading made the modelled field depend on how far
back the last element sits.

## Tool fixes made during this batch

Every fix is in the preparation tooling, outside this checkout; no record was hand-edited and no
acceptance gate was relaxed.

- **Sphere intersection.** The real trace missed its surface intersection at large field heights: a
  strong surface displaces the crossing several millimetres from the vertex plane, and the bounded
  Newton step plus a 1 mm backstep never reached it. Such rays were reported as leaving the
  prescription. The tracer now solves the sphere intersection exactly (quadratic) and falls back to a
  scan whose backstep scales with the surface sag for non-spherical profiles. Before the fix 26 of the
  52 inputs read `FIELD_NOT_TRACED`; after it, 12 in-series files trace and either become records or
  defer on the distortion gate, and the other 14 are the APS-C files the format gate excludes. No Sony
  input defers as `FIELD_NOT_TRACED`.
- **Aperture fallback.** For nine files the product name states no f-number: eight keep only a patent
  example (`name: JP 2020-016755 Example 6`), and one (FE C 16-35 mm T3.1) states a cine T-stop, which
  is not an aperture ratio. The corpus file name states the f-number in each case, and the comment
  header restates the same aperture rounded to one decimal (`f/2.9` against `F2.88`), so the two agree
  on the design. The f-number is now read from the product name and, only when that states none, from
  the file name; without the fallback these files were deferred as `NO_STATED_APERTURE`.
- **Citation.** The header regex stopped at the hyphen, so `WO2019-187633` was recorded as `WO2019`.
  Citations are now captured whole, and `collection.original_publication` is written (the generator had
  built the object and dropped it).
- **Aperture domain.** `raytrace.valid_range` carried an 8 mm default limit, so every clear
  semi-diameter was clipped to 7.76 mm and every Project admitted a cone near f/8 whatever aperture its
  name stated. The walk now runs to the surface's own sag limit (and stops where that sag turns
  vertical), which is the cap the method describes. This changed every accepted Project and is why
  `aperture.entrance_pupil_f_number` can be compared with the stated f-number at all.
- **Paraxial wavelength.** First-order values were computed at the vacuum d line (587.7201 nm) while the
  record declared the air d line (587.5618 nm); `scripts/check_intake.py` recomputes at the declared
  wavelength and flagged all 16 records. Both now use 587.5618 nm.
- **Entrance-pupil fact.** The intake check requires a record whose Project supports the calculation to
  store its axial paraxial f-number sample. The pipeline now computes it with the repository's own
  `os_optics_lens.paraxial_aperture.calculate` and the record carries it under
  `aperture.entrance_pupil_f_number`.
- **Retry step.** The body-geometry retry trims 10 per cent per attempt, as the method states, instead
  of 7 per cent.
- **Format gate.** `run_batch.py` gained `--format`, which reads the format marks from the product name
  (`FE`, `E`, `DT`, `Di`, `Di II`, `Di III`, `EF`, `EF-S`, `DX`, `DG`, `DC`) and defers a contradiction
  with `FORMAT_OUTSIDE_SERIES`. `--format` also refuses a diagonal that contradicts the format table, so
  a batch cannot state one format and model another.

## Outcomes

| Outcome | Count |
|---|---|
| Accepted records | 16 |
| Deferred, with a reason code | 34 |
| Conversion failed (the Engine refused the table) | 2 |

Of the 36 inputs the series does not exclude by format, 16 become records (44 per cent).

| Deferral reason | Count | What it means here |
|---|---|---|
| `FORMAT_OUTSIDE_SERIES` | 16 | the file names Sony's APS-C mount (`E`) or an APS-C `DT` design |
| `FIELD_BEYOND_DESIGN` | 16 | traced distortion at the full-frame corner is 14–45 per cent, beyond the 12 per cent limit |
| `NO_SINGLE_STOP` | 2 | the two teleconverters print no stop plane (they are also afocal attachments) |
| **Total deferred** | **34** | |

Two inputs are conversion failures with the Engine's own code `THICKNESS_INVALID`: `Sony_14mm_F1.85`
(FE 14 mm f/1.8 GM) and `Sony_25-68mm_F2.91` (FE 24-70 mm f/2.8 GM II). Both print a surface with zero
axial thickness — the 14 mm file a glass-to-air surface with no air gap, the 24-70 file a zero-radius
plane between two air spaces — and the Engine refuses a table with a zero thickness. The batch reports
the refusal rather than editing the spacing.

Every `FIELD_BEYOND_DESIGN` input has a stated focal length of 28 mm or shorter: the ultra-wide and wide
designs are where the traced corner ray departs most from the paraxial image height. The model derives
clear apertures from the beam and does not vignette, so a corner ray that runs near a surface fold reads
as tens of per cent of distortion. Those designs are deferred rather than published with a corner image
height the model cannot support.

## Accepted records

| Record | EFL (mm) | f-number | Elements | Image circle estimate (mm) | Max distortion (%) | Entrance pupil f-number |
|---|---|---|---|---|---|---|
| `flaresim-sony-jp-2020-016755-example-2` | 27.99 | f/1.85 | 14 | 38.91 | 10.09 | 2.14 |
| `flaresim-sony-sony-fe-28mm-f2` | 28.23 | f/2 | 10 | 38.17 | 11.87 | 2.00 |
| `flaresim-sony-sony-fe-28-70mm-f3-5-5-6-oss` | 28.85 | f/3.5 | 10 | 40.81 | 5.80 | 3.50 |
| `flaresim-sony-jp-2020-016755-example-1` | 33.99 | f/1.85 | 14 | 41.60 | 3.87 | 2.05 |
| `flaresim-sony-sony-sonnar-t-fe-35mm-f2-8-za` | 35.95 | f/2.8 | 7 | 39.65 | 8.07 | 2.80 |
| `flaresim-sony-sony-planar-t-fe-50mm-f1-4-za` | 50.31 | f/1.4 | 12 | 42.73 | 1.29 | 1.82 |
| `flaresim-sony-us-8-964-096-example-2` | 51.50 | f/1.44 | 8 | 41.17 | 4.83 | 1.97 |
| `flaresim-sony-sony-planar-t-50mm-f1-4-za-ssm` | 51.51 | f/1.4 | 8 | 40.83 | 5.64 | 1.83 |
| `flaresim-sony-sony-sonnar-t-fe-55mm-f1-8-za` | 53.61 | f/1.8 | 8 | 45.50 | 5.16 | 1.91 |
| `flaresim-sony-sony-70-400mm-f4-5-6-g-ssm-ii` | 70.72 | f/4 | 18 | 43.50 | 0.54 | 4.10 |
| `flaresim-sony-sony-fe-70-200mm-f2-8-gm-oss-ii` | 72.08 | f/2.8 | 17 | 43.21 | 0.06 | 2.83 |
| `flaresim-sony-sony-fe-70-200-mm-f2-8-gm-oss` | 72.11 | f/2.8 | 23 | 42.21 | 2.45 | 2.82 |
| `flaresim-sony-sony-fe-70-200mm-f4-g-oss` | 72.16 | f/4 | 21 | 42.79 | 1.19 | 4.16 |
| `flaresim-sony-sony-fe-85-mm-f1-4-gm-ii` | 82.45 | f/1.4 | 15 | 42.23 | 2.39 | 1.92 |
| `flaresim-sony-sony-fe-90mm-f2-8-macro-g-oss` | 92.61 | f/2.8 | 16 | 45.18 | 4.46 | 4.09 |
| `flaresim-sony-sony-fe-135mm-f1-8-gm` | 130.96 | f/1.8 | 14 | 45.85 | 5.96 | 2.62 |

Three of the sixteen are titled by patent example because the corpus file's `name:` line carries no
product name (`JP 2020-016755 Example 1`, `Example 2`, `US 8,964,096 Example 2`). Their products are
identified by the file name in the title and in `design.product_identification`; the record id follows
the source's own name and is not rewritten.

The last column is the Engine's own axial paraxial f-number for the committed Project, stored as
`aperture.entrance_pupil_f_number`. Eight of the sixteen match the stated f-number within 10 per cent and
two more within 20. Six admit a cone more than a quarter slower — the 135 mm f/1.8 (f/2.62), the 90 mm
macro (f/4.09), the
FE 85 mm f/1.4 GM II (f/1.92), `US 8,964,096 Example 2` (f/1.97) and the two Planar 50 mm f/1.4 (f/1.82
and f/1.83). In those designs the printed element edges close before the axial cone at the derived clear
apertures, and the Engine refuses the wider geometry, so the retry step trims the apertures until the
bodies clear. The record states both numbers: `aperture.f_number` is what the product name states, and
`aperture.entrance_pupil_f_number` is what the Project admits. A consumer who needs the modelled cone
must read the second.

## What the model supports

- First-order values (EFL, back focal distance, total track), element count, the f-number the product
  name states, the modelled fields, the traced distortion at those fields and the image-circle estimate
  derived from them.
- The glasses and their chromatic behaviour over the sampling band are modelled from the source's own
  `nd` and `vd`; the nearest catalog glass is a comparison, not the material.
- The stop and clear apertures are derived. They describe the modelled beam; no throughput, vignetting
  or relative-illumination measurement is recorded.

## Known limits

- **Format is a series decision.** The source states no format. Each record says so in
  `image_format.format_basis`, and no `format_facets` is written. The full-frame label belongs to the
  batch scope, not to the record.
- **The field is an angle the series chose.** It is `atan(43.2666 / 2 / f)` at the file's own stated
  focal length. Actual geometric coverage remains unconfirmed, and so does the image circle: the stored
  estimate is twice the traced image height, marked `DISCOVERY_ONLY`.
- **Apertures are derived, not measured.** The clear apertures come from the traced beam and the
  surface sag limit, and the stop is sized for the stated f-number. Where the printed element edges
  close before the axial cone the Project admits a narrower cone than the product's f-number states;
  `aperture.entrance_pupil_f_number` is the number to read for that. No vignetting, throughput or
  relative-illumination claim is made.
- **Sampled distortion.** `performance[].value_percent` describes the traced chief ray at its stated
  sample. It is not a product distortion specification.
- **Single-position zooms.** Each zoom file holds one position. Two different files of the same product
  (for example the two 70-200 mm f/2.8 GM marks) are separate records, not one family with two
  configurations.
- **The corpus is a third party's reading.** It says its data was converted from an upstream dataset,
  and a file can be mislabelled. A record never claims to transcribe the patent it cites.
- **No colour, MTF, relative illumination or CRA claim.** The corpus supports none of them.

## Deferral reason codes

| Code | Meaning |
|---|---|
| `FORMAT_OUTSIDE_SERIES` | the product name states a format this batch does not model |
| `FIELD_BEYOND_DESIGN` | the traced distortion at the modelled field exceeds the 12 per cent limit |
| `FIELD_NOT_TRACED` | the chief ray of a declared field leaves the prescription |
| `NO_SINGLE_STOP` | the file prints no stop plane, or more than one |
| `NO_STATED_APERTURE` | neither the product name nor the file name states an f-number |
| `NO_REAL_FOCUS` | the paraxial back focal distance is not positive and finite |
| `PARAXIAL_DIFFERS` | the Engine's focal length is outside the tolerance the file's digits support |
| `OPTICAL_SOLIDS_INVALID` | the element bodies do not close as solids |
| `PROJECT_REFUSED` | the Engine refuses the Project |
| `THICKNESS_INVALID` | the Engine refuses a zero axial thickness in the printed table |

## Reproducing a record

```
os-optics project check    records/flaresim-sony/flaresim-sony-sony-fe-135mm-f1-8-gm/project.json
os-optics project solids   records/flaresim-sony/flaresim-sony-sony-fe-135mm-f1-8-gm/project.json
os-optics project paraxial records/flaresim-sony/flaresim-sony-sony-fe-135mm-f1-8-gm/project.json \
    --components LENS --wavelength-nm 587.5618
```

The record's `first_order.engine_check` states the values this run returns.
`tests/test_flaresim_sony_batch.py` checks the manifest against the records, every record hash, every
Project hash, Project uniqueness and the stored validation states, without the Engine.
