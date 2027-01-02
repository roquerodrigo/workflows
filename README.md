# workflows

[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-db61a2?logo=githubsponsors&logoColor=white&style=for-the-badge)](https://github.com/sponsors/roquerodrigo)

Reusable GitHub Actions workflows and composite actions shared across Home
Assistant integrations, Python SDKs, npm packages and Lovelace cards.

What is specific to Home Assistant, validating a repository for the Home Assistant
Marketplace and attaching its release asset, lives in
[Home Assistant Autopilot](https://github.com/marketplace/actions/home-assistant-autopilot).

Every consumer keeps a thin caller that wires these together. A fix lands once
here and reaches every repository on its next run.

## Layout

```
actions/                          composite actions — the shared steps
├── setup-python/                 uv, interpreter, dependency groups, cache
├── setup-node/                   Node, npm cache, npm ci
├── code-review/                  review of a pull request by Claude, in rounds
└── request-code-review/          ask for that review on a contributor's pull request

.github/workflows/                reusable workflows — one concern each
├── python-lint.yml               Ruff, Mypy
├── python-test.yml               Pytest
├── node-lint.yml                 ESLint, or the consumer's own check-only lint script
├── node-build.yml                npm run build
├── node-test.yml                 npm test
├── codeql.yml                    CodeQL, any language
├── publish-pypi.yml              build and upload to PyPI
├── publish-npm.yml               build and publish to npm
├── publish-docker.yml            build and push to GitHub Container Registry
├── auto-assign.yml               assign the maintainer and the author, optionally request a review
├── commit-lint.yml               every commit of a pull request is a Conventional Commit
├── update-pr-branch.yml          rebase the pull request onto its base
└── self-*.yml                    this repository's own callers: CI, release, auto-assign, commit lint
```

Workflows are named after the ecosystem they serve, not the consumer that calls
them: linting a Python SDK and linting an integration are the same job, so they
share `python-lint.yml`.

## Versioning

Releases are cut by [Release Autopilot](https://github.com/marketplace/actions/release-autopilot)
from the conventional commits on `main`, and each one is a `vX.Y.Z` tag with its
notes in `CHANGELOG.md`. A change to an
input, a default, a secret name or an output that breaks a caller is a major
bump.

The repositories this collection was built for reference `@main` and pick up
every change on their next run. That trades a pinning ritual for a stronger
contract on this side: the workflows here are linted with `actionlint` and
audited with `zizmor` on every pull request, `main` is protected, and Dependabot
keeps the pinned action digests current.

Anyone else should pin a release, by tag or by the commit behind it:

```yaml
uses: roquerodrigo/workflows/.github/workflows/python-lint.yml@v1.0.0
```

A pinned workflow is not frozen all the way down. The Python and Node workflows
load the composite actions under `actions/` from `@main`, so the setup steps
keep tracking `main` whatever ref the caller pinned.

## Caller patterns

### Home Assistant integration

`.github/workflows/ci.yml`

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

permissions: {}

jobs:
  lint:
    uses: roquerodrigo/workflows/.github/workflows/python-lint.yml@main

  tests:
    needs: lint
    uses: roquerodrigo/workflows/.github/workflows/python-test.yml@main

  validate:
    name: Home Assistant Marketplace
    needs: lint
    runs-on: ubuntu-latest
    timeout-minutes: 20
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: roquerodrigo/home-assistant-autopilot@latest

  update-pr-branch:
    if: github.event_name == 'pull_request'
    needs: [lint, tests, validate]
    uses: roquerodrigo/workflows/.github/workflows/update-pr-branch.yml@main
```

`.github/workflows/release.yml`

```yaml
name: Release

on:
  workflow_run:
    workflows: [CI]
    types: [completed]
    branches: [main]

concurrency:
  group: release
  cancel-in-progress: false

permissions: {}

jobs:
  release:
    if: >-
      github.event.workflow_run.event == 'push' &&
      github.event.workflow_run.conclusion == 'success'
    runs-on: ubuntu-latest
    timeout-minutes: 15
    permissions:
      contents: write
      pull-requests: write
    steps:
      - id: release
        uses: roquerodrigo/release-autopilot@latest
        with:
          token: ${{ secrets.RELEASE_TOKEN }}
          anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}

      - if: steps.release.outputs.released == 'true'
        uses: roquerodrigo/home-assistant-autopilot@latest
        with:
          command: publish
          tag: ${{ steps.release.outputs.tag }}
```

The release itself comes from [Release Autopilot](https://github.com/marketplace/actions/release-autopilot),
which keeps the release pull request, writes the notes and tags the version. The
`workflow_run.event == 'push'` half of the condition is what stops a pull request
with green CI from cutting a release. A Lovelace card uses the same two steps with
its own CI, since Home Assistant Autopilot reads what the repository is.

### Python SDK

CI is `python-lint.yml` plus `python-test.yml`. Release is the same `release` job
as an integration's, exposing the outputs of Release Autopilot and followed by
`publish-pypi.yml`:

```yaml
  release:
    # ...the job above, without the Home Assistant Autopilot step
    outputs:
      released: ${{ steps.release.outputs.released }}
      tag: ${{ steps.release.outputs.tag }}

  publish:
    needs: release
    if: needs.release.outputs.released == 'true'
    uses: roquerodrigo/workflows/.github/workflows/publish-pypi.yml@main
    with:
      package: the-package-name
      ref: ${{ needs.release.outputs.tag }}
    secrets:
      pypi-token: ${{ secrets.PYPI_API_TOKEN }}
```

### npm package

CI is `node-lint.yml`, `node-build.yml` and `node-test.yml`. Release is
the same `release` job followed by `publish-npm.yml`.

`publish-npm.yml` uses npm trusted publishing, so there is no token to store.
Each package needs the publisher registered once, under **Package settings >
Trusted publisher** on npmjs.com: GitHub Actions, the consuming repository, and
the caller's workflow filename. The OIDC claim names the entry workflow, not the
reusable one.

### Docker image

`publish-docker.yml` builds the `Dockerfile` at the root of the calling repository and
pushes it to `ghcr.io/<owner>/<repository>`, tagged `latest` and `sha-<commit>`. It
builds for `linux/arm64` on a native runner by default; the `platforms` and `runner`
inputs change both. The job needs no secret beyond the automatic token:

```yaml
jobs:
  publish:
    permissions:
      contents: read
      packages: write
    uses: roquerodrigo/workflows/.github/workflows/publish-docker.yml@main
```

### Commit lint

Every repository carries the same caller, so the required check reads
`commits / Conventional Commits` everywhere. It runs on every pull request,
whatever its base, so a stacked pull request retargeted onto `main` is checked
again.

`.github/workflows/commit-lint.yml`

```yaml
name: Commit lint

on:
  pull_request:
    types: [opened, synchronize, reopened, edited]

concurrency:
  group: commit-lint-${{ github.event.pull_request.number }}
  cancel-in-progress: true

permissions: {}

jobs:
  commits:
    permissions:
      pull-requests: read
    uses: roquerodrigo/workflows/.github/workflows/commit-lint.yml@main
```

Each commit subject, not only the pull request title, must read
`type(scope): description`, because a rebase merge lands every commit on `main`
and Release Autopilot reads them. The check does not read the title: write it in the
same format before a squash merge, which turns it into the commit subject. The accepted types default to `build chore ci
deps deps-dev docs feat fix perf refactor revert style test`; the `types` input
replaces the list.

### Code review

`.github/workflows/code-review.yml`

```yaml
name: Code review

on:
  pull_request:
    types: [opened, ready_for_review, reopened]
  issue_comment:
    types: [created]
  workflow_run:
    workflows: [Commit lint]
    types: [completed]

permissions: {}

jobs:
  request:
    name: Request
    if: >-
      (github.event_name == 'workflow_run'
      && github.event.workflow_run.event == 'pull_request'
      && github.event.workflow_run.head_repository.full_name != github.repository)
      || (github.event_name == 'issue_comment'
      && github.event.issue.pull_request
      && startsWith(github.event.comment.body, '@claude review')
      && github.event.comment.user.login == github.event.issue.user.login
      && !contains(fromJSON('["OWNER", "MEMBER", "COLLABORATOR"]'), github.event.comment.author_association))
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: Request
        uses: roquerodrigo/workflows/actions/request-code-review@main
        with:
          token: ${{ secrets.MAINTAINER_TOKEN }}

  review:
    name: Review
    if: >-
      (github.event_name == 'pull_request'
      && github.event.pull_request.head.repo.full_name == github.repository
      && !github.event.pull_request.draft
      && github.event.pull_request.user.login != 'dependabot[bot]')
      || (github.event_name == 'issue_comment'
      && github.event.issue.pull_request
      && startsWith(github.event.comment.body, '@claude review')
      && contains(fromJSON('["OWNER", "MEMBER", "COLLABORATOR"]'), github.event.comment.author_association))
    # Of the job and not of the workflow, where any comment would cancel a review.
    concurrency:
      group: code-review-${{ github.event.pull_request.number || github.event.issue.number }}
      cancel-in-progress: true
    runs-on: ubuntu-latest
    timeout-minutes: 30
    permissions:
      contents: read
      id-token: write
      issues: read
      pull-requests: read
    steps:
      - name: Review
        uses: roquerodrigo/workflows/actions/code-review@main
        with:
          claude-code-oauth-token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

The [Claude GitHub App](https://github.com/apps/claude), which has to be installed on the
repository, comments on what has to be fixed and then requests changes, or approves when
there is nothing. The review looks for bugs and broken `CLAUDE.md` rules; `plugins` and
`instructions` add to it, such as a skill with the conventions of the project.

New commits start no review. After the fixes, the author of the pull request or a maintainer
comments `@claude review`, and the next round checks each conversation against the code,
resolves the ones that were fixed, reopens the ones that were not, and looks only at what
changed since. GitHub offers no way to request a review from an app again, hence the comment.

- **Contributors:** GitHub gives no secrets to the runs of a pull request from a fork. The
  `request` job asks for its review once the Commit lint run completes, by commenting
  `@claude review` with `MAINTAINER_TOKEN`, a token of a maintainer, and folding the comment.
  It does the same when the author asks for another round. A new contributor's runs wait for
  approval, and so does the first review.
- The code of a fork is only read, never run, and `CLAUDE.md` and the settings of Claude
  come from the base branch.
- The result does not depend on what Claude thinks of the pull request: it is approved only
  when every conversation the review started is resolved and no commit arrived meanwhile.
  A run that ends without a result fails.
- An approval is not withdrawn by later commits, unless the branch protection dismisses
  stale ones. Ask again after pushing more.
- It is a composite action, and not a reusable workflow, because the app compares the
  workflow that runs with the one on the default branch. For the same reason, it skips
  a pull request from the repository itself that adds or changes this file.

## Conventions

- Third-party actions are pinned by commit digest with the version in a trailing
  comment. First-party publishing actions (`pypa`) are pinned the same way.
- `permissions: {}` at workflow scope; each job declares only the scopes it
  needs. GitHub refuses to start a run when a reusable workflow asks for more
  than its caller granted, so the caller stays the ceiling.
- Secrets are passed explicitly rather than with `secrets: inherit`, so the
  caller shows what each pipeline can reach.
- Every job carries `timeout-minutes`. Without it a wedged job holds a runner
  for six hours.
- Coverage thresholds and lint targets live in the consumer's own configuration
  (`pyproject.toml`, the test runner config), never as workflow inputs, so a
  local run and CI agree on what passing means.

## Support

This collection is built and maintained on personal time. If it is useful to you, consider [sponsoring the work](https://github.com/sponsors/roquerodrigo) — it keeps the development, the testing and the releases coming.
