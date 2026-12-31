# Optical modeling and intake checks

## Geometry and conjugates

Preserve the surface sequence, sign convention, units, stop location and material on each side of
every interface in the native Project. Keep air spaces, cover plates and cemented interfaces in the
optical path. Use the prescribed axis consistently for source, optics and receiver.

For an infinite object, place a collimated source on the design axis. Record whether the image plane
is a specified receiver or the paraxial rear focal plane. A diverging system may have a virtual
rear focus. For a finite object, state the plane used for the conjugate. In an objective with a
cover glass, measure the specimen distance from the stated surface and count the glass once.
Keep working distance, focal distance and mechanical clearance distinct.

A printed back focal length can be measured from a surface other than the last one in the table,
such as the last lens surface in front of a cover plate, and it can be an air-converted length.
Identify its reference surface and convention before comparing it with a Project value. A printed
zero spacing between a curved surface and a plate or another element is a contact on the axis. Two
separate bodies cannot meet at a point in the trace, so keep a negligible air gap taken from an
adjacent space, or join the bodies in one surface sequence where they share the surface, and state
the choice in the record.

If a design is a zoom or a focusing system, use native configurations when the geometry defines
their relationship. A single verified position supports only that position. A straight optical
train alone cannot establish that a module is folded.

## Wavelengths and materials

Record vacuum wavelengths of native sources at computational precision. If a line was specified
in air, convert it once at the modeled atmospheric conditions. Check the Project's illumination
wavelengths against each material and optical model's valid band after rounding.

For a wavelength in air, solve λvac = λair × n_air(λvac) with
`os_optics.prescription.ir.air_to_vacuum_nm`, then apply `rounded_vacuum_nm` once.
At 20 °C and 101325 Pa, F, d and C at 486.1327, 587.5618 and 656.2725 nm in air
correspond to 486.266176, 587.721865 and 656.450687 nm in vacuum. Keep the actual
input wavelength on historical calculations, including glass fits.

Keep the index reference (air or vacuum), dispersion law and wavelength basis explicit. An index
printed in a patent or glass catalogue, such as nd, is normally relative to air at the glass's
reference conditions; declare it with an air index reference rather than as an absolute index. A single
refractive index supports a constant-index model at that wavelength. Two glass parameters alone
cannot determine broadband dispersion. Identify any fitted or approximate law and the interval
over which its error is known. A spectral sampling span alone cannot establish continuous coverage
or chromatic correction.

For a Sellmeier fit to air-relative nd and Vd on vacuum F, d and C samples, use
`index_reference.index: RELATIVE_TO_AIR` and `wavelength: VACUUM`. Supply the fit's vacuum
band and reference air conditions. When adopting the glass-table convention as a modeling
assumption, use `stated_by: PUBLISHER` and explain the inference in `basis`. Check the law at
its actual fit samples. Some models already include the air factor in their coefficients.
Applying it twice introduces a second error. Check mixed prescriptions one material at a time.
After a correction, recompute the paraxial receiver only when the model derives it from
focus. Retain specified receivers and report the signed back focal distance separately.

## Apertures and field

An aperture stop needs both an opening and surrounding material that blocks light. Check the
admitted axial cone through all clear apertures. Another surface can limit the entrance pupil
even when the nominal iris opens farther. Keep entrance-pupil f-number, finite-conjugate working
f-number and object-side numerical aperture distinct.

For an iris with an unknown outer radius, bound the footprint at the plate plane. Between two
transmitting surfaces in homogeneous air, every direct ray joining their clear apertures stays
within the cylinder containing both endpoints. A plate extending to that cylinder can intercept
rays outside the opening. Check the radial gap to neighboring sag profiles and the native solids.
If the opening leaves no room for an annulus, keep the supported geometry and record the limit.
Do not treat a ray lost outside a flush plate as evidence of physical blocking.

For derived clear apertures, trace the chief and pupil rays across the requested field, including
interior positions and the edge. Check where the aspheric profile and physical element edges
remain valid. Give the verified field, the clear-aperture assumption and any clipping. A ray that
bypasses a finite surface cannot establish transmission through the prescription.

Measure image height and chief-ray angle on the specified receiver under the configured conjugate.
A stated sensor size is a geometric constraint. Confirmation of field coverage depends on the
tested field mapping, and a claim of image quality needs its own field-dependent evidence. The
[camera evidence guide](CAMERA_SEARCH_EVIDENCE.md) describes the sampling grid and spectral
conditions for MTF and illumination.

## Numerical checks

Open the Project with the supported engine, check its solids and evaluate paraxial properties at
the modeled wavelength and configuration. Differences in wavelength convention, material
dispersion, stop placement, image plane or conjugate can change results even for identical
surface radii. Correct the native prescription or qualify its facts under the conditions it
actually supports. Keep only compact, revision-specific supporting optical evidence with the
record. See [contribution checks](../CONTRIBUTING.md#choose-the-checks) for the executable checks.
