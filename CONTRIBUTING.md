# Contributing

## Submit a native Project

For a single prescription, submit the editable `os-optics` Project and a small record with its identity and direct provenance. For example, a contributor named Example Lab could submit an original design as follows.

```text
records/example-lab/example-lab-doublet/
  project.json   Native Project with the geometry, materials and configurations needed to open it
  record.json    ID example-lab-doublet, revision 1, source Example Lab, attribution and redistribution terms
```

Include the Project path, the `os-optics` version used to check it and the hashes defined in the [record format](docs/RECORD_FORMAT.md#record-identity). For a library conversion, name the library, input and revision when available. For a direct transcription, name the publication and example. Include any required license notice. Optional classification can use the [optical search vocabulary](SEARCH_VOCABULARY.md).

**Lens takes search metrics from the committed Project and calculations on it.** Submit the Project without transcribing optical numbers into metadata. Leave unsupported metrics absent. If you include an optional Project analysis, give its configuration, units and calculation conditions. Comparisons with printed or upstream numbers are optional transcription evidence for the contribution discussion. A source match is not an admission requirement. Keep source files and source-specific conversion scripts outside this repository.

Run the same intake check as CI from the repository root. Stage or commit new files before comparing against a base branch. First install the `os-optics` release that `ENGINE_VERSION` in [`scripts/check_intake.py`](scripts/check_intake.py) names; the [intake workflow](.github/workflows/intake.yml) installs the same release. With any other version installed, the check stops and names the release to install.

```console
python scripts/check_intake.py --base origin/main --output intake-report.json
```

The check validates the collection's record, Project and evidence references, then opens each affected Project and checks all its native configurations. For supported single-lens configurations, the report contains EFL and BFL recomputed at the native vacuum wavelengths. For those configurations, the check verifies indexable `ENGINE_COMPUTED` EFL and BFL against its results. Leave unsupported metrics absent. Run without `--base` to check all Projects.

### Check scope, parallelism and shards

With `--base`, the check opens the Projects of records whose record directory, Project or evidence file changed. It checks every record when:

- there is no `--base`;
- `scripts/check_intake.py` or `.github/workflows/intake.yml` changed;
- `pyproject.toml` changed in anything other than the `[project]` keys `urls`, `classifiers`, `description`, `readme`, `keywords`, `authors`, `maintainers` and `version`. The check parses the base and head files with `tomllib`. A missing or unparsable file also checks every record;
- a file under `src/os_optics_lens/` changed that the check can load. Such a file is a module in the check's import closure, a data file directly in the package directory, or a data file in a package subdirectory that a closure module names in a string literal. The check computes the closure from the checked-out code each time it runs.

The report's `selection.full_sweep` gives the reason, or `null` when only changed records were selected. A change confined to retrieval code, such as `query.py`, `evaluate.py`, `cli.py` or `help/`, checks only the records that the rest of the change selects.

`--jobs N` checks the selected records in N processes. `--jobs 0` uses one process per CPU. The report is byte-identical to a serial run.

`--shard K/N` checks shard K of N. Shard K takes the selected records at positions K, K+N, K+2N and so on in record-ID order. The shards are disjoint, together cover the selection, and differ in size by at most one record. Shard 1 also reports the corpus-level findings from corpus loading and the record layout check. A `DUPLICATE_PROJECT` finding appears in the shard that checks its record. `--merge` combines the reports of shards 1 to N into the report of the unsharded run. It refuses a missing or repeated shard and shards that disagree on the corpus or the selection.

```console
python scripts/check_intake.py --base origin/main --shard 1/2 --jobs 0 --output shard-1.json
python scripts/check_intake.py --base origin/main --shard 2/2 --jobs 0 --output shard-2.json
python scripts/check_intake.py --merge shard-1.json shard-2.json --output intake-report.json
```

CI runs 12 shards in parallel, each with one process per runner CPU. A shard with no selected records only loads the corpus. The **Lens intake** check merges the shard reports. It fails when a shard reports an error, when a shard or the intake unit tests fail or do not finish, or when the merge refuses the set.

### Model and check aperture

When a source gives an f-number, use it to model the stop and clear apertures of the relevant native configuration. Account for pupil magnification and any surface that limits the admitted cone. Keep the printed number as a `SOURCE_STATED` `aperture.nominal_f_number`, with its convention and conditions when known.

For each new or revised Project with a nominal f-number, use the intake report's `paraxial_aperture.samples`. Copy one applicable sample's `data` object under its named aperture field in the matching configuration. Use the relevant native vacuum wavelength. The checker recomputes the value from the submitted Project and reports differences from nominal values when the comparison conditions are known. An unsupported path or an indeterminate conjugate reports `UNCONFIRMED`. Leave the numerical fact absent and describe the modeling limit in the PR.

The initial calculation covers forward, coaxial sequential imaging with centered circular clear apertures. It uses the admitted entrance pupil for an infinite object and the admitted marginal-ray angle at the native object conjugate for a finite object. Use the configured Gaussian waist as the finite object plane. See the [record format](docs/RECORD_FORMAT.md#axial-paraxial-aperture) for the field names and conditions.

### Size the evaluation source

`os-optics` launches pupil rays on rings out to about 1.18 times the Gaussian beam radius at the source plane (the waist radius when the waist is at the source). It launches none from a Gaussian whose far-field half angle exceeds 0.3 rad (`GAUSSIAN_HIGH_NA`). For an infinite object, give the collimated source a waist radius below the admitted entrance-pupil radius at its wavelength; 0.8 times that radius keeps every ring inside the pupil. For a finite object, keep the waist at the object plane, size it so its far-field half angle is 0.8 times the admitted object-side cone, and start the source a short distance downstream of the waist. If that angle would exceed 0.3 rad, the Gaussian source cannot represent the object cone; say so in the PR. Check that `os-optics results rays <run> --monitor image_plane` reports arriving pupil rays.

## Open a pull request

A single record or correction can come directly in a focused pull request. Describe the intended change. For a new collection, bulk import, or change to the record format or retrieval interface, first check the issue tracker and use the relevant issue to coordinate the scope.

The **Lens intake** check reports the result for routine data submissions and attaches the merged `lens-intake-report` JSON artifact. Each shard also attaches its own `lens-intake-shard-K` report. Maintainers review changes to the retrieval code, record contract or validation rules. A draft data PR can show a representative Project when a format or validation change is under discussion.

## Check retrieval and packaging

Run these commands from the repository root with Python 3.13, the version used in CI.

**Retrieval, index and CLI** exercises field discovery, query evaluation, sampled-grid ranking, index creation and rebuild, and the source CLI. **Yutong retrieval acceptance** exercises the mirrorless fixture and its counterexamples, and checks retrieval outcomes against an independent evaluator. CI runs both suites in parallel for changes to the retrieval code, tests, corpus, acceptance fixtures, the wheel verifier, the band terms in `docs/RECORD_FORMAT.md` or the query example in `docs/RETRIEVAL.md`.

```bash
PYTHONPATH=src:tests python -m unittest -v test_query_unit test_evaluate_unit test_build_foundation \
    test_build test_cli test_sampled_grid_ranking
PYTHONPATH=src:tests python -m unittest -v test_retrieval_yutong
```

**Installed wheel retrieval** builds the package when the build configuration, packaged code, data, licenses, README or wheel verifier changes. Use a fresh directory outside the checkout:

```bash
scratch=$(mktemp -d)
python -m pip wheel --no-deps . --wheel-dir "$scratch/dist"
python scripts/verify_wheel.py "$scratch"/dist/*.whl --scratch "$scratch" --pretty
```

The verifier installs the wheel into a clean environment offline, runs the bundled search fixture, exports its native Project and compares its SHA-256 with the record. It also rebuilds the index from the installed corpus and checks the snapshot ID. The workflow attaches the JSON results as `lens-wheel-report`.

On Windows with long paths disabled, use a short, writable `--scratch` path such as `C:\lens`. The verifier creates a virtual environment under this directory. A deep scratch path can push the installed corpus paths past the Windows length limit and cause the index rebuild to fail after installation.

## Documentation follows the source

- The README, the guides in `docs/` and the packaged help describe the source on `main`. A feature PR writes their final text once, in that PR, in every language version a document has.
- Do not write release status such as "unpublished", "last published", "release candidate" or "not yet on PyPI", do not copy this package's own version into install commands, and do not add placeholder links whose only purpose is a later release update. A feature that needs another repository's unpublished `main` links that repository's source and gives the source-install instruction it needs.
- Real version constraints live in `pyproject.toml`, the release workflow and the intake check's engine pin (`ENGINE_VERSION` and the intake workflow). The wheel verifier and the tests check the index snapshot ID and the record and Project hashes.
- `main` carries ongoing development: an accepted feature and its final documentation can merge before the next PyPI release.
- A release publishes a selected version whose compatibility was settled during development. Publishing the GitHub Release runs the [release workflow](.github/workflows/release.yml): its tag-version and on-main guards, distribution checks and wheel verification are the release checks, and its run records the evidence. Confirm that the run and the PyPI upload succeeded; a release does not repeat local integration tests or readiness reviews. The GitHub Release carries the release notes, and a release needs no wording-only follow-up PR.
- Delete a stale version number in documentation rather than updating it. A link that points at the wrong feature, or an example that does not run, is a defect worth an issue. Intake records that name the engine and catalog used for a batch are history and keep their versions.

## Prepare a collection or batch

- Propose a collection identity, identify its maintainers and pin the source revision or edition where possible. Describe how source record IDs map to contributed records and how future updates can be tracked.
- In the PR or series issue, summarize the inputs, submitted records and any deferrals or failures. Split large submissions into independently checkable batches.
- Review existing records for duplicates. Keep the positions of one design in the same Project when native configurations can represent them. Retain distinct prescriptions where their optical parameters or structure make them useful, and group related designs by family.

Project code and documentation use the [MIT License](LICENSE). Imported records retain their applicable attribution and license or permission.
