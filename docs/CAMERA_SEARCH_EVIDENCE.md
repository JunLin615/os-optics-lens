# Camera search evidence

Compare camera lens facts under one identified configuration. In the
[18 mm full-frame design](../records/6d/lens-6d2d03b5ab3c/record.json), for example, the fixed image plane, spectral
weights and field mapping determine which performance measurements apply.

| Fact | Comparable conditions |
| --- | --- |
| Geometric back focus | Use `first_order.final_powered_vertex_to_sensor_mm` with `distance_kind: geometric_axial_distance`, `from: last_powered_surface_vertex` and `to: fixed_image_plane`. The `includes_cover_glass` flag and `image_format.cover_glass` identify the plate included in the distance. `first_order.back_focal_length_mm` can also carry endpoints for its paraxial focal distance. |
| MTF over a field interval | In `performance`, `mtf_field_minimum` gives the minimum over the declared frequency, spectral weights, field mapping, samples and orientations at a fixed image plane. For this case, the field coordinate is real image height divided by the diagonal image radius. `sampled_field_fractions` gives the sampled positions, including the center, interior positions and the 0.8 endpoint. `limiting_sample` identifies the lowest point and orientation. |
| Corner relative illumination | In `performance`, use `relative_illumination` with the image-circle diameter, normalized field position and mapping, center normalization, scene radiance, transmission model and spectral sampling. `design_coatings` marks the modeled coated result and `uniform` marks a geometric throughput calculation. |
| CRA and distortion | Record the sampled field bounds and mapping. CRA requires an angle reference and the wavelength aggregation. Distortion requires the reference projection, wavelength and signed minimum and maximum. |
| Sensor, spectral sampling and cost | `pixel_pitch_um` is the horizontal and vertical pitch in micrometers when a sampled receiver establishes it. The 18 mm design uses a continuous receiver, so pixel pitch is unconfirmed for the Project. Keep discrete wavelength and weight arrays together. Compare proportional weight vectors for the same ordered wavelengths. Compare `cost_proxy` for the same element weights and scope. The acceptance case gives spherical and aspheric powered glass elements weights of one and three and prefers lower cost. |

The camera records use the [shared record format](RECORD_FORMAT.md). At the 18 mm
Project's primary vacuum wavelength of 587 nm and infinity focus, the on-axis
paraxial calculation finds that the iris limits the admitted cone. The effective
focal length of 18.7261 mm and admitted
entrance pupil diameter of 10.1215 mm give f/1.85013. The fixture pins these
calculation conditions and requires a blocking stop. Its MTF and relative
illumination constraints also use their own sampled Project evidence.

`field.verification` points to the original fixed-plane chief-ray results and
records the largest difference from the intended field heights. A reported
image-circle diameter carries the meaning of the tested field. The Sonnar's
largest verified image height is 21.63 mm, which gives a tested diameter of
43.26 mm for a nominal 36 × 24 mm frame.

The MTF result is a sampled minimum. The 18 mm record covers 11 field heights
through 0.8 at 40 lp/mm in both orientations. Its value of 0.722847 describes
the tested set. A query for a field interval needs a field sweep with a stated
sampling basis. This fixture pins the 11 ordered field fractions and requires
a resolvable evidence source for the interval MTF and corner illumination.
An isolated point or a sparser sweep leaves the interval unconfirmed.

## Analysis entries and source locators

- `analysis_evidence.tolerance` states the method and simulation or measurement
  status. Gate results include sample and pass counts, conditions and source
  locators. Keep physical lot yield separately.
- `analysis_evidence.ghost` lists sourced methods with their scope, assumptions
  and results. Trace outcome and omitted-power bounds remain separate from
  whether the study exists. The acceptance case requires both studies and sets no
  numerical gate for either. The native ghost trace for the 18 mm design is partial and the
  two complementary screens cover their stated modeled paths.
- `analysis_evidence.material_dispersion` states how far the glass data of a
  record can be recovered and the effect of the remaining material uncertainty
  on image quality, with its material sets, image plane and field conditions.
- These camera records link to compact `evidence.json` extracts.
  A fact's `source` identifies the repository-relative file `path`, its SHA-256
  over committed bytes and the entry under `sections`. For retrieval, use the
  results that apply to the Project. Return only the needed conditions and
  outcomes by default. Use `inspect ID --evidence SECTION` to read the supporting
  Project evidence.
- The [18 mm extract](../records/6d/lens-6d2d03b5ab3c/evidence.json)
  provides the sampled field and radiometry table and the modeled tolerance
  and ghost summaries. The [Sonnar extract](../records/77/lens-771b7ff7eac9/evidence.json)
  provides its field and MTF summaries.

## Acceptance coverage

The fixture defines 16 checks and one ranking preference at the 18 mm Project's infinity-focus
configuration. Its sensor constraint checks geometric coverage. A separate query for the brief's
pixel pitch is `UNCONFIRMED` because the Project uses a continuous receiver. The tests also cover
wrong distance endpoints, sparse field sampling, strict MTF thresholds, mismatched corner
illumination, a nonblocking stop and missing or unresolved evidence. A comparable value outside
the requested limits is `DOES_NOT_MATCH`.
