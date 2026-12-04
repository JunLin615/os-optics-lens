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

CI splits the selection across the shards in [`intake.yml`](.github/workflows/intake.yml), each with one process per runner CPU. The shard count is sized for a full sweep; a small selection needs fewer. The **Lens intake** check merges the shard reports. It fails when a shard reports an error, when a shard or the intake unit tests fail or do not finish, or when the merge refuses the set.

### Model and check aperture

When a source gives an f-number, use it to model the stop and clear apertures of the relevant native configuration. Account for pupil magnification and any surface that limits the admitted cone. Keep the printed number as a `SOURCE_STATED` `aperture.nominal_f_number`, with its convention and conditions when known.

For each new or revised Project with a nominal f-number, use the intake report's `paraxial_aperture.samples`. Copy one applicable sample's `data` object under its named aperture field in the matching configuration. Use the relevant native vacuum wavelength. The checker recomputes the value from the submitted Project and reports differences from nominal values when the comparison conditions are known. An unsupported path or an indeterminate conjugate reports `UNCONFIRMED`. Leave the numerical fact absent and describe the modeling limit in the PR.

The initial calculation covers forward, coaxial sequential imaging with centered circular clear apertures. It uses the admitted entrance pupil for an infinite object and the admitted marginal-ray angle at the native object conjugate for a finite object. Use the configured Gaussian waist as the finite object plane. See the [record format](docs/RECORD_FORMAT.md#axial-paraxial-aperture) for the field names and conditions.

### Size the evaluation source

`os-optics` launches pupil rays on rings out to about 1.18 times the Gaussian beam radius at the source plane (the waist radius when the waist is at the source). It launches none from a Gaussian whose far-field half angle exceeds 0.3 rad (`GAUSSIAN_HIGH_NA`). For an infinite object, give the collimated source a waist radius below the admitted entrance-pupil radius at its wavelength; 0.8 times that radius keeps every ring inside the pupil. For a finite object, keep the waist at the object plane, size it so its far-field half angle is 0.8 times the admitted object-side cone, and start the source a short distance downstream of the waist. If that angle would exceed 0.3 rad, the Gaussian source cannot represent the object cone; say so in the PR. Check that `os-optics results rays <run> --monitor image_plane` reports arriving pupil rays.

## Open a pull request

A single record or correction can come directly in a focused pull request. Describe the intended change. For a new collection, bulk import, or change to the record format or retrieval interface, first check the issue tracker and use the relevant issue to coordinate the scope.

The **Lens intake** check reports the result for routine data submissions and attaches the merged `lens-intake-report` JSON artifact. Each shard also attaches its own `lens-intake-shard-K` report. Maintainers review changes to the retrieval code, record contract or validation rules. A draft data PR can show a representative Project when a format or validation change is under discussion.

## Choose the checks

A change runs the checks that read what it changed and what uses it. A corpus-wide proof, such as the intake check of every record or a suite that searches the whole corpus, is for an input that can change corpus-wide behavior; a batch of records checks that batch. `rg -l NAME tests scripts` finds the tests and scripts that name a changed file, module or record. Commands run from the repository root.

| The change touches | Checks |
| --- | --- |
| Ordinary prose that runs nothing: Markdown text or comments with no command, query, install example or README link changed, outside the help pages and documented terms (below), and no change to what the record format, retrieval interface or validation rules require. Headings are prose | None. The implementing agent reviews its own text diff, and that completes the change: no approval, sign-off, owner reauthorization or CI result. Leave the README text between the `INDEX COUNTS` markers, and the markers, to the job that generates it on `main`. |
| A copyable command, query or install example, or a README link | The check that runs it. `PYTHONPATH=src:tests python -m unittest -v test_docs_examples` runs the `os-optics-lens` commands in `README.md`, `docs/RETRIEVAL.md` and `src/os_optics_lens/help/*.md` against an index built from the checkout and checks the fact keys they name. It skips synopsis lines, `index` commands and commands with `--index` or `--request`, and it checks that README links are absolute or anchors and that links into this repository name committed files. `test_query_unit` runs the single-query request in `docs/RETRIEVAL.md`. Run any other changed command as written, including an install command; **Installed wheel retrieval** checks the built wheel, not the documented command. |
| Help pages and documented terms | The CLI prints `src/os_optics_lens/help/*.md` by file name, so a page added, removed or renamed must match the topic list, and its text stays ASCII for the consoles that print it. A changed facet, error detail or band term named in a help page or in `docs/RECORD_FORMAT.md` must be one the code uses. `PYTHONPATH=src:tests python -m unittest -v test_cli -k help` checks the help pages and `test_build_foundation` the band terms. |
| One record or a batch of records under `records/` | The intake check of the changed records, which it selects from the diff, with proportionally few shards. The collection's own test module when it has one, such as `test_phone_modules`. The tests that name a changed record (`rg -l RECORD_ID tests`). The model-band check of the changed Projects: `test_model_band_coverage` checks that each Project's sources lie inside its model bands, which the intake check does not. A new collection, a license notice or a band or vocabulary term the index did not have can change corpus-wide behavior: it adds the strict load and index build of **Installed wheel retrieval**, which also requires the notices in the distribution. |
| The intake validator: `scripts/check_intake.py`, the `os-optics` release it pins (`ENGINE_VERSION`), the `src/os_optics_lens` modules it imports and the package data they read, such as `vocabulary.json`, or the dependencies in `pyproject.toml` | Every record: the intake check without `--base`, split with `--jobs` and `--shard`, and the intake unit tests (`test_contribution_check`). The same modules load and index the corpus, so a change to them also runs both retrieval suites, **Installed wheel retrieval** and the tests that import the changed module (`rg -l MODULE tests`). `__version__` in `src/os_optics_lens/__init__.py` cannot alter an intake result: a version bump needs no intake check, and it changes the index builder name and snapshot, which the retrieval suites and **Installed wheel retrieval** check. |
| Retrieval and index code: `query.py`, `evaluate.py`, `semantics.py`, `build.py`, `store.py`, `output.py` or `cli.py` | **Retrieval, index and CLI**, **Yutong retrieval acceptance**, **Installed wheel retrieval**, which searches, inspects and exports a Project from the installed package, the tests that import the changed module (`rg -l MODULE tests`), and `test_docs_examples` when the change can alter a documented command. The intake check selects no record for them. |
| Packaging: the build settings or metadata in `pyproject.toml`, `hatch_build.py`, `.gitignore`, `LICENSE`, `licenses/`, `acceptance/` or `scripts/verify_wheel.py` | **Installed wheel retrieval**. Both retrieval suites also read `acceptance/`, and **Yutong retrieval acceptance** reads `scripts/verify_wheel.py`. |
| Tests | The changed module and the modules that load it as a helper (`rg -l MODULE tests`). `test_build_foundation` provides the synthetic corpus and `test_yutong_acceptance` the reference evaluator to many others. |
| Workflows and other repository scripts | The workflow or script, and the test of a script that has one: `test_readme_counts` for `update_readme_counts.py`, `test_intake_review` for `verify_combined_intake.py`. A change to how `intake.yml` runs the check or which `os-optics` it installs checks every record. `release.yml` runs only for a published release or a manual build. |

**Use existing results.** A check that passed on the same tree, such as the pull request's CI run, is not repeated by hand. A failure the change cannot cause is rerun or filed as an issue, not fixed in that pull request.

**What a check asserts.** A blocking check covers what a program or reader relies on: record and Project validity, recomputed optical facts, hashes, license notices, retrieval results, executable examples and generated counts. Prose wording, section order, document history, retired names and copies of this package's own version need no test. Do not add approval records, checklists or tests of the wording of guidance.

**Job time.** When a CI job takes more than 15 minutes including setup, find where the time goes. Remove obsolete or duplicated work first, then narrow the job to the inputs it checks, then split it by measured cost. Keep a job that long only when one necessary, indivisible operation takes more than 15 minutes. This is a diagnostic, not a timeout or a gate.

**What CI runs today.** The workflows run more than the table asks for in places; a result the table does not ask for is not needed for the change.

- [`intake.yml`](.github/workflows/intake.yml) runs on every pull request and push to `main`: the intake unit tests, every shard and the **Lens intake** merge. A shard that the change selects no records for only loads the corpus.
- [`retrieval.yml`](.github/workflows/retrieval.yml) and [`wheel.yml`](.github/workflows/wheel.yml) run when a file in their `paths` lists changes, such as any file under `records/` (both) or `tests/` (`retrieval.yml`). Today they also run on a change of a few records, and several of their tests read every committed record. A failure there that the change caused is fixed in that pull request.
- Some tests find their input by a literal heading: `test_query_unit` takes the request under `### Single query` in `docs/RETRIEVAL.md`, and `test_cli` expects each help page to start with `# `. These are test details, not rules: a heading can change, and the test's lookup changes with it.
- [`readme-counts.yml`](.github/workflows/readme-counts.yml) refreshes the README counts on `main` with a bot commit. On a pull request it runs only for its own script, test or workflow.
- Workflows run `test_contribution_check`, `test_readme_counts` and the modules listed in `retrieval.yml`. Run the other test modules directly when the table names them.

## Check retrieval and packaging

Run these commands from the repository root with Python 3.13, the version used in CI.

**Retrieval, index and CLI** exercises field discovery, query evaluation, sampled-grid ranking, index creation and rebuild, and the source CLI. **Yutong retrieval acceptance** exercises the mirrorless fixture and its counterexamples, and checks retrieval outcomes against an independent evaluator on every indexed record. CI runs both suites in parallel; [Choose the checks](#choose-the-checks) says which changes need them.

```bash
PYTHONPATH=src:tests python -m unittest -v test_query_unit test_evaluate_unit test_build_foundation \
    test_build test_cli test_sampled_grid_ranking
PYTHONPATH=src:tests python -m unittest -v test_retrieval_yutong
```

**Installed wheel retrieval** builds the package, which loads the whole corpus strictly and builds its index, and checks the installed package. Use a fresh directory outside the checkout:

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
