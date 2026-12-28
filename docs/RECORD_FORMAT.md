# Record layout and field semantics

Start with [Submit a native Project](../CONTRIBUTING.md#submit-a-native-project) for the files and checks
required for a new contribution. This document defines the record contract and layout. [ARCHITECTURE.md](../ARCHITECTURE.md) defines retrieval behavior. Field names, units and
bases are part of the record contract. Use a new `record_schema_version` when changing their meaning.

## What retrieval uses

The index uses facts about the committed `os-optics` Project. These include facts declared in the
Project, quantities derived from it, and results calculated for it under identifiable conditions.
For each numerical search fact, retain the configuration, unit and conditions needed to compare it.
Contributor-supplied facets such as intended application or design family can aid discovery.

Filter, evaluate and rank on the same projected Project facts. Use optical values established under
one configuration, also when returning a complete fact section. A missing value leaves only the
requested constraint unconfirmed.

## One directory per record

Each record lives under `records/<shard>/<record_id>/`. The shard contains the first two hex digits
of the permanent ID. For example:

```text
records/6d/lens-6d2d03b5ab3c/
    project.json       the editable native Project
    record.json        optical facts, design identity and Project reference
    evidence.json      optional supporting calculations for this revision
```

`project.json` is the authoritative prescription. Store the original-source entry separately, as
defined in the [contribution guide](../CONTRIBUTING.md#identify-the-original-source). The
[camera evidence notes](CAMERA_SEARCH_EVIDENCE.md) describe field-interval MTF, radiometry and
the conditions for a comparable camera result.

## Record identity

| Field | Meaning |
|---|---|
| `record_id` | Permanent neutral ID of the form `lens-<12 lowercase hexadecimal digits>`. The record directory has the same name. |
| `record_revision` | Integer, starts at 1. Increase it when the Project or a record fact changes. |
| `record_hash` | SHA-256 over the parsed record with `record_hash` and `record_hash_method` removed. Serialize with `json.dumps(body, sort_keys=True, ensure_ascii=False)` as UTF-8 with no trailing newline. |
| `record_hash_method` | The serialization above in prose. |
| `native_project.sha256` | SHA-256 of the committed native Project bytes. Normalize checkout line endings to the repository's LF form when recomputing from a Windows worktree. |
| `native_project.engine_version` | The `os-optics` version that checked this Project revision. `validation.engine_version`, `first_order.engine_check.engine_version` and `field.verification.engine_version` name the version that produced those results; an inline field check names it in `traced_by`. A revision that recomputes them names the version it used; evidence kept from an earlier revision names its own version in its conditions. Between joint releases the intake check runs on a commit of the `os-optics` `main` branch, and the version string of that build does not identify it: `main` keeps one version string across many commits, and the string can equal that of a release built from other code. The intake report gives both (`engine_version`, `engine_commit`); the pull request that revises a Project names the commit. A version string names a released engine only when the Project was checked with that published release. |

`design.design_family_id` associates variants with one neutral `fam-<12 lowercase hexadecimal digits>` ID.
Family membership follows a documented design relationship. Optical classification is independent of
both the family ID and physical shard.

## Value bases

Record the basis needed to interpret the value. Use the native value and convention for a
Project declaration such as a geometric aperture. The existing record labels identify other
common bases.

| Basis | Meaning |
|---|---|
| `PROJECT_DECLARED` | Declared in the native Project. |
| `PROJECT_DERIVED` | Computed from the committed Project or results for it. |
| `DERIVED` | Legacy label for a derived value. Eligibility depends on its documented Project basis. |
| `ENGINE_COMPUTED` | Produced by `os-optics` for the committed Project. |
| `SOURCE_STATED` | An externally stated nominal value. A searchable fact requires a corresponding value established by the Project. |

An existing fact's label alone may not establish its basis. For example, a legacy `DERIVED` value
can come from the source's printed numbers. Establish the underlying Project basis before mapping
a legacy fact into search. Leave out unavailable facts or use `null` where the layout calls for it.

For a Project analysis, retain the required conditions and any compact supporting result needed to
interpret it. Source targets and side-by-side numerical comparisons belong to contribution review.

## Spectrum

- `sampling_wavelengths_nm` — wavelengths configured or evaluated for the Project, in vacuum
  nanometres.
- `primary_wavelength_nm` — the primary wavelength used by the Project, in vacuum nanometres.
- `wavelength_precision` — states that these are computational values at full precision, so a
  reviewer may pass them to the engine unchanged; rounding in this document or in prose is for
  display only.
- Every source wavelength the Project configures lies inside the `valid_band_nm` of each optical
  model it declares. `os-optics` reports light outside a model's band as `OUT_OF_MODEL_SCOPE`, so
  a band rounded inward past the Project's own sources marks their results out of scope. Round a
  converted model band outward, within the bands of the materials it uses.
- A source wavelength is a vacuum wavelength even when the glasses are defined in air. Convert air
  lines such as F, d and C once with the engine's air model at the Project's environment (the
  engine's default, 20 °C and 101325 Pa, when the Project states none), and keep the air values in
  `sampling_wavelengths_air_nm`. A material whose law takes air wavelengths
  (`index_reference.wavelength: AIR`) states its `source_band_nm` in air, and the engine derives its
  vacuum `valid_band_nm` by rounding inward to 0.001 nm. State that air band so it contains the air
  lines the law was fitted at, rounded outward to 0.001 nm, or the engine stops the Project's own
  sources at that material (`MATERIAL_DATA_OUTSIDE_RANGE`).
- `sampling_span_nm` gives the minimum and maximum of the sampled wavelengths for discovery.
  The bounds coincide for a Project with one sample. Use native sampling wavelengths at their stored precision.
- `continuous_coverage_nm` — **the only interval that can satisfy a hard band constraint.** Its
  `state` is `UNCONFIRMED` with null bounds until there is evidence for the range on the Project.
  A hard coverage constraint remains unconfirmed when the record supplies only discrete samples or
  a sampling span.
- `band_facets` — `visible`, `near_infrared`, `ultraviolet`, `extreme_ultraviolet`,
  `mid_wave_infrared`, `long_wave_infrared`, from the sampling span. In vacuum nanometres the boundaries
  are 0.1–10 (extreme UV), 10–380 (UV), 380–780 (visible), 780–3000 (near IR), 3000–8000
  (mid-wave IR) and 8000–15000 (long-wave IR). A discovery facet alone cannot establish coverage.

## First-order properties

- `effective_focal_length_mm` — signed, computed for the Project at the stated wavelength and
  ambient medium.
- `back_focal_length_mm` — the Project's paraxial distance from the last optical surface vertex to
  the rear focal point, positive downstream. A geometric vertex-to-sensor distance is a separate
  fact with its own endpoints.
- `total_track_mm` — geometric distance from the first surface vertex to the Project's image plane
  along the stated axis or path.
- `working_distance_mm` — axial distance with explicit endpoints and medium. For a dry objective
  state whether the object plane is the exposed specimen or a cover surface. For immersion,
  distinguish the liquid gap from the full specimen-to-objective distance and record the cover
  thickness and specimen depth when applicable. If an external diaphragm is closer than the
  first glass vertex, give its location separately. Compare only like endpoints.

Record the wavelength and medium of each calculation. Use a geometric vertex-to-sensor measurement
only with explicit endpoints and image plane.

### Afocal output

For an afocal telescope, `first_order.angular_magnification` is the signed ratio of the
paraxial output angle to the object-space input angle in radians (unit `1`). Negative
values indicate an inverted view. State the vacuum wavelength and conjugate. With
the same medium on both ends, this ratio is the D coefficient of the complete afocal
ray transfer matrix. A finite effective focal length of the objective alone belongs
to that group.

Give the object-space angular field and `aperture.entrance_pupil_diameter_mm`. The
`aperture.exit_pupil_diameter_mm` is the diameter of the image of the aperture stop.
Measure `aperture.exit_pupil_distance_mm` along the outgoing optical axis from the
last optical surface vertex, positive downstream. Identify the pupil plane and
wavelength. A monitor at this plane samples the outgoing bundle. The observer's
retinal image and visual acuity require a separate eye model.

## Aperture

Preserve each quantity's convention and conjugate. `f_number` denotes image-space f-number,
`paraxial_working_f_number` denotes a paraxial working f-number, `entrance_pupil_diameter_mm`
is a length and `object_numerical_aperture` is an object-side NA. Include the declared system
aperture where the native model establishes one.

For an immersed object, `object_numerical_aperture` is the absolute object-medium index times
the sine of the cone half-angle. It can exceed one. State the medium, index, vacuum wavelength,
temperature and field. Keep the declared cone separate from the transmitted pupil samples.
A geometric point source launches in its native medium. Trace from the specimen through every
downstream interface, excluding any cell wall behind the source. An external air-to-air focal
length through the entire cell does not describe that conjugate.

A geometric point pupil can establish an on-axis sampled `object_numerical_aperture` when the native trace includes its rim. Record the wavelength, object medium index, launch sine and pupil arrivals. If the outer rays clip, keep the nominal target separate from the supported NA. The sampled pupil does not establish transmitted power or off-axis acceptance.

### Axial paraxial aperture

The intake report's `paraxial_aperture.samples` supplies `PROJECT_DERIVED` f-numbers per native configuration. Copy the sample's `data` under the named `aperture` field. In schema 1.1, put it in the matching `configurations[].aperture`. The calculation traces an on-axis paraxial ray through the Engine-resolved surfaces and materials and finds the tightest clear aperture along that path.

| Configured conjugate | Search field | Convention |
| --- | --- | --- |
| `infinite_to_finite` | `aperture.entrance_pupil_f_number` | `efl_over_admitted_entrance_pupil_diameter` |
| `finite_to_finite` | `aperture.paraxial_working_f_number` | `paraxial_image_space_marginal_ray` |

Both facts carry `conditions.method: axial_paraxial_clear_apertures`, `field: on_axis`, the `conjugate`, `convention` and numerical vacuum `wavelength_nm`. The finite-conjugate fact also gives `object_distance_mm`, from the axial geometric point source (or the axial Gaussian waist for a Gaussian launch) to the first optical surface vertex. Its f-number is the reciprocal of twice the magnitude of the reduced paraxial image-space marginal-ray angle. A centered lens rim can limit the admitted cone and support these two facts.

A stop plate whose outline ends at its opening blocks no light outside it, so the calculation leaves it out. The Engine does not follow a pupil ray that passes outside such a plate, so its trace can admit a slower cone. Where counting the plate changes the f-number, the sample gives `flush_stop_limit` with the plate's `limiting_aperture` and that `value`. Where the change is 1 % or more at any sampled wavelength, the check reports `FLUSH_STOP_LIMITS_ENGINE_CONE` as a warning, once for each configuration, aperture fact and plate, naming the sampled wavelengths and the largest change; a smaller change appears only in the sample. Extend the plate beyond its opening when it is meant to block light.

Record printed targets as `aperture.nominal_f_number` with `basis: SOURCE_STATED`. Supply a verified per-configuration fact for new or changed native Projects when the checker can compute it and a nominal value is recorded. If the checker reports `UNCONFIRMED`, leave the calculated field absent. A nominal target alone leaves a hard f-number constraint unconfirmed. The checker compares a stored Project fact with the recomputed result under the same conditions.

For a circular diaphragm, `stop_opening_diameter_mm` describes twice the opening radius saved in
the Project. A model solved to target a nominal f-number may use `DERIVED` for this diameter and
record `STOP_FROM_DERIVED_APERTURE` in `approximations`. Intake flags a conflicting `SOURCE_STATED`
diameter (`SOLVED_STOP_SOURCE_STATED`) or a solved diameter different from twice the sole native
opening radius (`SOLVED_STOP_DIAMETER_MISMATCH`). Retrieval takes the native geometry where supported.
The nominal target, physical diameter and admitted paraxial cone are separate quantities.

### Sampled geometric aperture

The intake report's `paraxial_aperture.limitation` explains the scope of a successful sample.
A rim at the paraxial ray height can still pass the real marginal ray. Preserve the clear radii
and check the real pupil before attributing a limit to clipping.

The following `aperture` facts use `basis: PROJECT_DERIVED` and `conditions.method:
axial_geometric_pupil`. They describe the outer transmitted sample of the working cone,
bounded by the declared launch and the first failure found from the axis outwards. Require
the full transmitted surface sequence and a counted crossing at the image plane. An element
rim can set the limit without an explicit stop. These facts do not establish a continuous
clear aperture, field coverage, image quality, Gaussian validity or throughput.

| Member | Convention |
|---|---|
| `sampled_object_numerical_aperture` | Finite object, object index times sine of the launch half-angle |
| `sampled_entrance_pupil_diameter_mm` | Infinite object, twice the collimated ray's entrance height |
| `sampled_entrance_pupil_f_number` | Infinite object, magnitude of EFL divided by that diameter |
| `sampled_working_f_number` | Reciprocal of twice the traced image-side numerical aperture, including the image medium index |

Give the conjugate, on-axis field, vacuum `wavelength_nm`, convention and finite
`object_distance_mm` where applicable. Keep the launch and sampled cone separate.
`aperture.verification` can record the pupil grid, first failed sample, limiting surface,
arrival counts and field checks for this revision. This check stays outside search.
Sampling a plane chosen from the paraxial entrance image of a rim does not establish a
physical diaphragm there.

### Stop validity: `design.aperture_validity`

A record's eligibility for stop-dependent evaluation is machine-readable, not prose:

| Field | Meaning |
|---|---|
| `state` | `STOP_BLOCKING`, `STOP_NOT_BLOCKING` or `NO_STOP`. A Project without an `APERTURE_STOP` model is `NO_STOP`, with `stop_blocks_light` and `eligible_for_stop_dependent_evaluation` false, even when its source's stop is carried as a surface's clear aperture. |
| `stop_blocks_light` | Whether the Project's stop plate actually blocks light outside its opening. |
| `basis` | Why the state holds. |
| `consequence` | What the state means for the record, in prose. |
| `eligible_for_stop_dependent_evaluation` | Whether the record may be evaluated at all against a stop-dependent constraint. |
| `satisfies_stop_dependent_constraints` | Existing intake summary of whether the record carries evidence for stop-dependent matches. |
| `satisfaction_basis` | Explanation of that intake summary. |

A centered circular stop with an outer radius greater than its opening radius has an opaque
annulus. Equal radii leave no blocking area outside the opening. For a single such plate, intake
reports `STOP_PLATE_STATE_MISMATCH` if the recorded state or either eligibility or blocking flag
contradicts the radii. Other surfaces can still set the axial limit. Compare their clear radii at
the actual ray heights, since a smaller radius on another surface alone cannot identify the limiter.
An aperture definition can name the limiting member or surface at the recorded wavelength.

A blocking plate makes a Project eligible for analyses that require a physical stop. A match
requires the result appropriate to the requested metric, such as a pupil sample or an illumination
calculation. Evaluate each supported fact on its own conditions. An unmeasured field result does
not affect a query for the Project's stop opening or focal length.

## Field

Index the field configured or evaluated for the native Project, keeping angular, object-space and
image-space quantities distinct.

| `kind` | Fields | Meaning |
|---|---|---|
| `ANGULAR` | `full_field_deg`, `half_field_deg`, `field_points_deg` | Field angles. The full field is twice the largest stated half field. |
| `OBJECT_HEIGHT` | `max_object_height_mm`, `field_points_mm` | Object-space field size in millimetres, not an angle. |
| `IMAGE_HEIGHT` | `max_image_height_mm`, `image_height_kind`, `field_points_mm` | Image-space field size. An image quantity: neither an object-space field nor an angle. |

A missing field leaves the requested field constraint unconfirmed.

### Chief-ray field check

`field.verification` records a chief-ray check of the stated fields on the current revision. The
checks in the collection differ. This section defines the stop-centred check, which gives its
per-point results in one of the two forms below. A stop-centred check traces, for each stated field
point, the stop-centred chief ray: the beam-centre ray aimed so that it crosses the aperture-stop
plane at the stop centre within a stated aim tolerance. It runs on the exact committed Project and
configuration, with every point on the native image plane. The trace may widen the plane's active
area but keeps its pose. Image heights are radial distances on that plane from the on-axis
chief-ray hit point. Field angles are object-space angles to the optical axis.

`field.verification.state` uses one vocabulary. `validation.field` equals it when the record has
both. For a stop-centred check the states mean:

| State | Meaning |
|---|---|
| `MATCHED` | Every traced chief ray passes every surface of the Project in order and reaches the image plane. A check that states a `relative_tolerance` also finds every point within it. |
| `CLIPPED` | A traced chief ray does not pass every surface in order to the image plane. It bypasses a finite surface, meets an opaque rim or wall, or stops before the stop plane. Such a ray cannot establish transmission through the prescription. `verified_half_field_deg` is then the largest stated field up to which every chief ray is transmitted. |
| `DIFFERS` | Every traced chief ray reaches the image plane, but a stated field point is not reproduced. Its ray cannot be aimed at the stop centre within the aim tolerance, or its height lies outside the stated `relative_tolerance`. |
| `NOT_CHECKED` | The check was not run on this revision, or the Project cannot place a stop-centred chief ray. Give the reason in `field.verification.basis` when the check was attempted. |

With `CLIPPED` or `DIFFERS` the stated field keeps its `SOURCE_STATED` basis, but it is not
confirmed. Other collections use `TRACED` for traced heights recorded without a verdict, and
describe the trace in `field.verification.basis`.

A `MATCHED`, `CLIPPED` or `DIFFERS` record whose verification carries neither form below (inline
`fields[]` with `chief_rays[]` and `traced_by`, or an evidence extract with `method`,
`relative_tolerance` and `source`) states its own rule in `field.verification.basis`, and the state
means what that rule says. Examples are a check that accepts a chief ray reaching the image plane at
some sampling wavelength, with no stop centring or surface-order test, and an archived audit that
compares chief-ray image heights with prescribed samples. The definitions above and the members
below do not apply to such a record.

A stop-centred check gives its per-point results in one of two forms:

- Inline: `fields[]` gives each field's `paraxial_image_height_mm` and its `chief_rays[]`, one per
  wavelength in `wavelength_nm` order. Each ray has an `outcome`: `TRANSMITTED` with
  `image_height_mm`, `BYPASSES_SURFACE` (the ray passes outside that surface's element) or `CLIPPED`
  (it meets an opaque rim or wall). A ray that is not transmitted names the `surface_id` where it
  left the sequence. `stop_centred` says how the ray was aimed, not where it was cut. A ray without
  it, or with `true`, is the stop-centred chief ray: aimed through the surfaces' profiles, without
  their rims and walls, it crosses the stop plane at the stop centre, so a rim that cuts it in front
  of or behind the stop leaves it the chief ray. `stop_centred: false` marks a field for which no ray
  through the profiles reaches the stop centre. The reported ray is then the field source's own
  beam axis. `wavelength_nm`, `wavelength_medium`, `project_revision` and
  `traced_by` state the conditions. `traced_by` names the `os-optics` release and how the ray was
  aimed.
- Evidence extract: `field.verification` gives `method`, `engine_version`, `wavelength_nm`,
  `wavelength_medium`, the `image_plane`, the `first_order_reference`, `relative_tolerance` and
  `maximum_absolute_relative_difference`, the largest relative difference. Its `source` names an
  evidence-extract section bound to the Project's SHA-256 and the record revision. That section
  holds one row per stated field point, with the following values:
  - the field value and status;
  - the chief-ray image height;
  - the first-order height and relative difference;
  - the chief-ray angle to the plane normal;
  - the stop offset;
  - `within_declared_aperture`, whether the hit point lies inside the plane's declared active area.

  The section also gives the aim and plane conditions, the command that reruns the trace and, for a
  point that does not arrive, where its chief ray stops. Its rows do not list the surfaces each chief
  ray met.

  For a finite conjugate, `axial_object_point_mm` locates the object plane in Project coordinates.
  An `OBJECT_HEIGHT` row uses radial `object_height_mm` and the magnitude of the signed paraxial
  chief-ray magnification on the fixed receiver. An `IMAGE_HEIGHT` row uses
  `requested_image_height_mm` as the radial target. Its `solved_object_height_mm` is the object
  radius that produces that image height within `height_tolerance_mm`. Leave the solved value
  and measured height null when the solve fails. Record the reason in `not_evaluated`.
  A Project with several configurations can name a separate evidence section per configuration.
  The section's `configuration_id` identifies the native state used for the trace.

  An optional `field_verification_lines` section, named by `field.verification.wavelength_aggregation`,
  repeats the trace once per sampling wavelength, with the chief ray aimed at the stop centre at that
  wavelength. It gives `surface_sequence`, the surfaces the on-axis chief ray meets in order, which are
  every surface of the Project's compound model. Each row gives the wavelength, field value,
  `outcome` (`TRANSMITTED` when the chief ray meets every surface of that sequence in order and
  reaches the image plane, else `NOT_TRANSMITTED`), image height, first-order height at that
  wavelength, relative difference, stop offset, `within_declared_aperture`, `surfaces_met` and, for a
  ray that is not transmitted, `stopped_at_surface`. `tool` names the `os-optics-kit` source commit
  and the `os-optics` version and commit. `reproduces_field_verification` compares its d-line rows
  with the `field_verification` section. Both commands are meant to be rerun on demand with the
  `os-optics` `main` selected for the work. Inspection or release qualification compares the traces
  with the recorded values and names the engine commit used.

Both forms are check members, so they add no search facts.

A check that states a `relative_tolerance` compares each image height h with a first-order reference
height. The field kinds are not interchangeable:

| `kind` | Stated value | First-order reference height |
|---|---|---|
| `ANGULAR`, object at infinity | angle θ in degrees | `EFL * tan(θ)` |
| `OBJECT_HEIGHT`, finite object | object height h in mm | `m * h`, with paraxial magnification m |
| `IMAGE_HEIGHT` | image height in mm | the stated height: the check solves the field that lands there |

The difference from the reference height is a first-order comparison. It is not a distortion figure
unless the source states a reference projection. The tolerance bounds the relative difference
`(h - h_ref) / h_ref`, so it catches a mis-stated field, such as a full field given as a half field
or a height in the wrong space. A design meant for a projection far from the reference, such as a
fish-eye lens, needs that projection stated before it can be `MATCHED` under a tolerance. A check
without a `relative_tolerance` reads the difference from the paraxial height as the modelled
distortion, not as a mismatch.

A value taken from that trace, such as a distortion sample, carries `trace_conditions` with
`method_basis: TRACED`, the current `project_revision`, the `wavelength_nm` and
`wavelength_medium` of the ray it uses, any reference quantity such as
`paraxial_reference_efl_mm`, and the same `traced_by`. A field whose ray at that wavelength is not
transmitted has no such value.

The reference height of a traced point uses the angle the field source's pose sets, the angle its
chief ray is traced at. Use `field_deg` to identify a field point. It may be rounded for display.

A record `MATCHED` by this check may state `image_format.image_circle_diameter_mm` as twice the
chief-ray image height of the largest stated field at the native image plane. It carries `basis:
PROJECT_DERIVED`, `eligible_for: DISCOVERY_ONLY` and the field, plane and wavelength conditions in
`conditions`, which the index reads as comparison conditions. `calculation_conditions` instead
records how a value was calculated without a ray trace, such as a paraxial estimate (see [Evidence
carried over from an earlier revision](#evidence-carried-over-from-an-earlier-revision)). When the
trace widened the plane's active area beyond its declared radius, the circle's `definition` says so. The
value is geometric chief-ray coverage of the stated field. Illumination and edge image quality stay
unconfirmed. A `CLIPPED`, `DIFFERS` or `NOT_CHECKED` record gains no `PROJECT_DERIVED` image circle
from this check. An image circle such a record carries rests on another basis, such as a
source-stated value or a paraxial `DERIVED` estimate. The per-point chief-ray angle in the evidence
is not a CRA search fact, and the check evaluates no MTF.

### Sampled fields at the entrance pupil

A `TRACED` field check with `fields[].arrivals` uses the saved Project's primary entrance pupil.
For each positive-Y field angle in degrees, launch parallel rays from the source plane.
For a finite field, launch from the positive-Y object height in millimetres. The default pupil
grid uses the center and the four cardinal points at 0.5 and 0.999 times the pupil radius.
With `verification.samples_per_pupil: 73`, use the center and six rings with fractional radii
`sqrt(k/6)` for `k = 1…6`. Each ring has twelve samples spaced by 30° starting at positive X. Repeat at each
source wavelength, including on axis. Count a ray only when it follows the complete axial
surface sequence in order and reaches the active area of the saved receiver.

Each row gives arrays in `verification.wavelength_nm` order. `arrivals` counts the rays that pass.
`center_height_mm` is the pupil-center ray's radial image height for the default grid or its
signed Y coordinate for the 73-ray grid. It is null if the ray fails.
`sample_rms_radius_mm` is the unweighted RMS distance of the arriving samples from their
centroid, or null for fewer than two arrivals. The pupil center is a paraxial aiming point.
Real rays can miss the stop center. The sample counts and radii describe geometric clipping
and spread only. They cannot establish illumination, resolution or image quality across the field.

A `PROJECT_DERIVED` field with this check ends at the last consecutive sample from the axis
where the pupil center arrives at every line and a majority of the rays arrive at each line
(at least five of nine or 37 of 73).
This gives a reproducible sampled extent even when the outer pupil clips. It does not
guarantee transmission between samples. `verification.stated_field` preserves any original
field targets separately. Where an image height suggests a test angle from the primary EFL,
the angle is a probe and the stated image height remains unconfirmed.

### Evidence carried over from an earlier revision

A revision that changes a Project's wavelengths or geometry may keep evidence it did not recompute.
Such evidence must state the conditions it was obtained under, and it must not be presented as a
check of the current revision:

- `field.verification.state` describes the current revision only. When a check was not repeated,
  the state is `NOT_CHECKED`. The earlier result goes under `field.verification.historical`, with
  its own `state`, `wavelength_nm`, `wavelength_medium`, `project_revision` and `project_sha256`.
- A value kept from an earlier trace carries `trace_conditions` on the value itself:
  - `method_basis: HISTORICAL`;
  - `project_revision` and `project_sha256` of the Project that was traced;
  - `wavelength_nm` and `wavelength_medium`. `os-optics` reads source lines as vacuum wavelengths,
    so a trace's medium is `vacuum` even when its numbers are the air F, d and C values;
  - any reference quantity it used, such as `paraxial_reference_efl_mm`;
  - `traced_by`;
  - `retraced_at_project_wavelengths: false`.
- A value calculated from the current revision without a ray trace carries `calculation_conditions`
  with `method_basis: PARAXIAL`, the wavelength and the formula.

These members are review evidence. They sit inside `verification`, which is a check member, or on
`DERIVED` values that the retrieval projection does not admit, so they add no search facts.

## Area illumination

`performance.target_irradiance_uniformity` gives the minimum divided by the maximum
irradiance at the sampled target positions, in unit `1`. State the illumination geometry,
wavelength, angular extent, entrance aperture, receiver position and target region in
`conditions`. For a circularly symmetric disk, `sampled_field_fractions` gives the
sample radii divided by the target radius. Record the irradiance profile, normalization,
sampling settings and model assumptions in the evidence. The sampled ratio alone cannot
establish continuous uniformity or absolute throughput.

## Gaussian beam expansion

For an afocal beam expander, the following `performance` metrics refer to one input beam and
output observation. State the vacuum wavelength, input waist radius and location, beam quality
factor M², power, polarization, ambient conditions and output plane. The Gaussian metrics use
paraxial propagation and the 1/e² intensity convention.

| Metric | Value | Definition |
|---|---|---|
| `beam_expansion_ratio` | `value` | Output waist diameter divided by input waist diameter. |
| `output_beam_diameter` | `value_mm` | Diameter at the specified observation. It can exceed the output waist diameter. |
| `far_field_half_angle` | `value_deg` | Gaussian far-field divergence from the axis in the output medium. |
| `detected_power_fraction` | `value` | Power detected in the stated active area divided by input power. Identify included losses. |

## Sampling grids

`sampled_field_fractions` on a performance entry (or another fact object) lists the ordered
sample positions behind a sampled value such as an interval MTF minimum. It is a comparison
condition of that value: queries pin it with `required_sampled_field_fractions`, and `compare`
treats different grids as not comparable.

## Evidence extracts

An evidence extract is a committed JSON file that holds the sourced data a record's facts rest on.
Every extract follows one contract:

- the top level is a JSON object;
- `schema` is `"opensci.lens.evidence_extract"`;
- `record_id` (a string) names the record the extract belongs to;
- `sections` is a non-empty object, and no member of it is `null`. A section is the unit a
  reference addresses; its value is any other JSON value;
- only the members of `sections` are addressable. Keep each section focused on the optical result and its conditions.

References:

- a fact's `source` is `{path, sha256, section}` and names one member of `sections`;
- `evidence_extract` is `{path, sha256}` and names the record's extract as a whole, so
  `inspect --evidence` can address each of its sections;
- `path` is corpus-relative with `/` separators, and `sha256` is the SHA-256 of the file's
  LF-normalized bytes.

Strict intake enforces the object root, the `schema` string and the `sections` object of every
referenced file. For the file named by `evidence_extract` it also requires the
top-level `record_id` to be a string equal to that record's `record_id`: the hash proves which
bytes the record pins, and only `record_id` says they are this record's extract, so a copied or
mistyped path is caught. A fact `source` may name a section of another record's file; its
`record_id` is not compared. Each violation is `EVIDENCE_MALFORMED`, naming the file and the
field, and a warning under `--allow-unresolved-evidence`. The reference then stays unresolved,
and a rejected `evidence_extract` makes no section addressable through it, even when
another reference put the same file in the index. The index stores only files that pass the
checks of the reference that reached them, and re-hashes their bytes on every read.

## Member types

The builder indexes, hashes or iterates the members below, so each must have its stated type when
present (`null` counts as absent unless noted). A violation is an error finding naming the file and
the field (`INVALID_FIELD` unless noted), never a crash.

| member | type |
|---|---|
| `aperture`, `cost_proxy`, `field`, `first_order`, `image_format`, `spectrum`, `validation`, `analysis_evidence` | object |
| each `analysis_evidence.<study>`, its `status` | object, string |
| every section, fact object and performance entry: `basis`, `definition`, `condition`, `eligible_for`, `state` | string |
| the same: `conditions` | object or string |
| the same: `system_aperture` | boolean |
| the same: `sampled_field_fractions` | non-empty list of finite numbers |
| a fact's `source`, including within `configurations[]` or a list | Evidence reference object. A malformed reference produces `EVIDENCE_MALFORMED`. |

| a section's `<member>_basis` | string |
| `design.lens_type`, `design.design_scope`, `design.conjugate` | string |
| `design.module_role` | non-empty string; `null` is invalid (see below) |
| `design.aperture_validity` | object |
| `evidence_extract` | object; `null` is invalid (`EVIDENCE_MALFORMED`, downgradable) |
| `native_project.engine_version`, `validation.paraxial`, `validation.field`, `validation.project_check` | string |
| a Project's `configurations[].label` and `.name` | string (`PROJECT_CONFIGURATION_INVALID`) |

A record, Project, batch manifest or evidence file whose top level is not an object (the literal
`null` included) is an error finding too; a discovered file is never skipped silently.

### `design.module_role`

Optional. For a phone module, where it sits in a device: `main_camera`, `ultrawide`, `telephoto`
or `front_camera` (aliases `main`, `ultra_wide`, `tele`, `front`). It is a record-level facet, not
a statement about what the prescription is. Another string is indexed verbatim with an
`UNKNOWN_TERM` warning.

## Materials

Keep the native glass dispersion model and the environment in which it applies. When parameters
are fitted to index samples, give the wavelengths, model, parameters, validity band and residual.
A single index plus an Abbe number does not establish a continuous dispersion law. A constant-index
approximation supports monochromatic geometry at its specified wavelength. It cannot establish
chromatic correction. Preserve material model limits when evaluating color or spectral coverage.

When `materials.model_glasses[]` compares a named catalog substitute with `stated_nd` and
`stated_vd`, use the native Project law, including its index reference. Evaluate at 20 °C and
101325 Pa on the F, d and C lines (486.1327, 587.5618 and 656.2725 nm in air). Convert each
line to vacuum with the engine and take the glass index relative to air at that wavelength.
`catalog_nd` is the resulting d-line index and `catalog_vd` is (nd − 1) / (nF − nC).
`index_difference` and `abbe_difference` are signed, dimensionless catalog minus stated
values. Compute both before rounding for storage. These comparisons describe a substitution
and do not contribute to ranking.

## Approximations and unsupported constructs

`approximations` lists every modelling decision that changes the optics or its interpretation,
with a stable `code`.

`design.conjugate` and a configuration's `conjugate` describe the native Project, in the direction
light travels through it. A Project traced opposite to the design's use keeps that conjugate and
lists `REVERSED_OBJECTIVE_MODEL`. It applies to a microscope or stereo microscope objective modelled
from the tube side, with collimated light entering there and the specimen plane as the image plane,
so the Project is `INFINITE_TO_FINITE`. The index projects this marker alone as
`design.native_orientation: REVERSED_TUBE_TO_SPECIMEN` in each configuration.
The marker's `detail` says whether the source describes an
infinity-corrected or afocal objective, whose use is the reverse of the Project, or states neither,
in which case the collimated input is a modelling choice. `unsupported_constructs` lists what the source contains and this record does
not represent. An accepted record has no construct in that list that affects the design.

## Verification

Check that the engine opens the Project, that its configurations match their records and that each
searchable optical fact is established by the committed model or by analysis applicable to that
revision. A successful geometry check alone cannot establish image quality. See [Choose the
checks](../CONTRIBUTING.md#choose-the-checks) for contributor and maintainer commands.

`validation.paraxial` in existing records is a legacy source-comparison verdict: `MATCHED`,
`DIFFERS` or `NOT_CHECKED` under the rule that record's intake used. It is contribution metadata.
No value of it blocks intake, and the index omits it. New comparisons follow [Compare with source
values](../CONTRIBUTING.md#compare-with-source-values).

### Optical-solids observations

`validation.solids_findings` is the historical observation. Its `validation.engine_version` names
the build version when known. A missing list leaves the observation unknown. An empty list states
that the check reported no issues.

The [solids snapshot](../maintenance/solids.json) records a separate check of the
corpus at `corpus_commit`. It names the Engine by `engine_commit` and `engine_version`. To reproduce
it, check the Projects at that corpus commit with the named Engine's `check_project`, using the
default 0.35 edge-thickness review ratio. See [Compare optical solids](../CONTRIBUTING.md#compare-optical-solids)
for the comparison rules.

`comparison_counts` summarizes the original comparisons against historical record entries.
The `observations` object is keyed by record ID and includes every checked Project. Each row
identifies the checked `record_revision` and `project_sha256`, the historical
`stored_engine_version` if present, the `comparison` and all checked configurations. Each
configuration gives the structured `issues` from the Engine, omitting the message and text
location. The unconfigured Project has a null configuration ID. For
`EDGE_THICKNESS_IMPLAUSIBLE`, `value_mm` is the edge thickness and `limit_mm` the review
threshold (35% of the smaller clear diameter at INFO, 150% at WARNING). For
`EDGE_FAR_BEYOND_CLEAR_APERTURE`, the values are the glass outline radius and three times the
surface clear radius. The excess over the clear radius must also exceed 2 mm. Both findings
flag dimensions for review and can accompany a valid solid.

Look up the historical record at the specified corpus commit. Intake uses the snapshot as a
per-configuration baseline only for identical Project bytes. A change to a Project needs its
own check. These observations are maintenance evidence and do not enter the search index.

## Intake manifests

The numbered files under `maintenance/manifests/` retain the accepted record IDs and aggregate
outcomes for historical intake work. An accepted ID must resolve to a current record. A manifest
is independent of the record's storage shard and optical classification.

## Record schema version 1.1: configurations

`record_schema_version` `"1.1"` adds one optional top-level member, `configurations`. It is
additive: every other field keeps the meaning stated above.

A record uses it when its native Project declares several `os-optics` configurations (for
example the wide and tele positions of a zoom). Each one is a separate candidate that a query can
match:

```json
"configurations": [
  {"configuration_id": "Wide", "label": "wide end",
   "first_order": {...}, "aperture": {...}, "field": {...}, "performance": [...]},
  {"configuration_id": "Tele", "label": "tele end",
   "first_order": {...}, "aperture": {...}, "field": {...}, "performance": [...]}
]
```

### Allowed keys

An entry may contain exactly these keys:

- `configuration_id` (required);
- `label` (optional);
- the section overrides `conjugate`, `first_order`, `aperture`, `field`, `image_format`,
  `spectrum`, `performance`, `analysis_evidence` and `cost_proxy`.

Any other key is `INVALID_FIELD`.

### Identifiers

- `configuration_id` must match exactly an id that the native Project declares in
  `configurations[].configuration_id`.
- A Project id must start with a letter, may contain only letters, digits, `_` and `-`, and may be
  at most 64 characters long. Ids must be unique case-insensitively and must not be a reserved
  device name.
- Two entries may not share an id (compared case-insensitively).

### Configuration view

Each entry defines a configuration view. Its section **replaces** the top-level section of the
same name. An entry's `conjugate` replaces `design.conjugate`. The index projects each view onto
eligible Project facts and attaches `configuration = {configuration_id, label, native: true}`.

Every constraint of a query is evaluated against one view. A record never matches because
different configurations satisfy different constraints.

A reader of `record.json` resolves the view before it reads a configuration-dependent section.
An entry's `conjugate` replaces any record-wide `design.conjugate`; a configuration that has
neither has no conjugate. For example, a zoom position focused at infinity is `INFINITE_TO_FINITE` and the
same position focused at 2 m is `FINITE_TO_FINITE`. Compare an outcome for one configuration
with facts from that configuration's view only.

### Sections that cannot be inherited

`first_order`, `aperture`, `field`, `performance` and `design.conjugate` depend on the
configuration. With `configurations`, each of them must either be absent at the top level or be
overridden by every entry. Otherwise one configuration would silently inherit another's values,
which is `INVALID_FIELD`. Sections that do not vary, such as `spectrum` or `image_format`, may stay
at the top level and are shared.

### Count and hash

- `design.configuration_count`, when present, must equal the number of entries.
- `record_hash` covers `configurations` like any other member.

### Zoom positions and focus states

Keep the zoom positions and focus states of one prescription in one Project. Give each group that
moves its own components, because a configuration overrides component poses, observation poses
and source models, not the members of a compound unit or an optical model's parameters such as a
stop opening. A configuration moves every component of a moving group by the same distance. Name
zoom positions and focus states apart in `configuration_id` and `label`, for example `Tele` and
`TeleNear`. Give each focus state its own `conjugate`. A finite object state gets the object
distance in its source pose.

Compute `first_order` effective and back focal lengths with the `os-optics` paraxial analysis of
the configured Project over every lens and filter component in the order light meets them.
State the method in the fact's `definition`. Intake projects component poses along the configured
axis, using the axial source direction when available. It checks stored `ENGINE_COMPUTED`
lengths against the engine's results at the native vacuum wavelengths. A rear filter contributes
to the path and defines the last vertex for BFL. Store the applicable axial paraxial f-number
sample in each configuration.

### Compatibility

A record without `configurations` (every `1.0`
record, and a `1.1` record that omits the member) is indexed as exactly one configuration:

- If its native Project declares no configurations, the configuration is the Project as written:
  `configuration_id` is `null`, `native` is false and the label is `"project as written"`.
- If the Project declares exactly one configuration, the single indexed configuration takes that
  native id and label.
- If the Project declares two or more configurations, the record must map them in
  `configurations` (`CONFIGURATION_UNMAPPED`).

A `1.0` record must not carry `configurations`.

### How the index reads records

[INDEX_SCHEMA.md](INDEX_SCHEMA.md) describes the index and build findings.
[RETRIEVAL.md](RETRIEVAL.md) describes how the index reads records: discovery, configuration views,
facets, typed facts, evidence resolution and the query semantics.
