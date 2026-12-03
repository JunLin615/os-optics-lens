# The FlareSim Fujifilm X series

This note records how the Fujifilm X records were prepared, so a reviewer can repeat the work and
check every claim. It covers the scope the series took from
[issue #15](https://github.com/JunLin615/os-optics-lens/issues/15), the corpus it reads, the
conversion method, the acceptance rule actually applied, and the limits a consumer should read
before using a record.

- **Engine:** public `os-optics` **0.14.0**, catalog release **2026-11-25.1**
- **Format:** `csv-surface-table/1`
- **Batch:** `records/flaresim-fujifilm-x/batch-fujifilm-x-1.json`

## Scope

The series targets Fujifilm **X** photography lenses for the APS-C frame, whose diagonal is
**28.8444 mm** (1.5x). Each native Project represents one optical position. The source states no
mount, no field and no format: the X name is the only format statement the corpus makes, and the
diagonal is the series decision this note documents.

## Source

`LocalStarlight/flaresim_nuke` at revision `0e28ead9a3ec4898c7568f27b1ce8c0de6df7a08`, MIT.
Every record pins that revision and the SHA-256 of the corpus file it was read from. The corpus
prints, per surface, the radius, the axial thickness, the refractive index, the Abbe number, the
element outline and a coating flag, plus one stop plane, and states the design's focal length. It
states no field, no format and no wavelength.

The corpus notice is committed at [licenses/FlareSim-MIT.txt](../licenses/FlareSim-MIT.txt).

## Inventory and the format decision

The pinned revision holds 76 `Fujifilm*.lens` files. This batch takes the 58 that are not GF;
their names split three ways:

| The name states | Files | Treatment |
|---|---|---|
| the X system (`XF`, `XC`, `X100`, `X70`, `CTL-X100`, `XF1.4X TC`, `XF2X TC`) | 49 | this batch |
| the GF series (`GF20-35` ... `GF500`) | 18 | `flaresim-fujifilm-gfx`, 55.00 mm diagonal |
| another format | 9 | deferred here with `FORMAT_OUTSIDE_SERIES` |

The nine deferred names state a format other than APS-C, so placing them in this series would
claim coverage the design does not have:

| Source file name states | Files |
|---|---|
| a GA645 6 x 4.5 medium-format lens | 2 |
| a Fujinon-SW 65 mm or SF 85 mm lens for the 6 x 8 cm GX680 | 2 |
| a Fujinar large-format lens | 1 |
| a Fujinon-W 35 mm and a Fujinon-Z 43-75 mm lens for 35 mm film | 2 |
| an X-Fujinon 24 mm lens for the Fujica X 35 mm mount | 1 |
| the X10 fixed lens for a 2/3 inch sensor | 1 |

One Fujifilm name states no product at all: `Fujifilm_24mm_F0.85.lens` titles the design
`US 5,920,436 Example 1` and states its aperture only in the file name. Nothing in it contradicts
APS-C, so it stays in the batch; the aperture ratio is read from the file name.

A 77th `Fujifilm*` entry, `Fujifilm_31mm_F5.76_TS_(Fujifilm_Fujinon_GF30mm_F5.6_T`, has a truncated
name and no `.lens` extension. It is not a `.lens` file, so it is in neither Fujifilm batch.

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
6. **Model the field from the series format.** The half field is `atan(14.4222 / f)` for the
   28.8444 mm diagonal at the file's own focal length. Fields are sampled at 0, 0.7 and 1.0 of that
   angle, and each field's chief ray is aimed to cross the stop centre.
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
| Field | nominal FX diagonal, with an aim correction probed per field | the series format's own diagonal (28.8444 mm), the same correction |
| Paraxial tolerance | widened to cover the substitution | half a unit in the last printed digit or 0.5 per cent, whichever is larger |
| Format screen | by exclusion list in the note | by the name's stated series, with `FORMAT_OUTSIDE_SERIES` for a name that states another format |

The four acceptance gates are unchanged: paraxial agreement, Project acceptance, solid validity and
chief-ray arrival at every declared field, plus the same 12 per cent absolute-distortion screen at
the modelled fields.

## Outcomes

| Outcome | Count |
|---|---|
| Accepted records | 24 |
| Deferred, with a reason code | 33 |
| Conversion failed (the Engine refused the table) | 1 |

| Deferral reason | Count |
|---|---|
| `FIELD_BEYOND_DESIGN` | 17 |
| `FORMAT_OUTSIDE_SERIES` | 9 |
| `NO_SINGLE_STOP` | 4 |
| `PARAXIAL_DIFFERS` | 2 |
| `FIELD_NOT_TRACED` | 1 |
| `PROJECT_REFUSED` (conversion failed) | 1 |

- **`FIELD_BEYOND_DESIGN`** is the wide half of the catalogue: 12.9 to 44.6 per cent of traced
  distortion at the outer modelled field. The widest are the XF8-16mm F2.8 (44.6), the XF8mm F3.5
  (39.3), the XF10-24mm F4 (36.3) and the XF23mm F1.4 R LM WR (30.1). The screen is the batch's
  acceptance rule, not a claim that the product is that bad.
- **`NO_SINGLE_STOP`** is the three teleconverters and the CTL-X100 front conversion lens: an
  attachment has no stop plane in the corpus.
- **`PARAXIAL_DIFFERS`** is the two X100 23 mm f/2 files (engine 23.7167 mm against the stated
  23.00 mm, 3.1 per cent) — one is the lens and one is the CTL-X100 with it.
- **`FIELD_NOT_TRACED`** is the 24 mm f/0.85 patent example: no start height carries a 31.0 degree
  chief ray through the prescription on spherical surfaces.
- **`PROJECT_REFUSED`** is the XF23mm F1.4 R: with the derived clear apertures the Engine reports
  `OPTICAL_BODIES_OVERLAP`, and ten 7 per cent reductions of the apertures do not clear it.

The accepted designs span 16.5 mm to 194 mm of focal length and 8.5 to 82.4 degrees of modelled
full field. Their modelled image-circle estimate (twice the traced height at the outer field) falls
between 25.6 mm and 30.7 mm, against the format's 28.8444 mm diagonal.

## What the model supports

- The records contain first-order values (effective focal length, back focal distance, total track),
  the element count, the f-number the name states, the modelled field, the modelled distortion at
  the sampled fields and the image-circle estimate derived from the modelled field.
- The image-circle estimate is `DISCOVERY_ONLY` and `DERIVED`. No format facet is claimed:
  `image_format.format_basis` says the source states no format.
- Each record's `materials.model_glasses` states the printed `nd`/`vd` and the fitted Sellmeier
  terms, so a reviewer can rebuild the glass.

## Known limits

- **The field is the series format, not the design's coverage.** An X design whose real coverage
  differs from APS-C is modelled at 28.8444 mm anyway, and the record says so. Coverage remains
  unconfirmed.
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
- **One file is titled by a patent example.** `Fujifilm_24mm_F0.85.lens` names itself
  `US 5,920,436 Example 1`; the record keeps that title and names the corpus file beside it.
- **The retrieval projection does not admit `DERIVED` analysis.** The distortion samples and the
  field section carry basis `DERIVED` because this preparation computed them, so they stay in
  `record.json` but out of the indexed facts. The Nikon batch's field section behaves the same way.

## Wavelength convention

`os-optics` reads `source_model.wavelength_nm` as a vacuum wavelength. Revision 1 of the 24 records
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
os-optics project check    records/flaresim-fujifilm-x/flaresim-fujifilm-x-fujifilm-fujinon-xf23mm-f2-r-wr/project.json
os-optics project solids   records/flaresim-fujifilm-x/flaresim-fujifilm-x-fujifilm-fujinon-xf23mm-f2-r-wr/project.json
os-optics project paraxial records/flaresim-fujifilm-x/flaresim-fujifilm-x-fujifilm-fujinon-xf23mm-f2-r-wr/project.json \
    --components LENS --wavelength-nm 587.721865
```

`tests/test_flaresim_fujifilm_x_batch.py` checks the manifest/record reconciliation, the record
hash, the Project hash, duplicate Projects and the four validation states for every committed
record, and needs no Engine.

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
  f-number, so the batch reads the corpus file name instead. The XF batch has one such file
   (`Fujifilm_24mm_F0.85.lens`).
- **Record text.** The basis sentences now state what the tool does: the field is the series
  format's diagonal, the image circle is the traced height at the outer field, and the stop is an
  annulus that blocks light outside its opening — not the smallest aperture in the system.

The wider apertures cost this batch one record: the XF23mm F1.4 R, whose bodies overlap at the
traced envelope. The alternative, the 7.76 mm ceiling, produced a Project that could not pass the
axial beam at f/1.4.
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
| `FIELD_BEYOND_DESIGN` | the traced absolute distortion at a modelled field exceeds 12 per cent |
| `FORMAT_OUTSIDE_SERIES` | the name states a format other than the series' |
| `NO_SINGLE_STOP` | the source states no stop plane, so no entrance pupil can be sized |
| `PARAXIAL_DIFFERS` | the Engine's focal length is outside the tolerance the stated digits support |
| `FIELD_NOT_TRACED` | no chief-ray start height carries the modelled field through the prescription |
| `PROJECT_REFUSED` | the Engine refuses the geometry, with its own message |
