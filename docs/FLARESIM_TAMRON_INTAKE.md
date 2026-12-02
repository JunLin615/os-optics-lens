# The FlareSim Tamron Di batch

This note records how the `flaresim-tamron` records were prepared, so a reviewer can repeat the work
and check every claim. It covers the scope the series took from
[issue #19](https://github.com/JunLin615/os-optics-lens/issues/19), the one source it uses, the
conversion method, the acceptance rule actually applied, and the limits a consumer should read before
using a record.

- **Engine:** public `os-optics` **0.14.0**, catalog release **2026-11-25.1**
- **Format:** `csv-surface-table/1`, the only prescription format `0.14.0` reads
- **Batch:** `records/flaresim-tamron/batch-tamron-1.json`
- **Inputs:** the 24 `Tamron*.lens` files of the FlareSim corpus

## Scope and the format decision

The series targets Tamron-branded **full-frame photography lenses** at the 135-format diagonal,
**43.2666 mm**. One format per batch, as the Nikon FX series was scoped to FX. The manifest states the
scope, and the modelled field of every record comes from that diagonal and the file's own focal length.

The corpus file name is the only place the format appears, so the format is read from it and nowhere
else:

| Name states | Files | Decision |
|---|---|---|
| `Di`, `Di III` (Tamron's full-frame marks) | 14 | in series |
| `Di II` (Tamron's APS-C mark) | 3 | deferred, `FORMAT_OUTSIDE_SERIES` |
| no format at all | 7 | in series; the series diagonal supplies the field |

The three APS-C inputs are the SP AF 17-50 mm f/2.8 XR Di II, the 18-200 mm f/3.5-6.3 Di II VC and the
18-400 mm f/3.5-6.3 Di II VC HLD. `FORMAT_OUTSIDE_SERIES` is not a judgement about the design: it says
the file names a format this batch does not model, and an APS-C prescription traced at the full-frame
corner would produce a field no product has.

The seven files that name no format are four whose `name:` line keeps only a patent example (JP
2016-188967 Example 3, JP 2015-096915 Example 8, US 8,699,151 Example 1, US 7,286,303 Example 1), the
two Zeiss Batis designs that the corpus files under Tamron, and the AF 28-200 mm f/3.8-5.6 Aspherical
71D, whose name carries no mount mark. None states a smaller format, so none contradicts the series;
the note says so once instead of labelling every record.

The corpus directory also holds two zero-byte entries whose names end in `Macro_1` and carry no `.lens`
extension. They are not corpus inputs and this batch does not read them; the two macro designs they
name (SP 60 mm f/2 Di II Macro and SP 90 mm f/2.8 Di Macro) are therefore absent from the batch.

## Source and revision

[LocalStarlight/flaresim_nuke](https://github.com/LocalStarlight/flaresim_nuke/tree/0e28ead9a3ec4898c7568f27b1ce8c0de6df7a08)
at revision `0e28ead9a3ec4898c7568f27b1ce8c0de6df7a08`, MIT. The pinned revision holds **1370 `.lens`
files**; 24 are Tamron-branded. Each file states `name`, `focal_length` and a surface table (radius,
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

Wavelengths are the Fraunhofer C, d and F lines, d primary. The corpus states no wavelength, so the
set is derived from the `nd`/`vd` definition, which states the lines in air (486.1327, 587.5618,
656.2725 nm). The Project configures them as the vacuum wavelengths the engine reads, 486.266176,
587.721865 and 656.450687 nm ([Wavelength convention](#wavelength-convention)).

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
  scan whose backstep scales with the surface sag for non-spherical profiles. Before the fix 12 Tamron
  inputs read `FIELD_NOT_TRACED`; after it seven trace — five become records and two defer on the
  distortion or paraxial gate — three are the Di II files the format gate now excludes, and the two
  that remain fail because the corner ray leaves the prescription at 56° and 49° of half field.
- **Aperture fallback.** For six files the product name states no aperture the reader accepted: four
  keep only a patent example, and the two Zeiss Batis names write it as `2.8 / 18` and `1.8 / 85`
  rather than `F2.8`/`F1.8`. The corpus file name states the f-number in each case, and the comment
  header restates the same aperture to one decimal (`f/2.9` against `F2.88`). The f-number is now read
  from the product name and, only when that states none, from the file name; without the fallback these
  files were deferred as `NO_STATED_APERTURE`.
- **Citation.** The header regex stopped at the hyphen, so `JP2015-096915` was recorded as `JP2015`.
  Citations are now captured whole, and `collection.original_publication` is written (the generator had
  built the object and dropped it).
- **Aperture domain.** `raytrace.valid_range` carried an 8 mm default limit, so every clear
  semi-diameter was clipped to 7.76 mm and every Project admitted a cone near f/8 whatever aperture its
  name stated. The walk now runs to the surface's own sag limit (and stops where that sag turns
  vertical), which is the cap the method describes. This changed every accepted Project and is why
  `aperture.entrance_pupil_f_number` can be compared with the stated f-number at all.
- **Paraxial wavelength.** First-order values were computed at the vacuum d line (587.7201 nm) while the
  record declared the air d line (587.5618 nm); `scripts/check_intake.py` recomputes at the declared
  wavelength and flagged all 16 records. Both then used 587.5618 nm; revision 2 uses the vacuum d
  line, 587.721865 nm, for both ([Wavelength convention](#wavelength-convention)).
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
| Accepted records | 13 |
| Deferred, with a reason code | 11 |
| Conversion failed (the Engine refused the table) | 0 |

Of the 21 inputs the series does not exclude by format, 13 become records (62 per cent).

| Deferral reason | Count | What it means here |
|---|---|---|
| `FIELD_BEYOND_DESIGN` | 5 | traced corner distortion between 15 and 30 per cent, beyond the 12 per cent limit |
| `FORMAT_OUTSIDE_SERIES` | 3 | the file names Tamron's APS-C mark `Di II` |
| `FIELD_NOT_TRACED` | 2 | the chief ray leaves the prescription at the full-frame corner (56.3° and 49.5° of half field) |
| `PARAXIAL_DIFFERS` | 1 | the Engine gives 28.5325 mm where the file states 29.07 mm, 1.8 per cent |
| **Total deferred** | **11** | |

The five `FIELD_BEYOND_DESIGN` inputs are the 16 mm f/2.88, the Zeiss Batis 18 mm f/2.8, the SP 24-70 mm
f/2.8 Di VC USD, the 28-300 mm f/3.5-6.3 Di VC and the SP AF 28-75 mm f/2.8 XR Di — every design of
28 mm or shorter that is not a superzoom. The `PARAXIAL_DIFFERS` input is the AF 28-200 mm f/3.8-5.6
Aspherical 71D, where the modelled glasses do not reproduce the stated focal length inside the
tolerance the file's digits support; the batch reports the difference rather than widening the
tolerance.

## Accepted records

| Record | EFL (mm) | f-number | Elements | Image circle estimate (mm) | Max distortion (%) | Entrance pupil f-number |
|---|---|---|---|---|---|---|
| `flaresim-tamron-tamron-af-28-300mm-f3-5-6-3-xr-di-ld-aspherical-if-macro-a061` | 29.00 | f/3.5 | 18 | 38.78 | 10.35 | 3.50 |
| `flaresim-tamron-us-7-286-303-example-1` | 45.30 | f/2.8 | 9 | 42.35 | 2.12 | 2.94 |
| `flaresim-tamron-tamron-50-300mm-f4-5-6-3-di-iii-vc-vxd` | 51.51 | f/4.5 | 20 | 42.99 | 0.65 | 4.50 |
| `flaresim-tamron-tamron-sp-af70-200mm-f2-8-di` | 71.50 | f/2.8 | 18 | 41.64 | 3.76 | 2.99 |
| `flaresim-tamron-tamron-sp-70-200mm-f-2-8-di-vc-usd` | 71.63 | f/2.8 | 23 | 42.99 | 0.41 | 3.13 |
| `flaresim-tamron-tamron-sp-70-300mm-f-4-5-6-di-vc-usd` | 71.75 | f/4 | 17 | 42.56 | 1.64 | 4.46 |
| `flaresim-tamron-tamron-70-180mm-f-2-8-di-iii-vxd` | 72.11 | f/2.8 | 22 | 44.53 | 2.91 | 4.36 |
| `flaresim-tamron-zeiss-batis-1-8-85` | 82.88 | f/1.85 | 12 | 44.35 | 2.48 | 2.37 |
| `flaresim-tamron-tamron-sp-150-600mm-f-5-6-3-di-vc-usd` | 152.17 | f/5 | 28 | 44.12 | 1.96 | 5.00 |
| `flaresim-tamron-jp-2015-096915-example-8` | 175.54 | f/2.87 | 10 | 44.77 | 3.44 | 3.39 |
| `flaresim-tamron-tamron-sp-af-180mm-f3-5-di-ld-if-macro-b01` | 177.05 | f/3.5 | 14 | 43.34 | 0.13 | 4.19 |
| `flaresim-tamron-tamron-sp-af-200-500mm-f5-0-6-3-di-ld-if-a08` | 200.00 | f/5 | 13 | 43.90 | 1.45 | 5.00 |
| `flaresim-tamron-us-8-699-151-example-1` | 294.14 | f/2.88 | 19 | 43.66 | 0.87 | 3.18 |

Three of the thirteen are titled by patent example because the corpus file's `name:` line carries no
product name (`JP 2015-096915 Example 8`, `US 8,699,151 Example 1`, `US 7,286,303 Example 1`, the last
being the 45 mm f/2.8 macro). Their products are identified by the file name in the title and in
`design.product_identification`; the record id follows the source's own name and is not rewritten.

The last column is the Engine's own axial paraxial f-number for the committed Project, stored as
`aperture.entrance_pupil_f_number`. Seven of the thirteen match the stated f-number within 10 per cent
and four more within 20. Two admit a cone more than a quarter slower: the 70-180 mm f/2.8 Di III VXD
(f/4.36) and the Zeiss Batis 85 mm f/1.8 (f/2.37). In those designs the printed element edges close
before the axial cone at the derived clear apertures, and the Engine refuses the wider geometry, so the
retry step trims the apertures until the bodies clear. The record states both numbers:
`aperture.f_number` is what the product name states, and `aperture.entrance_pupil_f_number` is what the
Project admits. A consumer who needs the modelled cone must read the second.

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
- **Single-position zooms.** Each zoom file holds one position, and a zoom range in the title identifies
  the design family. Three 70-200 mm designs (SP AF 70-200 f/2.8 Di, SP 70-200 f/2.8 Di VC USD and the
  SP 70-300 f/4-5.6 Di VC USD at its 71.75 mm position) are separate records.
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

## Wavelength convention

`os-optics` reads `source_model.wavelength_nm` as a vacuum wavelength. Revision 1 of the 13 records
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
os-optics project check    records/flaresim-tamron/flaresim-tamron-sp-70-200mm-f-2-8-di-vc-usd/project.json
os-optics project solids   records/flaresim-tamron/flaresim-tamron-sp-70-200mm-f-2-8-di-vc-usd/project.json
os-optics project paraxial records/flaresim-tamron/flaresim-tamron-sp-70-200mm-f-2-8-di-vc-usd/project.json \
    --components LENS --wavelength-nm 587.721865
```

The record's `first_order.engine_check` states the values this run returns.
`tests/test_flaresim_tamron_batch.py` checks the manifest against the records, every record hash, every
Project hash, Project uniqueness and the stored validation states, without the Engine.
