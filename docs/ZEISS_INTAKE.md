# The ZEISS photography-lens series

This note records how the ZEISS records are prepared, so a reviewer can repeat the work and
check every claim. It covers the scope the series takes from
[issue #20](https://github.com/JunLin615/os-optics-lens/issues/20), the source this batch uses,
the conversion method, the acceptance rule actually applied, and the limits a consumer should
read before using a record.

- **Engine:** public `os-optics` **0.14.0**, catalog release **2026-11-25.1**
- **Format:** `csv-surface-table/1`, the only prescription format `0.14.0` reads
- **Batch:** `records/zeiss/batch-zeiss-1.json`, the FlareSim corpus prescriptions

## Scope

The series targets photography lenses marketed as ZEISS products, across eligible formats and
mounts. This first batch covers the ZEISS-branded prescriptions of the FlareSim corpus: classic
Contax and Praktica-era designs (Tessar, Sonnar, Planar, Biotar, Biogon, Distagon, Hologon,
Flektogon, Pancolar, Flexon, Biometar, Tele-Tessar, Olympia-Sonnar, Pro-Tessar), the modern
ZEISS-branded lines the corpus carries (Otus-era Planar, Touit, Batis), the ARRI/ZEISS cinema
primes and several Vario-Sonnar zooms, each represented at the single position its file states.

## The source

The batch takes its surface tables from the [FlareSim lens corpus](https://github.com/LocalStarlight/flaresim_nuke)
at revision [`0e28ead9`](https://github.com/LocalStarlight/flaresim_nuke/tree/0e28ead9a3ec4898c7568f27b1ce8c0de6df7a08),
which the Nikon FX series already uses for its second batch. The corpus is MIT licensed; its
notice is committed at [`licenses/FlareSim-MIT.txt`](../licenses/FlareSim-MIT.txt). Each corpus
file states a patent number in its header, kept in `collection.original_publication` as the
corpus' own citation, not as a transcription source.

A `.lens` file carries a name, a design focal length, a free-text f-number and one row per
surface: radius, thickness, the medium index after the surface, its Abbe number, one diameter
and a coating flag. It states no field, no format, no wavelength set, no vignetting function and
no glass name.

## Inventory

The pinned corpus revision holds **1373 `.lens` files**. **52** name ZEISS: 50 carry the `Zeiss_`
prefix and two are the Tamron-built ZEISS Batis files, which the series counts because the
product line is ZEISS'. The batch manifest accounts for all 52.

| Outcome | Inputs |
|---|---|
| Accepted | 43 |
| Deferred, with a reason | 7 |
| Conversion failed | 2 |

| Deferred or failed | Reason |
|---|---|
| 4 | `APERTURE_NOT_REPRODUCED`: the stated aperture needs a wider cone than the diameters the corpus states admit, so the Project would carry a label its own optics do not meet |
| 2 | `ENGINE_REFUSED`: two zoom files whose element outlines cannot be separated without changing the stated surfaces |
| 1 | `REFLECTING_SYSTEM`: the Mirotar is a mirror system, outside the sequential format |
| 1 | `STOP_DIAMETER_UNSTATED`: the Hologon states an unusable stop diameter |
| 1 | `NO_APERTURE_STOP`: the Rollei-Mutar is an afocal attachment with no stop of its own |

## Conversion

The conversion is source-specific preparation and lives in a scratch workspace outside this
checkout: a `.lens` reader that emits a `csv-surface-table/1` file, and the engine's own
`import_prescription` to lower it. Only the native Projects and their metadata are committed.

1. **Read the file.** The `surfaces:` block gives one row per surface in the order light meets
   them. The `ior` column is the medium *after* that surface, so a run of glass ends where the
   column returns to 1.0; a `stop` in the radius column is the aperture stop.
2. **Translate geometry.** Radius → `radius` (a `0` radius is a plane and is written blank),
   thickness → `thickness`, the diameter column → the element outline. A zero air gap becomes
   1e-4 mm, the smallest positive thickness the engine accepts.
3. **Name the glass.** The corpus states `nd` and `Vd` and no glass name, so each pair is
   resolved against the catalog release:
   - a published glass within 0.0015 in `nd` and 1.0 in `Vd` is used, with its own dispersion
     curve (241 of 290 glass placements in this batch);
   - otherwise the file defines a three-term Sellmeier that passes exactly through the stated
     F, d and C indices, valid over 480–660 nm (44 placements);
   - a surface whose Abbe number is 0 states an index and no dispersion, and is modelled as a
     constant index (5 placements).
4. **Derive the apertures.** The corpus states one diameter per surface: the element outline,
   not a clear aperture and not a vignetting function. The clear semi-diameter of each surface
   is 1.03 × the height of the axial marginal ray that fills the stated stop, capped by the
   element edge (0.30 mm minimum) and by the air gap to the next element (0.05 mm). The outline
   is the corpus diameter, reduced only where two bodies would otherwise share volume.
5. **Place the sources and the image plane.** Three on-axis sources at the C, d and F lines,
   100 mm before the first surface, and one observation plane where the last thickness puts the
   image. The file's air wavelengths are converted once to vacuum by the engine's air model, so
   the Project carries 486.266178, 587.721866 and 656.450688 nm. Each surface-sequence model
   declares the band 486.266–656.451 nm: the outermost source wavelengths rounded outward to
   0.001 nm, so the Project's own F and C sources lie inside it. Revision 1 rounded the converted
   limits inward (486.267–656.45 nm), and `os-optics` reported the F and C results
   `OUT_OF_MODEL_SCOPE`; revision 2 widens only the declared band (#144).

## Verification

The check applied to every input, and the numbers actually obtained:

| Check | Rule | Result |
|---|---|---|
| Engine opens the Project | `project check` returns `ACCEPTED` | 43 of 43 |
| Optical bodies | the engine's solids check returns `VALID` | 43 of 43 |
| Design focal length | \|engine − stated\| ≤ 0.02 × stated, half the corpus' own two-decimal rounding plus the glass substitution; within 0.005 is recorded as `MATCHED`, a larger difference within the allowance as `DIFFERS` | 43 of 43 within 2 %; median 0.10 %, largest 1.65 %; 35 `MATCHED` |
| Aperture | the engine's admitted axial paraxial f-number within 10 % of the stated one | 43 of 43; median 1.1 %, largest 9.5 % |
| Repository intake | `python scripts/check_intake.py --base origin/main` | 0 errors, 0 findings on `records/zeiss` |

`f_number` is `SOURCE_STATED`: it is the aperture ratio the corpus header carries, which is a
marketed value rounded to one decimal. `entrance_pupil_f_number` is `PROJECT_DERIVED`: the
engine's own value for the committed Project under the recorded conditions. Search uses the
Project's value, so a record whose stated aperture its optics do not quite deliver is found at
the aperture it actually has.

## What a record does not state

- **Field.** The corpus states no field and no format, so no field fact is recorded and no
  field-dependent constraint can match. A record is a specification match on focal length,
  aperture, spectrum and element count, and a starting point for the rest.
- **Image circle and coverage.** Not stated and not estimated here: the record leaves both
  absent rather than deriving a coverage from the product name.
- **Vignetting and transmission.** The corpus states one diameter per surface and no coating
  curve. The coating flag is not modelled; every surface is a bare interface.
- **Aspheres.** The corpus format carries radii and thicknesses only; none of the accepted files
  is aspheric, and no aspheric term is invented.
- **Zoom positions.** A Vario-Sonnar file is one position of a zoom. Each is one record at the
  focal length its file states; the other positions are separate corpus files and separate
  records.
