# The FlareSim Micro Four Thirds series

This note records how the Micro Four Thirds records were prepared, so a reviewer can repeat the work
and check every claim. It covers the scope the series took from
[issue #21](https://github.com/JunLin615/os-optics-lens/issues/21), the corpus it reads, the
conversion method, the acceptance rule actually applied, and the limits a consumer should read
before using a record.

- **Engine:** public `os-optics` **0.14.0**, catalog release **2026-11-25.1**
- **Format:** `csv-surface-table/1`
- **Batch:** `records/flaresim-mft/batch-flaresim-mft-1.json`

## Scope

The series targets **Olympus** and **Panasonic** photography lenses for the Four Thirds image
circle, whose diagonal is **21.64 mm**. Each native Project represents one optical position. The
source states no mount, no field and no format: the name is the only format statement the corpus
makes, and the diagonal is the series decision this note documents.

The series models the **format**, not the mount. An Olympus **Zuiko Digital** (Four Thirds SLR) file
and a **M.Zuiko** (Micro Four Thirds) file share the same 21.64 mm image circle, so both are in the
batch; the record claims no mount, and no mount facet is written.

## Source

`LocalStarlight/flaresim_nuke` at revision `0e28ead9a3ec4898c7568f27b1ce8c0de6df7a08`, MIT.
Every record pins that revision and the SHA-256 of the corpus file it was read from. The corpus
prints, per surface, the radius, the axial thickness, the refractive index, the Abbe number, the
element outline and a coating flag, plus one stop plane, and states the design's focal length. It
states no field, no format and no wavelength.

The corpus notice is committed at [licenses/FlareSim-MIT.txt](../licenses/FlareSim-MIT.txt).

## Inventory and the format decision

The pinned revision holds 88 `Olympus*.lens` and 30 `Panasonic*.lens` files, 118 in all.

| The name states | Files | Treatment |
|---|---|---|
| an M.Zuiko (Micro Four Thirds) or Zuiko Digital (Four Thirds) lens | 38 | this batch |
| a Lumix G or Leica DG lens (Four Thirds) | 19 | this batch |
| no product (a patent example or a bare focal length) | 9 | this batch |
| an OM Zuiko lens for 35 mm film | 41 | `FORMAT_OUTSIDE_SERIES` |
| the Olympus E-10 fixed lens (2/3 inch) | 1 | `FORMAT_OUTSIDE_SERIES` |
| a Lumix S lens for the full-frame L mount | 10 | `FORMAT_OUTSIDE_SERIES` |

The Olympus corpus is a brand archive, not a Micro Four Thirds catalogue: most of its files are
OM-system lenses from the 35 mm film era, and nine Panasonic files are Lumix S full-frame lenses.
Modelling them at 21.64 mm would understate their field by half or more, so each is deferred with
the format its name states.

Nine files state no product in the `name:` line — a patent example title or a bare focal length:

| Source file | Name line |
|---|---|
| `Olympus_100mm_F2.lens`, `Olympus_14-42mm_F3.7-5.8.lens`, `Olympus_16mm_F2.87.lens` | `US 3,997,248`, `US 2014/0354858`, `US 5,808,808` examples |
| `Olympus_24mm_F1.41_IF.lens`, `Olympus_49mm_F1.41_IF.lens`, `Olympus_51mm_F2.85_macro.lens`, `Olympus_52mm_F2.8_macro.lens`, `Olympus_295mm_F2.91_IF.lens` | JP 2016-038418 and US 5,623,371, US 4,786,153, US 5,627,685 examples |
| `Panasonic_26mm_IF.lens` | `US 8,503,096 Example 1` |

Nothing in these names contradicts the format, so they stay in the batch. Where the file name states
an f-number (`Olympus_100mm_F2`), the aperture ratio is read from it; `Panasonic_26mm_IF` states
none, and is deferred as `NO_STATED_APERTURE`.

## Conversion method

The conversion is source-specific preparation and lives outside this checkout: a `.lens` reader, a
glass modeller, a stop and aperture synthesiser and a Project builder. Only the native Projects and
their metadata are committed.

Per file:

1. **Read the file.** A row with no index is air. A zero-radius row is a plane. The `stop` token
   marks the single stop plane.
2. **Model the glass from the source's own numbers.** Each glass becomes a three-term Sellmeier
   fitted to a two-term Cauchy curve through the printed `nd` and `vd`, written into the Project's
   inline `[materials]` table with `index_reference = AIR`. The nearest published catalog glass is
   recorded in `materials.catalog_comparisons` as a comparison only. The contract forbids
   substituting a catalog glass, so none is substituted.
3. **Size the stop from the stated f-number.** The stop semi-diameter is solved so that the
   entrance pupil gives the f-number the product name states.
4. **Derive the clear apertures.** The corpus states one outline per element and no clear aperture.
   Each surface's clear semi-diameter is the unvignetted envelope of the axial marginal ray and the
   chief ray of the modelled field, with a 7 per cent margin, capped where the surface profile stops
   being defined. The stop's own opening is the solved radius.
5. **Place the image plane at the paraxial focus.** The plane is the exit vertex plus the paraxial
   back focal distance at the d line, not the sum of the printed thicknesses.
6. **Model the field from the series format.** The half field is `atan(10.82 / f)` for the 21.64 mm
   diagonal at the file's own focal length. Fields are sampled at 0, 0.7 and 1.0 of that angle, and
   each field's chief ray is aimed to cross the stop centre.
7. **Sample C, d and F.** The corpus states no wavelength, so the set is derived from the glasses'
   own `nd`/`vd` definition: the air lines 486.1327, 587.5618 and 656.2725 nm, configured as their
   vacuum wavelengths 486.266176, 587.721865 and 656.450687 nm; d is primary
   ([Wavelength convention](#wavelength-convention)).
8. **Import and check.** The surface table is imported as `csv-surface-table/1`, the Project is
   checked, the optical solids are inspected, and the paraxial focal length is computed from the
   committed Project.

## What differs from the Nikon FX batch

| | `nikon-fx` | this batch |
|---|---|---|
| Glass | nearest catalog glass **substituted**, differences recorded | glass **modelled** from the printed `nd`/`vd`; the nearest catalog glass is a comparison only |
| Field | nominal FX diagonal, with an aim correction probed per field | the series format's own diagonal (21.64 mm), the same correction |
| Paraxial tolerance | widened to cover the substitution | half a unit in the last printed digit or 0.5 per cent, whichever is larger |
| Format screen | by exclusion list in the note | by the name's stated series, with `FORMAT_OUTSIDE_SERIES` for a name that states another format |
| Brands | one brand, one mount family | two brands and two mounts that share one image circle |

The four acceptance gates are unchanged: paraxial agreement, Project acceptance, solid validity and
chief-ray arrival at every declared field, plus the same 12 per cent absolute-distortion screen at
the modelled fields.

## Outcomes

| Outcome | Count |
|---|---|
| Accepted records | 36 |
| Deferred, with a reason code | 82 |
| Conversion failed (the Engine refused the table) | 0 |

| Deferral reason | Count |
|---|---|
| `FORMAT_OUTSIDE_SERIES` | 52 |
| `FIELD_BEYOND_DESIGN` | 22 |
| `PARAXIAL_DIFFERS` | 3 |
| `NO_SINGLE_STOP` | 2 |
| `FIELD_NOT_TRACED` | 2 |
| `NO_STATED_APERTURE` | 1 |

- **`FORMAT_OUTSIDE_SERIES`** is 41 OM-era Zuiko files (35 mm film), 10 Panasonic Lumix S files
  (full-frame L mount) and one Olympus E-10 file (2/3 inch).
- **`FIELD_BEYOND_DESIGN`** is the wide and fast half of the catalogue: 12.5 to 37.7 per cent of
  traced distortion at the outer modelled field. The screen is the batch's acceptance rule, not a
  claim that the product is that bad.
- **`PARAXIAL_DIFFERS`** is three files whose stated focal length the prescription does not
  reproduce within 0.5 per cent: the 100 mm f/2 patent example (101.03 against 100.00), the Zuiko
  Digital ED 14-42 mm (13.99 against 14.30) and a 51.5 mm example (52.66).
- **`NO_SINGLE_STOP`** is the MC-14 and MC-20 teleconverters: an attachment has no stop plane.
- **`FIELD_NOT_TRACED`** is the two widest lenses, the Zuiko Digital ED 7-14 mm f/4 and the M.Zuiko
  ED 8-25 mm f/4 Pro: at 39.7 and 37.1 degrees no start height carries the chief ray through the
  prescription on spherical surfaces.
- **`NO_STATED_APERTURE`** is `Panasonic_26mm_IF.lens`, whose name line and file name both omit an
  f-number.

The accepted designs span 12.5 mm to 300 mm of focal length and 4.1 to 81.9 degrees of modelled full
field, 21 of them Olympus-named, 10 Panasonic-named and 5 under a patent title. Their modelled
image-circle estimate (twice the traced height at the outer field) falls between 19.2 mm and
22.2 mm, against the format's 21.64 mm diagonal.

## What the model supports

- The records contain first-order values (effective focal length, back focal distance, total track),
  the element count, the f-number the name states, the modelled field, the modelled distortion at
  the sampled fields and the image-circle estimate derived from the modelled field.
- The image-circle estimate is `DISCOVERY_ONLY` and `DERIVED`. No format facet is claimed:
  `image_format.format_basis` says the source states no format.
- Each record's `materials.model_glasses` states the printed `nd`/`vd` and the fitted Sellmeier
  terms, so a reviewer can rebuild the glass.

## Known limits

- **The field is the series format, not the design's coverage.** A Four Thirds or Micro Four Thirds
  design whose real coverage differs is modelled at 21.64 mm anyway, and the record says so.
  Coverage remains unconfirmed.
- **The mount is not a claim.** Zuiko Digital (Four Thirds SLR) and M.Zuiko (Micro Four Thirds)
  files share the image circle and the batch, so a record identifies the design, not the fitting.
- **Distortion is a modelled sample.** `performance[].value_percent` is the traced chief-ray
  distortion at the stated field, on spherical surfaces. The corpus states no asphere, so an
  aspheric production design will differ.
- **Derived apertures.** The stop is sized for the stated f-number and the other clear apertures are
  derived from the traced beam. The stop opening is not claimed to be the smallest aperture in the
  system, and no vignetting or relative-illumination claim is made.
- **No colour, MTF, CRA or illumination claim.** The glasses are modelled from two printed numbers
  over a narrow band.
- **Single-position zoom models.** A zoom file holds the one position its source represents, with
  `configuration_count` 1.
- **The corpus is a third party's reading.** Most files say they were converted from an upstream
  optical dataset, so a file can be mislabelled. A corpus record never claims a transcription.
- **Nine files are titled by a patent example.** Their records keep the corpus title and name the
  corpus file beside it.
- **The retrieval projection does not admit `DERIVED` analysis.** The distortion samples and the
  field section carry basis `DERIVED` because this preparation computed them, so they stay in
  `record.json` but out of the indexed facts. The Nikon batch's field section behaves the same way.

## Wavelength convention

`os-optics` reads `source_model.wavelength_nm` as a vacuum wavelength. Revision 1 of the 36 records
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
os-optics project check    records/flaresim-mft/flaresim-mft-olympus-m-zuiko-ed-17mm-f1-2-pro/project.json
os-optics project solids   records/flaresim-mft/flaresim-mft-olympus-m-zuiko-ed-17mm-f1-2-pro/project.json
os-optics project paraxial records/flaresim-mft/flaresim-mft-olympus-m-zuiko-ed-17mm-f1-2-pro/project.json \
    --components LENS --wavelength-nm 587.721865
```

`tests/test_flaresim_mft_batch.py` checks the manifest/record reconciliation, the record hash, the
Project hash, duplicate Projects and the four validation states for every committed record, and
needs no Engine.

## Changes to the preparation tool

Defects in the scratch tool were fixed before this batch, and the batch was re-run from the
corpus afterwards:

- **Ray and surface intersection.** The fallback scan searched only 1 mm in front of the vertex
  plane, but a concave surface meets a steep ray up to `|R|` further forward. Legitimate
   intersections were reported as `FIELD_NOT_TRACED`.
- **Clear-aperture ceiling.** The profile-sanity bound capped every clear semi-diameter at 7.76 mm,
  which clipped the axial beam of any lens faster than about f/4 and made the Project a slower lens
  than the record's f-number. The bound now follows the surface profile.
- **Aperture ratio of a patent-example name.** A name line that is a patent example states no
  f-number, so the batch reads the corpus file name instead. Eight Olympus files gain an f-number
  this way; `Panasonic_26mm_IF` gains none and is deferred.
- **Record text.** The basis sentences now state what the tool does: the field is the series
  format's diagonal, the image circle is the traced height at the outer field, and the stop is an
  annulus that blocks light outside its opening — not the smallest aperture in the system.
- **Primary wavelength.** The tool computed first order at 587.7200644 nm (the vacuum equivalent of
  the d line) while the record stated 587.5618 nm (the air value), so the two disagreed in the last
  digits. The tool now asks the Engine for the wavelength the record states. Revision 2 states the
  vacuum d line, 587.721865 nm, converted with the engine's own air model
  ([Wavelength convention](#wavelength-convention)).
- **Entrance-pupil f-number.** The record now carries `aperture.entrance_pupil_f_number`, computed
  from the committed Project with the repository's own `paraxial_aperture.calculate`, so
  `scripts/check_intake.py` can verify it against the admitted axial cone. For the lenses in this
  batch it reproduces the stated f-number to about 1 part in 1000.

## Deferral reason codes used here

| Code | Meaning |
|---|---|
| `FORMAT_OUTSIDE_SERIES` | the name states a format other than the series' |
| `FIELD_BEYOND_DESIGN` | the traced absolute distortion at a modelled field exceeds 12 per cent |
| `PARAXIAL_DIFFERS` | the Engine's focal length is outside the tolerance the stated digits support |
| `NO_SINGLE_STOP` | the source states no stop plane, so no entrance pupil can be sized |
| `FIELD_NOT_TRACED` | no chief-ray start height carries the modelled field through the prescription |
| `NO_STATED_APERTURE` | neither the product name nor the file name states an f-number |
