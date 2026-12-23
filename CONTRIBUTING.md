# Contributing

## Submit a native Project

Submit an editable `os-optics` Project, a compact optical record and one original-source entry.
Assign a new, unused ID of the form `lens-<12 lowercase hexadecimal digits>` and keep it through
future revisions. Use the first two digits as the storage shard. The shard has no design meaning.
For example, the files for the 18 mm camera record are:

```text
records/6d/lens-6d2d03b5ab3c/record.json
records/6d/lens-6d2d03b5ab3c/project.json
maintenance/provenance/6d/lens-6d2d03b5ab3c.json
```

Give the record an optical title, such as `Distagon 60 mm f/5.6`. If the optical form is unknown,
use the established design type and physical properties. Give a related family a neutral
`fam-<12 lowercase hexadecimal digits>` ID. Keep manufacturer names, publication IDs and intake
labels out of titles, family names, configuration labels, paths, evidence sections and Project
descriptions. Preserve native geometry, material definitions, configuration links and units.

Include the Project path, the engine version used to check it and the [record and Project hashes](docs/RECORD_FORMAT.md#record-identity).
Classify by [optical facets](SEARCH_VOCABULARY.md) only where evidence supports a term. Use optical
values established by the committed Project. Give analyses their applicable configuration, units
and calculation conditions. Leave unsupported quantities absent. Keep preparation notes, raw
inputs and conversion scripts outside the corpus.

### Identify the original source

Every record must have exactly one of the four types below. The same validation applies to existing
and new records. The maintenance entry's `reference` identifies the creator or original publication. Add `locator` when needed to distinguish examples or locate a prescription within it.

| `type` | `reference` | Example of a useful `locator` |
| --- | --- | --- |
| `self_built` | Creator of the submitted original design | A named design variant, if applicable |
| `patent` | Published patent number with its issuing authority | Embodiment and prescription table |
| `paper` | An identifying paper citation, including a thesis or dissertation. Give a DOI, repository handle or other persistent reference when available | Page, table, figure or supplementary example |
| `textbook` | An identifying book citation with edition where applicable | Chapter, page or example |

Every entry requires only `type` and `reference`. Include a `locator` when available. A patent
entry may also carry the verified `title` and `assignee` as nonempty strings, and
`publication_date` and `priority_date` as calendar dates in `YYYY-MM-DD` form. These details
are optional, apply only to patents and are available through deliberate, detailed lookup. Exclude intermediate libraries,
repositories, mirrors, download URLs and converters. Keep applicable attribution and license notices
in the distribution. A patent, paper or textbook citation may accompany a candidate as a compact
`original_reference`. Keep the citation out of the optical title and never prompt an agent to investigate
a source. A maintainer checking a specific citation can deliberately request
`inspect ID --provenance`.

For a derived prescription, cite the original work and use the locator to describe its role.
Say that the publication gives the modeled prescription only when the published values establish that correspondence.

Run the same intake check as CI from the repository root. Stage or commit new files before comparing against a base branch. The check runs on the latest `main` of [os-optics](https://github.com/JunLin615/os-optics), not a PyPI release: `ENGINE_REPOSITORY` and `ENGINE_REF` in [`scripts/check_intake.py`](scripts/check_intake.py) name it, and the engine and this corpus are locked to each other only at a joint release. First install a Git build of that branch. The [intake workflow](.github/workflows/intake.yml) resolves the branch to one commit when it plans a run and installs that commit in every job. With a package-index release, a local directory build or no engine installed, the check stops and prints the install command. The report names the engine version and commit it checked with (`engine_version`, `engine_commit`).

```console
python -m pip install "os-optics @ git+https://github.com/JunLin615/os-optics@main"
python scripts/check_intake.py --base origin/main --output intake-report.json
```

The check validates record, Project, evidence and original-source references, then opens each affected Project and checks all its native configurations. It reports `SOURCE_OUTSIDE_MODEL_BAND` for a source line, of the Project or of a configuration's source models, outside the `valid_band_nm` of an optical model the Project declares; a band whose bounds are equal admits the engine's single-wavelength tolerance. It reports `SOURCE_AIR_LINE` for a source line set to the air F, d or C value (486.1327, 587.5618 or 656.2725 nm), because the engine reads source wavelengths as vacuum wavelengths. For supported single-lens configurations, the report contains EFL and BFL recomputed at the native vacuum wavelengths. For those configurations, the check verifies indexable `ENGINE_COMPUTED` EFL and BFL against its results. Leave unsupported metrics absent. Run without `--base` to check all Projects.

### Check scope, parallelism and shards

With `--base`, the check opens the Projects of records whose record directory, Project or evidence file changed. It checks every record when:

- there is no `--base`;
- `scripts/check_intake.py` or `.github/workflows/intake.yml` changed;
- `pyproject.toml` changed in anything other than the `[project]` keys `urls`, `classifiers`, `description`, `readme`, `keywords`, `authors`, `maintainers` and `version`. The check parses the base and head files with `tomllib`. A missing or unparsable file also checks every record;
- a file under `src/os_optics_lens/` changed that the check can load. Such a file is a module in the check's import closure, a data file directly in the package directory, or a data file in a package subdirectory that a closure module names in a string literal. The check computes the closure from the checked-out code each time it runs. A change to `src/os_optics_lens/__init__.py` that changes only the string assigned to `__version__` does not count; the check compares the base and head modules with `ast`.

The report's `selection.full_sweep` gives the reason, or `null` when only changed records were selected. A change confined to retrieval code, such as `query.py`, `evaluate.py`, `cli.py` or `help/`, checks only the records that the rest of the change selects.

`--jobs N` checks the selected records in N processes. `--jobs 0` uses one process per CPU. The report is byte-identical to a serial run.

`--shard K/N` checks shard K of N. Shard K takes the selected records at positions K, K+N, K+2N and so on in record-ID order. The shards are disjoint, together cover the selection, and differ in size by at most one record. Shard 1 also reports the corpus-level findings from corpus loading and the record layout check. A `DUPLICATE_PROJECT` finding appears in the shard that checks its record. `--merge` combines the reports of shards 1 to N into the report of the unsharded run. It refuses a missing or repeated shard and shards that disagree on the corpus or the selection.

```console
python scripts/check_intake.py --base origin/main --shard 1/2 --jobs 0 --output shard-1.json
python scripts/check_intake.py --base origin/main --shard 2/2 --jobs 0 --output shard-2.json
python scripts/check_intake.py --merge shard-1.json shard-2.json --output intake-report.json
```

`--plan` prints the jobs CI would start for the selection instead of checking. With `--output`, it writes the plan as JSON. The plan gives the comparison `base`, the `full_sweep` reason, the corpus size (`corpus_records`), the selected `records`, `corpus_check`, `records_per_shard`, the shard count (`shards`) and its `matrix`, and whether the intake unit tests run (`unit`, with `unit_reason`).

```console
python scripts/check_intake.py --base origin/main --plan
```

In [`intake.yml`](.github/workflows/intake.yml), the **Lens intake plan** job runs `--plan` once and attaches the plan as the `lens-intake-plan` artifact. Its base is the first parent of the checked-out commit: `main` in GitHub's test merge of the pull request or, after a merge, `main` before GitHub's merge commit. For a squash or rebase merge the base is the `before` commit of GitHub's repository activity record (`pr_merge` or `merge_queue_merge`) that landed it. When there is no such record, for example for a pull request that a direct push merged, the plan checks every record. Run a full sweep locally without `--base`.

Each shard takes up to 240 selected records (`RECORDS_PER_SHARD`): the plan sizes the matrix at one shard per 240 selected records or part of them. At about 0.8 s per record (median) and 1.5 s (worst) measured with one process per runner CPU, a full shard job takes about 6 minutes including setup. With no selected record, no shard runs unless the plan sets `corpus_check`: no base, a full sweep, a change to a corpus input, to `LICENSE` or `.gitattributes`, or to another file that a record names. Shard 1 then runs alone to report the corpus-level findings. The **Lens intake shard K/N** jobs check one shard each with one process per runner CPU.

The plan selects **Lens intake unit tests** (`test_contribution_check`) when there is no base, in a full sweep, or when `scripts/check_intake.py`, `.github/workflows/intake.yml`, `tests/test_contribution_check.py`, `tests/test_build_foundation.py`, the acceptance fixture that `test_build_foundation` reads on import, or a `.py` module under `src/os_optics_lens/` changed, other than a `__version__`-only change to `__init__.py`.

The **Lens intake** check merges the shard reports when shards ran. It fails when a shard reports an error, when the plan, a selected job or the merge fails or does not finish, or when the merge refuses the set. When the plan selects no job, it succeeds after the plan alone: a prose-only change runs only the plan and this check.

The [modeling guide](docs/MODELING_PRACTICES.md) covers conjugates, material laws, apertures and field checks.

### Model and check aperture

When a source gives an f-number, use it to model the stop and clear apertures of the relevant native configuration. Account for pupil magnification and any surface that limits the admitted cone. Keep the printed number as a `SOURCE_STATED` `aperture.nominal_f_number`, with its convention and conditions when known.

For each new or revised Project with a nominal f-number, use the intake report's `paraxial_aperture.samples`. Copy one applicable sample's `data` object under its named aperture field in the matching configuration. Use the relevant native vacuum wavelength. The checker recomputes the value from the submitted Project and reports differences from nominal values when the comparison conditions are known. An unsupported path or an indeterminate conjugate reports `UNCONFIRMED`. Leave the numerical fact absent and describe the modeling limit in the PR.

The initial calculation covers forward, coaxial sequential imaging with centered circular clear apertures. It uses the admitted entrance pupil for an infinite object and the admitted marginal-ray angle at the native object conjugate for a finite object. Use the configured Gaussian waist as the finite object plane. See the [record format](docs/RECORD_FORMAT.md#axial-paraxial-aperture) for the field names and conditions.

### Size the evaluation source

`os-optics` launches pupil rays on rings out to about 1.18 times the Gaussian beam radius at the source plane (the waist radius when the waist is at the source). It launches none from a Gaussian whose far-field half angle exceeds 0.3 rad (`GAUSSIAN_HIGH_NA`). For an infinite object, give the collimated source a waist radius below the admitted entrance-pupil radius at its wavelength; 0.8 times that radius keeps every ring inside the pupil. Count a stop plate whose outline ends at its opening: the intake check's admitted pupil leaves out such a plate, but the engine does not follow a pupil ray that passes outside it. For a finite object, keep the waist at the object plane, size it so its far-field half angle is 0.8 times the admitted object-side cone, and start the source a short distance downstream of the waist. If that angle would exceed 0.3 rad, the Gaussian source cannot represent the object cone; say so in the PR. Check that `os-optics results rays <run> --monitor image_plane` reports arriving pupil rays.

### Compare with source values

Comparing Project values with the numbers a source prints is optional transcription evidence for the pull request. It does not gate intake. A record whose Project values differ from the printed ones is still submittable. The intake check accepts any string or `null` for `validation.paraxial` and lists `nominal_comparisons` in its report without a finding. The index and retrieval omit both.

When you compare first-order lengths, use this rule unless the pull request states another one:

```text
|Project value - source value| <= max(1e-5 mm + 1e-4 * scale, half a unit in the last digit the source printed)
scale = |EFL|               for the effective focal length
scale = max(|BFL|, |EFL|)   for the back focal length
```

For a dimensionless value such as an f-number, use the source value's magnitude as the scale and drop the 1e-5 mm term. A batch may use a wider rule when a known cause moves the values, such as catalog-glass substitution or a different wavelength or medium convention. State that rule and its cause in the pull request and apply it to the whole batch.

For each compared quantity, report the printed source value, the Project value, the absolute difference, the tolerance and which term set it. When the difference exceeds the tolerance, give its cause when known. Correct a transcription error that the comparison reveals. Do not widen the tolerance or adjust the Project to make a comparison pass. A difference beyond the tolerance is a finding for review, not a failure.

## Open a pull request

A single record or correction can come directly in a focused pull request. Describe the intended change. For a bulk addition or a change to the record format or retrieval interface, first check the issue tracker and use the relevant issue to coordinate the scope.

The **Lens intake** check reports the result for routine data submissions. Every run attaches the `lens-intake-plan` JSON artifact. When shards run, each attaches its `lens-intake-shard-K` report and **Lens intake** attaches the merged `lens-intake-report`. Maintainers review changes to the retrieval code, record contract or validation rules. A draft data PR can show a representative Project when a format or validation change is under discussion.

## Choose the checks

A change runs the checks that read what it changed and what uses it. A corpus-wide proof, such as the intake check of every record or a suite that searches the whole corpus, is for an input that can change corpus-wide behavior; a batch of records checks that batch. `rg -l NAME tests scripts` finds the tests and scripts that name a changed file, module or record. Commands run from the repository root.

| The change touches | Checks |
| --- | --- |
| Ordinary prose that runs nothing: Markdown text or comments with no command, query, install example or README link changed, outside the help pages and documented terms (below), and no change to what the record format, retrieval interface or validation rules require. Headings are prose | None. The implementing agent reviews its own text diff, and that completes the change: no approval, sign-off, owner reauthorization or CI result. Leave the README text between the `INDEX COUNTS` markers, and the markers, to the job that generates it on `main`. |
| A copyable command, query or install example, or a README link | The check that runs it. `PYTHONPATH=src:tests python -m unittest -v test_docs_examples` runs the `os-optics-lens` commands in `README.md`, `docs/RETRIEVAL.md` and `src/os_optics_lens/help/*.md` against an index built from the checkout and checks the fact keys they name. It skips synopsis lines, `index` commands and commands with `--index` or `--request`, and it checks that README links are absolute or anchors and that links into this repository name committed files. `test_query_unit` runs the single-query request in `docs/RETRIEVAL.md`. Run any other changed command as written, including an install command; **Installed wheel retrieval** checks the built wheel, not the documented command. |
| Help pages and documented terms | The CLI prints `src/os_optics_lens/help/*.md` by file name, so a page added, removed or renamed must match the topic list, and its text stays ASCII for the consoles that print it. A changed facet, error detail or band term named in a help page or in `docs/RECORD_FORMAT.md` must be one the code uses. `PYTHONPATH=src:tests python -m unittest -v test_cli -k help` checks the help pages and `test_build_foundation` the band terms. |
| One or more prescriptions, supporting evidence or original-source entries | Run intake on the affected records, which also checks each Project's source wavelengths against its model bands, and the optical regression tests that read them: the modules that read the record's collection, its intake manifest, through `corpus_samples`, and the modules that name the record ID. `git diff --name-only origin/main | python scripts/select_record_tests.py` prints them, apart from the modules the retrieval suites and Lens intake run. A new vocabulary term, notice or change to shared validation rules also requires strict indexing and verification of the installed wheel. |
| The intake validator: `scripts/check_intake.py`, the `os-optics` source it follows (`ENGINE_REPOSITORY`, `ENGINE_REF`), the `src/os_optics_lens` modules it imports and the package data they read, such as `vocabulary.json`, or the dependencies in `pyproject.toml` | Every record: the intake check without `--base`, split with `--jobs` and `--shard`, and the intake unit tests (`test_contribution_check`). The same modules load and index the corpus, so a change to them also runs **Retrieval suites**, **Installed wheel retrieval** and the tests that import the changed module (`rg -l MODULE tests`). The retrieval suites do not install the package, so a dependency change alone does not run them. A change to `ENGINE_REPOSITORY` or `ENGINE_REF` also runs the regression modules that use the engine on the new source: those that import `os_optics` or run its command through `OS_OPTICS_BIN`, apart from `test_contribution_check`. `__version__` in `src/os_optics_lens/__init__.py` cannot alter an intake result: a version bump needs no intake check, and it changes the index builder name and snapshot, which the retrieval suites and **Installed wheel retrieval** check. |
| Retrieval and index code: `query.py`, `evaluate.py`, `semantics.py`, `build.py`, `store.py`, `output.py` or `cli.py` | **Retrieval suites**, **Installed wheel retrieval**, which searches, inspects and exports a Project from the installed package, the tests that import the changed module (`rg -l MODULE tests`), and `test_docs_examples` when the change can alter a documented command. The intake check selects no record for them. |
| Packaging: the build settings or metadata in `pyproject.toml`, `hatch_build.py`, `.gitignore`, `LICENSE`, `licenses/`, `acceptance/` or `scripts/verify_wheel.py` | **Installed wheel retrieval**. **Retrieval suites** also reads `acceptance/` and `scripts/verify_wheel.py`. |
| Tests | The changed module and the modules that load it as a helper (`rg -l MODULE tests`). `test_build_foundation` provides the synthetic corpus and the optical acceptance cases provide the reference evaluator to many others. |
| Workflows and other repository scripts | The workflow or script, and the test of a script that has one: `test_readme_counts` for `update_readme_counts.py`, `test_select_record_tests` for `select_record_tests.py`, `test_ci_selection` for `run_test_modules.py`, `landing_proof.py` and the trigger, plan and result of `retrieval.yml`, the corresponding unit tests for intake and wheel verification. A change to how `intake.yml` runs the check or which `os-optics` it installs checks every record. `readme-counts-merged.yml` and `readme-counts-publish.yml` run only after a merge, so a change to them first runs after it merges. `release.yml` runs only for a published release or a manual build. |

**Use existing results.** A check that passed on the same tree, such as the pull request's CI run, is not repeated by hand. A failure the change cannot cause is rerun or filed as an issue, not fixed in that pull request.

**What a check asserts.** A blocking check covers what a program or reader relies on: record and Project validity, recomputed optical facts, hashes, license notices, retrieval results, executable examples and generated counts. Pure prose, document ordering and historical wording do not need tests. Changes to runnable examples, default output fields, original-source admission and routine retrieval guidance are interface changes and require behavioral tests. Do not add approval records, checklists or tests of the wording of guidance.

**Job time.** When a CI job takes more than 15 minutes including setup, find where the time goes. Remove obsolete or duplicated work first, then narrow the job to the inputs it checks, then split it by measured cost. Keep a job that long only when one necessary, indivisible operation takes more than 15 minutes. This is a diagnostic, not a timeout or a gate.

**What CI runs today.** The workflows run more than the table asks for in places; a result the table does not ask for is not needed for the change.

- The workflows run for a pull request into `main` when it is opened, updated or reopened, and once more after it merges, on the merged commit; `retrieval.yml`, `wheel.yml` and the README count workflows run only when the pull request changed a file in their `paths` lists. `readme-counts.yml` runs only before the merge; `readme-counts-merged.yml` runs only after it. No schedule, manual run or push starts them, whether to a topic branch or directly to `main`. [`release.yml`](.github/workflows/release.yml) runs only for a published release or a manual release build.
- A new commit on a pull request cancels the unfinished intake, retrieval and wheel runs of the previous one. A run after a merge is never cancelled.
- After a merge, **Lens intake**, the regression modules and **Installed wheel retrieval** always run again on the merged commit, intake and the modules with the `os-optics` commit of that time; the wheel build takes its build backend from the package index, and the wheel check re-verifies that the bundled index matches the corpus. **Retrieval suites** reads only the committed tree and the Python interpreter. Each run of it records, right after its checkout, the tree it checked out and its Python version as a `Lens tested tree` annotation. After a merge it is not repeated when `scripts/landing_proof.py` finds a successful pull request run of the same head in which **Retrieval suites** passed and recorded exactly the landed tree and the Python version that the job would use now. This compares what was tested with what landed, for a merge, squash or rebase landing alike. In every other case, such as `main` having moved, a new Python release, a run from before the job recorded its tree, or an API error, it runs again. A run from a fork counts too: whatever the pull request changed in the workflow or the tests is part of the tree that merged, so a repeat would run the same files.
- [`intake.yml`](.github/workflows/intake.yml) runs on every pull request and merge into `main`. Its plan selects the shards and the unit tests, as [above](#check-scope-parallelism-and-shards); a prose-only change runs only the plan and the **Lens intake** result.
- [`retrieval.yml`](.github/workflows/retrieval.yml) runs for every changed path except those its plan maps to no job (other Markdown prose, `docs/` apart from the two guides it reads, the other workflows, `hatch_build.py`, `.gitignore` and `scripts/update_readme_counts.py`), so a path the plan does not know starts it and runs every job. `test_ci_selection` keeps that `paths` list and the plan in step. The **Lens retrieval** job is its stable result: it fails when the plan failed or when a job the plan selected was skipped, cancelled or failed. Its plan job maps each changed path to jobs with a fixed table:
  - **Retrieval suites** tests the index build from the committed corpus, the query layer (search, compare, inspect, project export, pagination, output budgets), evaluation, ranking and the CLI with its help pages, searches the whole corpus for the optical reference cases and runs the documented examples. It runs for a change to the package code or data (help pages are below), `records/`, maintenance data, `licenses/`, `LICENSE`, `acceptance/`, `scripts/verify_wheel.py`, its own test modules or another file under `tests/` that is not a test module.
  - **Documented examples** runs `test_docs_examples` without the suites when a fenced block of `README.md`, `docs/RETRIEVAL.md` or a help page, a README link, `test_docs_examples` or `pyproject.toml` changed, or a file README.md links to was deleted or renamed. Each repository file README.md links to is in the `paths` list, and `test_docs_examples` checks that it stays there. It also runs the `docs/RETRIEVAL.md` single-query test when that guide's fenced blocks changed, `test_cli -k help` for any help-page change and `test_build_foundation` when the backticked terms of `docs/RECORD_FORMAT.md` changed.
  - **Regression modules** runs other directly edited test modules and the modules that import an edited or deleted one. A change to `tests/corpus_samples.py` or a JSON file under `maintenance/manifests/` also selects the optical modules that use the shared samples. A changed record directory or original-source entry selects the modules that `scripts/select_record_tests.py` prints for it: those that read the record's collection or name its ID. A module whose collection numbers the script cannot read from its source runs for every record change.
  - Edits to the retrieval workflow, `scripts/run_test_modules.py`, the corpus schema (`corpus.py`) or the index builder (`build.py`), a path the table does not know and an unavailable comparison base run **Retrieval suites** and every regression module. Lens intake owns `test_contribution_check` and runs it when the intake plan selects it.
  - The plan resolves the `os-optics` commit once; **Regression modules** installs that commit. Both test jobs run their modules side by side with `scripts/run_test_modules.py`, one process per module, and fail when any module fails.
  - Other Markdown prose selects no job.
- [`wheel.yml`](.github/workflows/wheel.yml) runs when a file in its `paths` list changes, such as any file under `records/`.
- A record change still runs **Retrieval suites** and **Installed wheel retrieval**, which read every committed record. A failure there that the change caused is fixed in that pull request.
- [`readme-counts.yml`](.github/workflows/readme-counts.yml) runs on a pull request that changes `README.md`, its script, test or workflow: it runs the script's test and the update, which fails unless `README.md` has exactly one ordered pair of count markers.
- The README counts on `main` are refreshed after a merged pull request, including one from a fork, that changes corpus or maintenance inputs, `licenses/`, `LICENSE`, the package modules or data the index build reads, `README.md`, the script or either refresh workflow. [`readme-counts-merged.yml`](.github/workflows/readme-counts-merged.yml) records the merge with no token permissions and no checkout. When it completes, [`readme-counts-publish.yml`](.github/workflows/readme-counts-publish.yml) runs from `main`, confirms with GitHub that a pull request with that head merged into `main`, runs the update on `main` and pushes any changed counts as a bot commit. The bot commit starts no workflow. A direct push to `main` does not refresh the counts; the next such merge does.
- Workflows run `test_readme_counts`, the modules listed in `retrieval.yml` (`test_docs_examples` when its plan selects it) and, when the intake plan selects it, `test_contribution_check`. Run the other test modules directly when the table names them.

## CI policy and budget

These targets guide the design of the workflows. They are not timeouts or checks, and they are no reason to lower coverage.

| Change | Feedback target | Runner time per revision |
| --- | --- | --- |
| Documentation only | 2 minutes | As little as the intake plan and result need |
| Ordinary: a batch of records, retrieval code, tests | Median 5 minutes, 90th percentile 10 minutes | At most 10 runner minutes at the median (initial target) |
| Broad: the intake validator, its engine source or workflow, the corpus schema, the index builder, the retrieval workflow | May exceed both | Record the reason and the actual cost in the pull request |

**What runs when.** [Choose the checks](#choose-the-checks) lists the jobs for each changed path.

| Stage | What runs |
| --- | --- |
| Documentation | The intake plan and result. The documented examples when a command, request, README link or documented term changed. |
| Ordinary pull request | Intake of the changed records, the retrieval suites when code or data they read changed, the regression modules for the change, and the installed wheel when its content changed. |
| Broad change, unknown path or missing comparison base | Every record, or the retrieval suites with every regression module, or both, depending on the path. |
| Landing on `main` | Intake and the regression modules on the merged commit and the current `os-optics`. The wheel check. The retrieval suites, unless a pull request run of the same head recorded that it passed them on the landed tree with the same Python. The README counts. |
| Scheduled or manual | Nothing. |
| Release | [`release.yml`](.github/workflows/release.yml): the distribution checks and the wheel verification. |

**New or changed CI.** State in the pull request what the job catches, what triggers it, how often it runs, its runner minutes and what it replaces. Remove duplicated work before adding a shard or a job. Small checks share one job's checkout and setup. A path that no rule covers runs the broad set until it has one.

**Exceptions.** A selected job that is skipped, cancelled or failed is not a pass. When a job is cancelled or fails for a reason outside the change, rerun it; do not merge without its result.

**Measurement.** Use the existing Actions records; do not add CI to measure CI.

- Feedback time runs from the creation of the first workflow run for a revision to the end of its last job, queues included. Report the median and the nearest-rank 90th percentile of revisions that passed on the first attempt.
- Runner minutes are the sum of the job durations of `intake.yml`, `retrieval.yml` and `wheel.yml` for one revision.
- Keep documentation, ordinary, broad and release changes apart. Report the total per merged pull request, with superseded revisions, reruns and the landing, separately.

**Drift.** Review the cost at a release, or when the ordinary 90th percentile exceeds its target two weeks in a row. Look at the slowest steps, repeated work and regressions that reached `main`. Then tune the selection, or restore a check that would have caught the regression, and record any exception here. `SLOWEST_FIRST` in `scripts/run_test_modules.py` holds the order in which the long modules start; update it when their durations change.

**Local runs.** A green CI run on the same tree is not repeated by hand. A local pass does not replace a hosted job that the plan selected. Do not wait for jobs that the plan did not select.

## Check retrieval and packaging

Run these commands from the repository root with Python 3.13, the version used in CI.

**Retrieval suites** exercises field discovery, query evaluation, sampled-grid ranking, index creation and rebuild, the source CLI and the documented examples. Its acceptance module, `test_retrieval_mirrorless`, exercises the mirrorless fixture and its counterexamples, and checks retrieval outcomes against an independent evaluator on every indexed record. [Choose the checks](#choose-the-checks) says which changes need them. This runs the modules side by side, one process per CPU, as CI does; `--jobs N` limits the processes, and `python -m unittest -v MODULE` runs one module.

```bash
PYTHONPATH=src:tests python scripts/run_test_modules.py test_retrieval_mirrorless test_cli test_query_unit \
    test_build test_docs_examples test_build_foundation test_evaluate_unit test_sampled_grid_ranking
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
- Real version constraints live in `pyproject.toml` and the release workflow. The intake check's engine source (`ENGINE_REPOSITORY` and `ENGINE_REF`, which every workflow that installs the engine reads) follows the engine's `main` between joint releases. The wheel verifier and the tests check the index snapshot ID and the record and Project hashes.
- `main` carries ongoing development: an accepted feature and its final documentation can merge before the next PyPI release.
- A release publishes a selected version whose compatibility was settled during development. Publishing the GitHub Release runs the [release workflow](.github/workflows/release.yml): its tag-version and on-main guards, distribution checks and wheel verification are the release checks, and its run records the evidence. Confirm that the run and the PyPI upload succeeded; a release does not repeat local integration tests or readiness reviews. The GitHub Release carries the release notes, and a release needs no wording-only follow-up PR.
- Delete a stale version number in documentation rather than updating it. A link that points at the wrong feature, or an example that does not run, is a defect worth an issue. Record the engine and catalog actually used for a native Project.

## Submit several related designs

Check for duplicates. Keep positions of one design in the same Project when native configurations
can represent them. Give independently useful variants their own records and a shared family ID
where supported. Describe the optical scope and the checks run in the pull request. Each
prescription follows the same file layout and original-source standard.

Code and documentation use the [MIT License](LICENSE). Required redistribution notices accompany the package.
