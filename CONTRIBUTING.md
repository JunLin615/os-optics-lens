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

The check validates record, Project, evidence and original-source references, then opens each affected Project and checks all its native configurations. It reports `SOURCE_OUTSIDE_MODEL_BAND` for a source line outside the `valid_band_nm` of an optical model the Project declares, in each source state the engine runs: the Project's own sources when it has no configurations, and otherwise each configuration's, with its source models in place of the Project's. A band whose bounds are equal admits the engine's tolerance from `numerical_settings.design_point` of that source state, with a configuration's own values in place of the Project's where it states them: `multi_order_retarder_rel` for a multi-order retarder and `single_wavelength_rel` for any other declared model, or an exact match for a value the engine refuses. The check reads every declared band, whether or not the light reaches its model, and the engine's run stays authoritative. It warns `CONIC_SUSPECT` for a nonzero `conic` that equals one of the same surface's `aspheric_coefficients` or is smaller in magnitude than 1e-6, the trace of an aspheric term read into the conic column. It reports `MEMBER_SAG_OUTSIDE_ENVELOPE` when a conic or even-asphere surface of an unrotated, on-axis compound-unit member, over the radius the surface reaches, passes the unit envelope's `z_min_mm` or `z_max_mm` by more than 1e-6 mm, the engine's tolerance, without relying on the engine version. It reports `SOURCE_AIR_LINE` for a source line set to the air F, d or C value (486.1327, 587.5618 or 656.2725 nm), because the engine reads source wavelengths as vacuum wavelengths. It reports `STOP_STATE_WITHOUT_STOP` when the Project declares no `APERTURE_STOP` model but `design.aperture_validity` gives a state other than `NO_STOP`, or sets `stop_blocks_light` or `eligible_for_stop_dependent_evaluation` to true.

Intake recomputes EFL and BFL at each configured vacuum wavelength through the lens and filter
components in axial order. The engine checks the resulting path. A stored, indexable
`ENGINE_COMPUTED` value that differs from the corresponding sample gives `FIRST_ORDER_MISMATCH`.
A claim with no matching native result gives `FIRST_ORDER_UNCONFIRMED`. See the sample's
`unconfirmed` engine error or the configuration's `first_order_unconfirmed` reason when applicable.
Leave unsupported metrics absent.

### Compare optical solids

Run intake without `--base` for a snapshot on one engine commit. Each configuration reports
`solids_findings` and, when present, `solids_measurements` (structured engine issues excluding
message and location prose). The Project's `stored_solids_findings` comes from the record's
`validation.solids_findings`. Both finding lists contain distinct, sorted
`[code, instance_id, member_id, surface_id, other_instance_id, other_member_id, other_surface_id]`
keys. The comparison concerns keys only. Severity and dimensions are available for review.

For a record ID and Project hash in the [solids snapshot](docs/RECORD_FORMAT.md#optical-solids-observations),
`solids_reference` gives the Engine commit and version, revision, Project hash and measurements
used as the baseline. Intake compares each configuration separately against this baseline.
`historical_solids_comparison` retains the comparison of the new findings against the record's
historical list. Without a matching snapshot entry, that historical comparison is the only one
reported. It uses the union of keys across configurations because the record stores one list.

| Project `solids_comparison` | `solids_findings_differ` | Interpretation |
|---|---|---|
| `MATCH` | `false` | The key sets agree, including two empty sets. |
| `DIFFER` | `true` | At least one key on either side has no counterpart agreeing on the code and every recorded identifier. |
| `LOCATION_UNCONFIRMED` | `null` | The keys are compatible but legacy identifiers are missing. Neither exact locations nor counts can be inferred from message text. |
| `NOT_RECORDED` | `null` | The record carries no findings list. |
| `NOT_MEASURED` | `null` | At least one configuration lacks an optical-solids report. |

These comparisons are advisory. An invalid optical solid still fails intake.

### Check scope, parallelism and shards

With `--base`, the check compares the working tree with the merge base of that commit and `HEAD`, so a branch behind `main` is not charged with the files `main` changed since the branch point, and the report's `base` names that merge base. It opens the Projects of records whose record directory, Project or evidence file changed. It checks every record when:

- there is no `--base`;
- `scripts/check_intake.py`, `.github/workflows/intake.yml` or `maintenance/solids.json` changed;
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

`--plan` prints the shards and unit tests that the selection needs instead of checking. With `--output`, it writes the plan as JSON. The plan gives the comparison `base`, the `full_sweep` reason, the corpus size (`corpus_records`), the selected `records`, `corpus_check`, `records_per_shard`, the shard count (`shards`) and its `matrix`, and whether the intake unit tests run (`unit`, with `unit_reason`).

```console
python scripts/check_intake.py --base origin/main --plan
```

A manual [intake run](.github/workflows/intake.yml) attaches its plan as `lens-intake-plan`. Without a base it checks all records. Use a local base for a smaller comparison.

Each shard takes up to 240 selected records (`RECORDS_PER_SHARD`): the plan sizes the matrix at one shard per 240 selected records or part of them. At about 0.8 s per record (median) and 1.5 s (worst) measured with one process per runner CPU, a full shard job takes about 6 minutes including setup. With no selected record, no shard runs unless the plan sets `corpus_check`: no base, a full sweep, a change to a corpus input, to `LICENSE` or `.gitattributes`, or to another file that a record names. Shard 1 then runs alone to report the corpus-level findings. The **Lens intake shard K/N** jobs check one shard each with one process per runner CPU.

The plan selects **Lens intake unit tests** (`test_contribution_check`) when there is no base, in a full sweep, or when `scripts/check_intake.py`, `.github/workflows/intake.yml`, `tests/test_contribution_check.py`, `tests/test_build_foundation.py`, the acceptance fixture that `test_build_foundation` reads on import, or a `.py` module under `src/os_optics_lens/` changed, other than a `__version__`-only change to `__init__.py`.

The **Lens intake** check merges the shard reports when shards ran. It fails when a shard reports an error, when the plan, a selected job or the merge fails or does not finish, or when the merge refuses the set.

The [modeling guide](docs/MODELING_PRACTICES.md) covers conjugates, material laws, apertures and field checks.

### Model and check aperture

When a source gives an f-number, use it to model the stop and clear apertures of the relevant native configuration. Account for pupil magnification and any surface that limits the admitted cone. Keep the printed number as a `SOURCE_STATED` `aperture.nominal_f_number`, with its convention and conditions when known.

For each new or revised Project with a nominal f-number, use the intake report's `paraxial_aperture.samples`. Copy one applicable sample's `data` object under its named aperture field in the matching configuration. Use the relevant native vacuum wavelength. The checker recomputes the value from the submitted Project and reports differences from nominal values when the comparison conditions are known. An unsupported path or an indeterminate conjugate reports `UNCONFIRMED`. Leave the numerical fact absent and describe the modeling limit in the PR.

The initial calculation covers forward, coaxial sequential imaging with centered circular clear apertures. It uses the admitted entrance pupil for an infinite object and the admitted marginal-ray angle at the native object conjugate for a finite object. Use the configured Gaussian waist as the finite object plane. See the [record format](docs/RECORD_FORMAT.md#axial-paraxial-aperture) for the field names and conditions.

### Size the evaluation source

`os-optics` launches pupil rays on rings out to about 1.18 times the Gaussian beam radius at the source plane (the waist radius when the waist is at the source). It launches none from a Gaussian whose far-field half angle exceeds 0.3 rad (`GAUSSIAN_HIGH_NA`). For an infinite object, give the collimated source a waist radius below the admitted entrance-pupil radius at its wavelength; 0.8 times that radius keeps every ring inside the paraxial pupil. Pupil aberration can make the real-ray pupil smaller, as in fast wide-angle lenses and strongly aspheric front elements; the outer ring then ends at the stop. Where ray arrival shows that, reduce the waist until every ring arrives, for example to 0.7 times the radius. Count a stop plate whose outline ends at its opening: the intake check's admitted pupil leaves out such a plate, but the engine does not follow a pupil ray that passes outside it. The check warns with `FLUSH_STOP_LIMITS_ENGINE_CONE` where such a plate would set a slower cone. For a finite object, keep the waist at the object plane, size it so its far-field half angle is 0.8 times the admitted object-side cone, and start the source at least about 3 Rayleigh ranges downstream of the waist. The outermost ring's far-field angle is then about 0.94 of the cone.

The engine sets each pupil ray's slope from the Gaussian wavefront curvature at the source plane. A source a distance `d` downstream of a waist of radius `w0` and far-field half angle `θ` has Rayleigh range `zR = w0 / θ` and `u = d / zR`; its rays leave at `u / sqrt(1 + u²)` of their far-field angle and appear to come from a point `zR / u` before the waist. At `u = 3` they reach 0.95 of it, so the outermost ring leaves at about 0.90 of the cone, from about `zR / 3` before the object plane. A source at its waist (`u = 0`) launches every ray parallel to the axis, which models an object at infinity.

The admitted object-side cone is the smaller of the cone the source states, such as `asin(NA)` in the object medium, and the cone the Project's clear apertures admit. Clear apertures derived from the stated marginal ray with a mechanical allowance admit a wider cone, so the stated cone applies there. The factor, its 0.75 floor and the 0.4 rad limit below all refer to this cone. State in the PR which cone it was and, when the Project's apertures admit a wider one, both values.

Two limits apply to a finite object:

- **Wide cone.** The engine accepts a far-field half angle of at most 0.3 rad. When 0.8 times the cone exceeds that, use the largest factor from 0.75 to 0.8 that keeps the angle at or below 0.3 rad, and state the factor in the PR; at 0.75 the outermost ring's far-field angle is still about 0.89 of the cone. A cone above 0.4 rad needs a factor below 0.75, and the Gaussian source cannot represent it; say so in the PR.
- **Narrow cone.** A Gaussian whose waist lies a distance `z` before the entrance pupil is at least `sqrt(2 λ z / π)` in radius there, whatever its waist. When that exceeds the admitted entrance-pupil radius, the finite-object rule sends the pupil rays outside the pupil, and no Gaussian source can represent the cone. Keep the waist at the object plane and size it like an infinite object, at 0.8 times the entrance-pupil radius. Its pupil rays then leave the waist parallel to the axis, so the rays model an object at infinity. The paraxial image of the real object lies about `f² / z` farther from the lens. Use this sizing only when that shift is inside the depth of focus, about ±2 λ N² for working f-number `N`, and give both values in the PR. Otherwise, say in the PR that the configuration cannot be evaluated with rays.

Check that `os-optics results rays <run> --monitor image_plane` reports arriving pupil rays.

### Compare with source values

Comparing Project values with the numbers a source prints is optional transcription evidence for the pull request. It does not gate intake. A record whose Project values differ from the printed ones is still submittable. The intake check accepts any string or `null` for `validation.paraxial` and lists `nominal_comparisons` in its report without a finding. The index and retrieval omit both.

When you compare first-order lengths, use this rule unless the pull request states another one:

```text
|Project value - source value| <= max(1e-5 mm + 1e-4 * scale, half a unit in the last digit the source printed)
scale = |EFL|               for the effective focal length
scale = max(|BFL|, |EFL|)   for the back focal length
```

For a dimensionless value such as an f-number, use the source value's magnitude as the scale and drop the 1e-5 mm term. A batch may use a wider rule when a known cause moves the values, such as catalog-glass substitution or a different wavelength or medium convention. State that rule and its cause in the pull request and apply it to the whole batch.

Compare at the wavelength the source's values refer to. A source usually states them at the d or e line in air; the Project samples that line at its vacuum wavelength (about 587.722 nm for d and 546.223 nm for e in standard air). When the Project samples it, compare there and keep the rule above. A different wavelength convention justifies a wider rule only when the Project does not sample the source's reference wavelength.

A nominal f-number is often a marked value from a full-, half- or third-stop series, such as 1.4, 2.8 or 3.5, rather than a calculation rounded to its last printed digit. A value rounded to the nearest mark of a series differs from it by up to half a step: adjacent third stops differ by a factor of about 1.12 (2^(1/6)), half stops by 1.19 (2^(1/4)) and full stops by 1.41 (sqrt 2), so a Project value within about 6 %, 9 % or 19 % of such a marked value is expected. Report the difference against the rule above and name the stop series as its cause.

For each compared quantity, report the printed source value, the Project value, the absolute difference, the tolerance and which term set it. When the difference exceeds the tolerance, give its cause when known. Correct a transcription error that the comparison reveals. Do not widen the tolerance or adjust the Project to make a comparison pass. A difference beyond the tolerance is a finding for review, not a failure.

## Open a pull request

A single record or correction can come directly in a focused pull request. Describe the intended change. A pull request that adds or revises a native Project quotes the `engine_version` and `engine_commit` of the intake report it was checked with: between joint releases the version string alone does not identify the `os-optics` build ([record format](docs/RECORD_FORMAT.md#record-identity)). For a bulk addition or a change to the record format or retrieval interface, first check the issue tracker and use the relevant issue to coordinate the scope.

A requested [intake run](.github/workflows/intake.yml) checks every record and reports one **Lens intake** result. It attaches the `lens-intake-plan` JSON artifact. Each shard attaches its `lens-intake-shard-K` report and **Lens intake** attaches the merged `lens-intake-report`. Maintainers review external changes to the retrieval code, record contract or validation rules. A draft data PR can show a representative Project when a format or validation change is under discussion.

Owner-authorized Developers can [decide architecture and technical versions](AGENTS.md#developer-authority)
and [manage issues within their assignment](AGENTS.md#github-issues) without further approval.
Release numbering and publication require separate authorization.

## Choose the checks

Choose any useful checks, including none. An authorized Developer can merge their own focused PR
when Git can combine the branches. Resolve actual conflicts. A moving base alone requires no update,
review or rerun. Report known failures honestly. Fix new defects that prevent the requested result
and file useful follow-ups separately. Finish at the confirmed merge without waiting on CI.
External contributions retain maintainer review. Publication needs separate authorization.

Use this table to identify relevant checks. Full sweeps belong to inspection and release qualification.

| The change touches | Checks |
| --- | --- |
| Ordinary prose that runs nothing: Markdown text or comments with no command, query, install example or README link changed, outside the help pages and documented terms (below), and no change to what the record format, retrieval interface or validation rules require. Headings are prose | None. The implementing agent reviews its own text diff, and that completes the change: no approval, sign-off, owner reauthorization or CI result. Leave the README text between the `INDEX COUNTS` markers, and the markers, to the job that generates it on `main`. |
| A copyable command, query or install example, or a README link | The check that runs it. `PYTHONPATH=src:tests python -m unittest -v test_docs_examples` runs the `os-optics-lens` commands in `README.md`, `docs/RETRIEVAL.md` and `src/os_optics_lens/help/*.md` against an index built from the checkout and checks the fact keys they name. It skips synopsis lines, `index` commands and commands with `--index` or `--request`, and it checks that README links are absolute or anchors and that links into this repository name committed files. `test_query_unit` runs the single-query request in `docs/RETRIEVAL.md`. Run any other changed command as written, including an install command; **Installed wheel retrieval** checks the built wheel, not the documented command. |
| Help pages and documented terms | The CLI prints `src/os_optics_lens/help/*.md` by file name, so a page added, removed or renamed must match the topic list, and its text stays ASCII for the consoles that print it. A changed facet, error detail or band term named in a help page or in `docs/RECORD_FORMAT.md` must be one the code uses. `PYTHONPATH=src:tests python -m unittest -v test_cli -k help` checks the help pages and `test_build_foundation` the band terms. |
| One or more prescriptions, supporting evidence or original-source entries | Run intake on the affected records, which also checks each Project's source wavelengths against its model bands, and the optical regression tests that read them: the modules that read the record's collection, its intake manifest, through `corpus_samples`, the modules that name the record ID, and the modules that check every record of the corpus or of its index (`test_project_provenance`, `test_search_optical_facts`). `git diff --name-only $(git merge-base origin/main HEAD) | python scripts/select_record_tests.py` prints them, apart from the modules the retrieval suites and Lens intake run. Intake already validates each changed original-source entry; `test_project_provenance` adds the check that the built index returns the same entry for every record. A new vocabulary term, notice or change to shared validation rules also calls for strict indexing and verification of the installed wheel. |
| The intake validator: `scripts/check_intake.py`, the `os-optics` source it follows (`ENGINE_REPOSITORY`, `ENGINE_REF`), the `src/os_optics_lens` modules it imports and the package data they read, such as `vocabulary.json`, or the dependencies in `pyproject.toml` | Every record: the intake check without `--base`, split with `--jobs` and `--shard`, and the intake unit tests (`test_contribution_check`). The same modules load and index the corpus, so a change to them also runs **Retrieval suites**, **Installed wheel retrieval** and the tests that import the changed module (`rg -l MODULE tests`). The retrieval suites do not install the package, so a dependency change alone does not run them. A change to `ENGINE_REPOSITORY`, `ENGINE_REF`, `engine_requirement` or `resolve_engine_commit`, or to a definition they use, also runs the regression modules that use the engine on the new source: those that import `os_optics` or run its command through `OS_OPTICS_BIN`, apart from `test_contribution_check`. `__version__` in `src/os_optics_lens/__init__.py` cannot alter an intake result: a version bump needs no intake check, and it changes the index builder name and snapshot, which the retrieval suites and **Installed wheel retrieval** check. |
| Retrieval and index code: `query.py`, `evaluate.py`, `semantics.py`, `build.py`, `store.py`, `output.py` or `cli.py` | **Retrieval suites**, **Installed wheel retrieval**, which searches, inspects and exports a Project from the installed package, the tests that import the changed module (`rg -l MODULE tests`), and `test_docs_examples` when the change can alter a documented command. The intake check selects no record for them. |
| Packaging: the build settings or metadata in `pyproject.toml`, `hatch_build.py`, `.gitignore`, `LICENSE`, `licenses/`, `acceptance/` or `scripts/verify_wheel.py` | **Installed wheel retrieval**. **Retrieval suites** also reads `acceptance/` and `scripts/verify_wheel.py`. |
| Tests | The changed module and the modules that load it as a helper (`rg -l MODULE tests`). `test_build_foundation` provides the synthetic corpus and the optical acceptance cases provide the reference evaluator to many others. |
| Workflows and other repository scripts | The workflow or script, and the test of a script that has one: `test_readme_counts` for `update_readme_counts.py`, `test_select_record_tests` for `select_record_tests.py`, `test_ci_selection` for `run_test_modules.py` and the trigger, plan and result of `retrieval.yml`, the corresponding unit tests for intake and wheel verification. A change to how `intake.yml` runs the check or which `os-optics` it installs checks every record. `readme-counts-merged.yml` and `readme-counts-publish.yml` run only after a merge, so a change to them first runs after it merges. `release.yml` runs only for a published release or a manual build. |

**What CI runs today.** Request intake, retrieval or installed-wheel checks separately on the chosen ref. For example, `gh workflow run retrieval.yml --ref my-branch` requests a full retrieval run. README count maintenance and release publication retain their separate triggers.

## CI policy and budget

Avoid repeating heavy jobs automatically. Use available run timings to guide changes and report real failures. Keep record provenance, licensing and scientific evidence intact.

[Earlier CI measurements and selection rules](https://github.com/JunLin615/os-optics-lens/blob/6e56bd1b229365f9294b83a3ced8cb36015a2fc0/CONTRIBUTING.md) are available for reference.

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
