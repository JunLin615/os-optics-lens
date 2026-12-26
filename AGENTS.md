# Repository rules for agents

## Purpose

Help an agent find a usable optical design starting point or reference structure and continue work with a native `os-optics` Project. Optimize the repository layout, index, retrieval, help and contribution path for agent use. Spend context on the optical facts and operations needed for the next decision.

## Corpus and evidence

- The native `os-optics` Project is the authoritative prescription. Preserve geometry, units, configuration relationships and the material records or references needed to interpret it. Use the engine's native representation for each.
- Keep a native Project and compact retrieval metadata per record. Give each record a stable ID and revision. Preserve meaningful configurations and variants, and identify the design family when known.
- Use values defined by, measured on or computed from the committed Project for search, ranking and comparison. Identify their units, configuration and relevant conditions. Leave a requested fact unconfirmed when the Project has no comparable value.
- Use permanent neutral record and family IDs. Name designs by optical form, focal length, aperture or other established physical properties. Omit manufacturers, publication identifiers, acquisition labels and contributor identities from display names, paths, examples, Project descriptions and evidence shown during design work.
- Every existing and new record must identify exactly one original source in its maintenance file under the same four-type contract: self-built design, patent, paper or textbook. The [contribution guide](CONTRIBUTING.md#submit-a-native-project) defines the identifying details. Exclude intermediary catalogs, downloaded files, mirrors and conversion history. Preserve required distribution notices.
- Keep preparation artifacts and conversion scripts outside the corpus. Keep supporting evidence only when it makes a Project fact usable.
- A comparison with source values is optional and never gates intake. Do not widen its tolerance or adjust the Project to make it pass. Report the difference, its size against the source's printed precision and its cause, as [Compare with source values](CONTRIBUTING.md#compare-with-source-values) describes.

## Retrieval contract

- Ship the native Projects, a reproducible index and the retriever together for offline use.
- Return the stable ID, revision, configuration and optical facts relevant to the query. Give units, applicable conditions and a reason for each requested quantity that remains unconfirmed. Use only documented output fields.
- Search, facet discovery, candidate summaries, comparison, ordinary inspection, optical evidence and Project handoff must serve the optical task throughout. Apply this to help, examples, next-step suggestions, empty results and errors. Never suggest investigating a design's origin during any of these operations. A patent, paper or textbook citation may accompany a candidate or ordinary inspection as a compact `original_reference`. Keep it apart from the optical title. Detailed source inspection requires a deliberate request.
- Accept only the current neutral record ID for direct retrieval. Do not provide aliases for retired source-encoded IDs. A specification match satisfies the requested constraints in a single configuration. Starting-point search ranks flexible targets and reports shortfalls. Keep output bounded across the entire request, with deterministic ordering and pagination for each snapshot.
- Test the ordinary path through export and the explicit citation lookup separately. An extra summary field, facet, hint or evidence detail changes the public interface and needs a corresponding contract change. Consider a focused regression check.
- Retrieval hands off an editable native Project. `os-optics` evaluates it. `os-optics-kit` provides downstream workflows.

## Changes

Use English by default for repository documentation, agent-facing text, issues and pull requests. Preserve source titles and original identifiers in citations.

Follow the architecture and field semantics in [ARCHITECTURE.md](ARCHITECTURE.md) and the workflow in [CONTRIBUTING.md](CONTRIBUTING.md). [Choose the checks](CONTRIBUTING.md#choose-the-checks) lists the checks that suit each change; the developer decides which to run. Changes to CI follow [CI policy and budget](CONTRIBUTING.md#ci-policy-and-budget). Write documentation for the source on `main`, as described in [Documentation follows the source](CONTRIBUTING.md#documentation-follows-the-source). Use a focused pull request linked to the relevant issue when one exists. Keep shared decisions in issues or repository rules so later contributors can find them.

## Developer authority

Within the assigned scope, owner-authorized Developers decide architecture, refactoring,
algorithms, interfaces and implementation. Make these decisions in the focused PR.
Uncertainty, implementation difficulty and possible compatibility costs do not require
owner approval. Escalate decisions outside the assignment or expressly reserved to the owner.

**Technical versions belong to Developers.** Introduce, change or retire versions for
schemas, file formats, serialization, protocols, APIs, numerical models, caches and
migrations as needed. A new field, diagnostic code or enum value can be merged in the
same PR as its format change. Do not wait for a release or an existing version bump.
Evolve unpublished formats freely. For published data, prefer to keep older projects
readable or provide a practical migration. Older software need not read new files.
Preserve user data, frozen evaluations and recorded evidence. No routine compatibility
matrix or historical version survey is required.

**Release versions belong to authorized Publishers.** Leave product and package
release numbers, release tags, release pins and publication to them. Changes to
licensing, governance or production require separate authority.

Developers may merge their own focused PRs when Git permits. Checks and independent
review are optional unless explicitly assigned. Advisory CI may be pending, skipped
or failing. Report known failures and respect actual protections, assignment limits
and external contributor review rules.

## GitHub issues

Owner-authorized Developers may create, update, comment on, close and reopen GitHub issues
within their assignment without further approval. Never delete issues.

- For a full fix, prefer `Closes #123` in the PR description so the issue closes on merge
  into `main`. Developers may also close resolved issues directly, including earlier fixes.
- For partial work, use `Refs #123`, record what remains and keep the issue open.
  Reopen an issue if the problem persists or returns.
- Close duplicates with a link to the issue that tracks the work. Briefly explain why
  an obsolete issue no longer applies.
