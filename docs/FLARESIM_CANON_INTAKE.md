# The FlareSim Canon series

This note records how the FlareSim Canon records were prepared, so a reviewer can repeat the work
and check every claim. It covers the scope the series took from
[issue #9](https://github.com/JunLin615/os-optics-lens/issues/9), the single source it uses, the
conversion method, the acceptance rule actually applied, and the limits a consumer should read
before using a record.

- **Engine:** public `os-optics` **0.14.0**, catalog release **2026-11-25.1**
- **Format:** `csv-surface-table/1`, the only prescription format `0.14.0` reads
- **Batch:** `records/flaresim-canon/batch-canon-1.json`
- **Source:** the FlareSim lens corpus, pinned at revision `0e28ead9`

## Scope

The series targets Canon-branded **full-frame photography lenses** across the EF, RF, FD, FL and
TS-E product lines, across product generations, and across primes and single positions of zoom
lenses. Each native Project represents one optical position. Afocal attachments, close-up
accessories and reflecting designs are outside the batch scope.

The corpus revision holds **236 Canon-branded `.lens` files**. Every one is accounted for in the
manifest.

## The format decision

The corpus states no format. The format is therefore a series decision read from the product name,
and only from the name:

| Name states | Format | Diagonal | Inputs | Treatment |
|---|---|---|---|---|
| `EF-S`, `EF-M`, `RF-S` | Canon APS-C (1.6×) | 27.0416 mm | 29 | deferred, awaiting an APS-C batch |
| `PowerShot` | fixed-lens compact, smaller than full frame | — | 5 | deferred |
| `EF`, `RF`, `FD`, `FL`, `TS-E`, or no mount token | full frame | 43.2666 mm | 202 | modelled in this batch |

The 34 APS-C and compact files are recorded in the manifest as `FORMAT_OUTSIDE_SERIES` rather than
dropped, so a later batch can take them without re-reading the corpus. The batch note records the
product line the name states, not a sensor size the file does not.

Fifty of the 202 modelled names state no mount at all (a plain `Canon 50mm f2.8`, or a header that
names a patent example). They are kept because nothing in the name contradicts full frame; their
format remains unconfirmed and is not claimed by a record.

The field is the angle the series diagonal subtends at the source's own focal length,
`atan(43.2666 / 2f)`: 93.1° full field at the 20.49 mm source position, 28.6° at 85 mm. This is a
modelling choice that follows the format decision; actual geometric coverage stays unconfirmed.

## One source, one kind of claim

| Direct source | Model and check |
|---|---|
| The FlareSim lens corpus at revision `0e28ead9` | Each source surface table supplies a prescription for the model. The Engine agrees with the focal length the corpus file states within the recorded tolerance. [Pinned corpus](https://github.com/LocalStarlight/flaresim_nuke/tree/0e28ead9a3ec4898c7568f27b1ce8c0de6df7a08) |

The corpus carries an MIT licence, committed at [licenses/FlareSim-MIT.txt](../licenses/FlareSim-MIT.txt).
A record keeps the source file's patent citation in `collection.original_publication` when the file
header supplies one, and the record's `collection.source_basis` says the citation is the corpus's,
not a transcription this batch performed.

## Inventory

| Outcome | Count |
|---|---|
| Accepted records | 83 |
| Deferred, with a reason code | 142 |
| Conversion failed (the Engine refused the table) | 11 |
| **Inputs** | **236** |

| Deferral reason | Count |
|---|---|
| `FIELD_NOT_TRACED` | 64 |
| `FORMAT_OUTSIDE_SERIES` | 34 |
| `FIELD_BEYOND_DESIGN` | 17 |
| `NO_SINGLE_STOP` | 15 |
| `THICKNESS_INVALID` | 11 |
| `PARAXIAL_DIFFERS` | 7 |
| `VALUE_INVALID` | 4 |
| `NO_REAL_FOCUS` | 1 |
| **Total** | **153** |

The 83 accepted records each have a distinct native Project and a distinct product name; no
`DUPLICATE_PROJECT` row arises in this batch. The batch counts below use the focal length stated
for each accepted source position.

| Source focal length | Accepted |
|---|---|
| Under 24 mm | 2 |
| 24 to under 36 mm | 10 |
| 36 to under 86 mm | 32 |
| 86 to under 201 mm | 19 |
| At least 201 mm | 20 |

The accepted set spans 4 to 32 powered elements. The worst recorded chief-ray distortion is
**11.17 %** at the outer modelled field of `Canon EF28-200mm f3.5-5.6 USM`, inside the 12 % screen.

## Conversion method

The conversion is source-specific preparation and lives in a scratch workspace outside this
checkout: a `.lens` reader, a glass modeller, an aperture synthesiser and a Project builder. Only
the native Projects and their metadata are committed.

Per file:

1. **Read the file.** The corpus prints, per surface, the radius, the axial thickness, the
   refractive index, the Abbe number, the element outline radius and a coating column, plus one
   stop plane. A row with an index of 1 is air. A zero radius is a plane.
2. **Model every glass.** Each glass is a three-term Sellmeier fitted to a two-term Cauchy curve
   through the file's own `nd` and `vd`, written into the CSV `[materials]` table with
   `index_reference = AIR`. The nearest published catalog glass is recorded as a comparison and is
   never substituted. This is the contract rule and differs from the Nikon FX batch.
3. **Size the stop.** The stop is sized so the entrance pupil gives the f-number the product name
   states. A zoom name states a range; the first number is used, and the record's
   `aperture.f_number` says the basis is the file name.
4. **Derive the apertures.** The corpus states one outline per element and no clear aperture. Each
   surface's clear semi-diameter is the unvignetted envelope of the axial marginal ray plus the
   chief ray of the modelled field, capped where the steeper neighbouring surface sags half the
   glass thickness, retried 10 % tighter when the Engine refuses the geometry.
5. **Place the image plane at the paraxial focus.** The corpus prints a finite-conjugate spacing,
   and a collimated beam focuses elsewhere: the plane is the exit vertex plus the paraxial back
   focal distance, not the sum of the printed thicknesses.
6. **Aim each field's chief ray at the stop.** A field angle is defined by the ray that crosses the
   stop centre, so the starting height of each chief ray is solved, not assumed. When the
   prescription cannot carry that ray at the modelled angle, the file is deferred rather than
   re-aimed off centre.
7. **Import and check.** The surface table is imported as `csv-surface-table/1`, the Project is
   checked, the optical solids are inspected, and the paraxial focal length is computed from the
   committed Project.
8. **Verify the field.** Every declared field is traced at F, d and C; each field's image height is
   the chief-ray arrival, and the difference from `EFL · tan θ` is the distortion the record
   reports.

## The acceptance rule

A candidate becomes a record only when all of the following hold:

| Gate | Rule |
|---|---|
| Format | the product name does not state a product-line format other than the series format |
| Paraxial | the engine's focal length is within `atol + rtol · f` of the focal length the file states, with `atol = 1e-5 mm` and `rtol` the larger of half a unit in the last digit the file printed and 0.5 per cent |
| Project | the Engine accepts the surface table |
| Optical solids | every element body closes as a solid at the stated outlines |
| Field | the chief ray of every declared field reaches the image plane at the stop centre |
| Distortion | absolute distortion at the modelled samples stays within 12 per cent |

No gate was relaxed for this batch. The 64 `FIELD_NOT_TRACED` rows are fields the prescription
cannot carry at the format diagonal, mostly wide angles near 100°: the traced chief ray comes no
closer than a few tenths of a millimetre to the stop centre, or leaves the surface domain first.
They are deferred, not re-aimed.

## Repairs made for this batch

The batch tool was fixed where the corpus is the problem, and where the tool itself was wrong.
Every fix is described here:

1. **A header that names a patent example.** 36 Canon files print `name: US 8,427,762 Example 3`
   (or a similar example) instead of the product; the product survives only in the file name. The
   reader now takes the product from the file stem for those files and keeps the printed string as
   `header_name`. Without this, 36 files had no stated f-number and could not be screened at all.
2. **A missing Abbe number.** Four files print a glass `nd` with an Abbe number of `0.00`; the
   Cauchy fit divided by zero. The pipeline now reports `VALUE_INVALID` with the offending surface
   indices instead of crashing. The batch does not invent a dispersion for those glasses, so
   `EF16-35mm f2.8L II USM`, `EF24-70mm f2.8L USM`, `180mm F3.5 IF macro` and `FL200mm F3.5` are
   deferred.
3. **A chief ray within a millimetre of the surface domain.** The stop-aim solver scanned in 2 mm
   steps and could jump over a root that sits at the edge of a steep surface's usable domain. It now
   retries at 0.25 mm and keeps the bracket nearest the axis. This recovered `EF20mm f2.8 USM`,
   which is accepted at −2.3 % distortion; no acceptance gate changed.
4. **Clear apertures pinned at 8 mm.** The surface-domain cap scanned only 8 mm from the axis, so
   every clear semi-diameter outside the stop was pinned at 7.76 mm and the Projects admitted
   f/6.4 on a design the name sells at f/2.9. The cap now scans to 1.3× the traced envelope. The
   intake checker exposed this; the committed Projects carry the corrected apertures, and their
   `aperture.entrance_pupil_f_number` states the admitted value.
5. **An overlap at the derived apertures.** The 10 % aperture retry ran only when the import was
   refused; a Project the import accepted but the project check refused for overlapping element
   bodies was reported as a conversion failure. The retry now also covers
   `OPTICAL_BODIES_OVERLAP`, which recovered `Canon 45mm F2.8` at 0.93 of the traced envelope.
6. **First-order wavelength.** The paraxial analysis is evaluated at the wavelength the record
   declares and the checker recomputes, so the stored EFL and BFL match the checker's values
   exactly. Revision 1 declared the air d value 587.5618 nm, which the engine reads as a vacuum
   wavelength; revision 2 declares the vacuum d line 587.721865 nm
   ([Wavelength convention](#wavelength-convention)).
7. **The checker's aperture fact.** Each record stores the intake report's
   `entrance_pupil_f_number` sample under `aperture.entrance_pupil_f_number`, with its
   `PROJECT_DERIVED` basis and conditions, as the contribution guide requires for a new Project
   with an f-number.
8. **Format screening and duplicate Projects.** The batch tool gained the `FORMAT_OUTSIDE_SERIES`
   outcome the series needs, and a `DUPLICATE_PROJECT` outcome so that two byte-identical Projects
   would be represented once. No duplicate arose here; the second `EF24mm f1.4L II USM` source is a
   different prescription and both files defer on the field gate.
9. **Record text.** The record's field notes and the `FIELD_FROM_SERIES_FORMAT` approximation now
   name the series diagonal, because this batch derives the field from the format rather than from
   the source outline. The image-circle estimate is the paraxial `2·EFL·tan(half field)`.

## What differs from the Nikon FX batch

| | Nikon FX, batch 2 | This batch |
|---|---|---|
| Glass | the nearest catalog glass is substituted, and the substitution is recorded | each glass is modelled from the printed `nd` and `vd`; a catalog glass is only a comparison |
| Field | the nominal FX diagonal at the source focal length | the series full-frame diagonal at the source focal length, the same calculation, now stated as a series decision |
| Source fix-ups | one file with a mis-scaled table left deferred | 36 patent-example headers resolved from the file name; four missing Abbe numbers deferred |

## What the model supports

- The records contain first-order values, the material and aperture assumptions, and the sampled
  chief-ray distortion results. MTF, relative illumination, colour reproduction, CRA and real
  coverage remain unconfirmed.
- The stored image-circle estimate is twice the paraxial image height at the outer modelled angle.
  It is marked `DISCOVERY_ONLY`, is excluded from the search index and is not a coverage claim.
- `design.product_identification` records the source association. Independent product
  identification remains unconfirmed.

## Known limits

- **The format is read from names.** `EF-S`, `EF-M`, `RF-S` and `PowerShot` are the tokens this
  series screens. A crop design whose name states none of them would be modelled as full frame;
  the chief-ray gate would not catch that, because it checks the modelled samples only.
- **Fifty names state no mount.** They stay in the full-frame batch because nothing contradicts it.
  Their format is unconfirmed.
- **The corpus is a third party's reading.** Most file headers say the data was converted from an
  upstream optical dataset. A file can be mislabelled, so a corpus record never claims a
  transcription.
- **Derived apertures.** `APERTURES_DERIVED` describes the stop and clear-aperture assumptions; the
  element outlines are the corpus's, not measured apertures.
- **Sampled distortion.** `performance[].value_percent` describes the modelled chief-ray distortion
  at its stated sample. Product distortion and full-field behaviour remain unconfirmed.
- **Single-position zoom models.** Each zoom Project holds the one position represented by its
  source file, with `configuration_count` set to 1. A zoom range in a title identifies the design
  family.
- **Zero axial thickness.** Eleven files print a zero or negative axial thickness (coincident
  surfaces, or a negative gap). The Engine refuses that geometry, and the batch does not perturb
  the source thickness, so those files are conversion failures.
- **Afocal and reflecting files.** Six extenders, eight close-up lenses (`250D`, `500D`) and the
  `New FD 500mm f8 Mirror` declare no stop plane. The mirror is also a folded design the sequential
  import cannot carry. All fifteen are deferred with `NO_SINGLE_STOP`; adding a stop would be an
  invention.

## Wavelength convention

`os-optics` reads `source_model.wavelength_nm` as a vacuum wavelength. Revision 1 of the 83 records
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
os-optics project check    records/flaresim-canon/flaresim-canon-canon-ef20mm-f2-8-usm/project.json
os-optics project solids   records/flaresim-canon/flaresim-canon-canon-ef20mm-f2-8-usm/project.json
os-optics project paraxial records/flaresim-canon/flaresim-canon-canon-ef20mm-f2-8-usm/project.json \
    --components LENS --wavelength-nm 587.721865
```

The record's `first_order.engine_check` states the values this run returns, and
`validation.evidence_notes` states the comparison in prose. `record_hash` recomputes from the
record's own JSON with `record_hash` and `record_hash_method` removed;
`tests/test_flaresim_canon_batch.py` checks that, the Project hash, the validation states, the
image-circle estimate and the series field for every committed record.

## Deferral reason codes

| Code | Meaning |
|---|---|
| `FORMAT_OUTSIDE_SERIES` | The product name states a product-line format other than the series format. |
| `NO_SINGLE_STOP` | The file declares no stop plane, or more than one. |
| `VALUE_INVALID` | A value the glass model needs is absent; here, an Abbe number of zero. |
| `THICKNESS_INVALID` | The Engine refuses a surface table with a non-positive axial thickness. |
| `PARAXIAL_DIFFERS` | The Engine's focal length is outside the tolerance the file's digits support. |
| `NO_REAL_FOCUS` | The paraxial back focal distance is not a positive finite value. |
| `FIELD_NOT_TRACED` | The chief ray of a declared field cannot cross the stop centre at that angle. |
| `FIELD_BEYOND_DESIGN` | The traced distortion at the modelled field exceeds the acceptance limit. |
| `DUPLICATE_PROJECT` | A Project with identical committed bytes is retained under `duplicate_of_record_id`. |
