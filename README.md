# os-optics-lens

<!-- BEGIN INDEX COUNTS -->
**2,818 searchable records · 2,877 configurations**
<!-- END INDEX COUNTS -->

Find a starting prescription from an optical brief, compare the configurations that meet the brief,
and open the selected native Project in `os-optics`. The Python package includes the prescriptions and
a prebuilt index. Once installed, searches run offline using the Python standard library.

## Find an editable camera lens

Install the package with `pip install os-optics-lens`. From a checkout, `uv build --wheel` builds the current
code and data together. Install the wheel from `dist/` to use that snapshot.

For an 18 mm full-frame design, allow a 5% focal-length tolerance and require an image circle of
at least 43.27 mm. Specify both limits in the same query so they apply to one configuration.

```sh
os-optics-lens search --mode specification --filter design_type=camera_lens \
  --where 'first_order.effective_focal_length_mm between_inclusive [17.1,18.9]' \
  --where 'image_format.image_circle_diameter_mm gte 43.27'
```

Candidates carry a record ID, revision, configuration and an outcome for each requested constraint.
`UNCONFIRMED` means the Project lacks a comparable value for that requirement. To check the effective
focal length of the 18 mm candidate and take its prescription into the engine, use its ID:

```sh
os-optics-lens inspect lens-6d2d03b5ab3c --fields first_order.effective_focal_length_mm
os-optics-lens project lens-6d2d03b5ab3c --out work/camera.project.json
os-optics project check work/camera.project.json
```

Use `facets` to find design types or applications, `fields` to see which units and conditions a
quantity supports, and `compare` to evaluate the same quantity across candidates. For an optimization
starting point, allow the focal length to vary around a target:

```sh
os-optics-lens search --mode starting_point --filter design_type=camera_lens \
  --target first_order.effective_focal_length_mm=18~2 --limit 3
```

The [retrieval guide](https://github.com/JunLin615/os-optics-lens/blob/main/docs/RETRIEVAL.md) covers
request files, ranking, evidence and pagination. See the
[contribution guide](https://github.com/JunLin615/os-optics-lens/blob/main/CONTRIBUTING.md)
to add a native Project. The engine evaluates the prescription, and the kit provides downstream design workflows.
[os-optics](https://github.com/JunLin615/os-optics) · [os-optics-kit](https://github.com/JunLin615/os-optics-kit)

Selected published lens patents from this corpus, evaluated with `os-optics`, are listed as
[verifiable optical patent benchmarks](https://os-optics.org/patents/). Each benchmark shows the 2D
cross-section, diffraction MTF tables and full surface prescription, with downloadable data. Agents and
scripts can discover the benchmarks and their data files through the machine-readable
[benchmark catalog](https://os-optics.org/patents/index.json).

Code and documentation use the [MIT License](https://github.com/JunLin615/os-optics-lens/blob/main/LICENSE).
Applicable third-party notices accompany the distribution.
