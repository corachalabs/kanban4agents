# Kanban4Agents

An agent skill and a Python command-line interface (CLI) for people, AI assistants and automation sharing a local project board. A Coracha Labs preview.

Kanban4Agents, including the standalone skill, is licensed under the
[GNU Affero General Public License, version 3 only](LICENSE) (`AGPL-3.0-only`).
Third-party materials retain their own licenses.

[Report a bug or suggest a change](CONTRIBUTING.md). Pull requests are
currently limited to repository collaborators. We do not promise a response
or review time.

A critical release can depend on a lower-priority fix. Kanban4Agents recommends the fix first. It records who owns the work, what needs to happen next and which acceptance checks still need evidence. The release becomes available when the fix reaches `Delivered`.

## Disclaimer

**You are responsible for the actions you authorize AI agents and other
automated systems to take on your behalf.** An agent can update the wrong
card or record incorrect evidence. Check the target board and preview
the proposed changes before applying them. Verify the result. A preview token
does not authorize an agent to act. Approve external actions such as
deployments separately.

Before using Kanban4Agents in production or other critical environments,
assess its suitability, limit agent permissions and keep a recoverable
backup of the board and its configuration.

We provide this software as is, without warranty of any kind, to the
extent permitted by applicable law. See sections 15–17 of the
[GNU AGPL v3](LICENSE) for the full disclaimer of warranty and limitation
of liability.

## Get started

The skill lets an agent manage a board from a conversation. You can also run the same commands in a terminal or script. The skill and core CLI use Python 3.15 or newer and the standard library. The optional [terminal viewer](#browse-a-board-in-the-terminal) uses Textual. Your project can use any language or Python version.

For regular use across projects, [install the CLI once with uv](#install-the-cli-from-github). See [the legacy project example](#use-k4a-with-a-legacy-project) to keep an existing virtual environment active. If you only need an agent, the skill includes its own copy of the CLI.

### Link a local checkout (preferred)

If your filesystem and agent support symbolic links, link the whole skill
folder from a trusted checkout reserved for the installed version.
Keep it on `main`. Develop in [separate worktrees](#work-in-parallel-branches)
and try unreleased changes in an isolated agent environment.

For a [user-wide Codex installation](https://developers.openai.com/codex/skills/),
run this from the Kanban4Agents repository root in a POSIX shell. Verify
that `origin` is the remote you trust. The check below uses your local
record of `origin/main` and makes no network request.

```sh
(
  src="$(pwd -P)/skills/kanban4agents"
  dest="$HOME/.agents/skills/kanban4agents"
  [ -f "$src/SKILL.md" ] || exit 1
  branch=$(git branch --show-current) || exit 1
  head=$(git rev-parse --verify HEAD) || exit 1
  upstream=$(git rev-parse --verify refs/remotes/origin/main) || exit 1
  changes=$(git status --porcelain --untracked-files=normal) || exit 1
  if [ "$branch" != main ] || [ "$head" != "$upstream" ] || [ -n "$changes" ]; then
    echo "Use a clean main checkout matching origin/main." >&2
    exit 1
  fi
  if [ -e "$dest" ] || [ -L "$dest" ]; then
    printf 'Already present. Check %s before making changes.\n' "$dest" >&2
    exit 1
  fi
  mkdir -p "$HOME/.agents/skills" && ln -s "$src" "$dest" &&
    [ -L "$dest" ] && [ "$dest/SKILL.md" -ef "$src/SKILL.md" ]
)
```

The command preserves existing files, directories and links, even broken
links. Check the target with `readlink "$HOME/.agents/skills/kanban4agents"`.
If it already points to the intended folder, keep it.

The link follows the directory, including uncommitted edits. To update,
check that `main` is clean, fetch from the trusted remote, verify the
intended commit and fast-forward only. Check the installed version.
Restart Codex if changes do not appear. Linking does not fetch from Git
or upgrade a separately installed `k4a` CLI.

To remove only the link, verify its target first, then run
`unlink "$HOME/.agents/skills/kanban4agents"`. For an independent copy or
an agent without link support, use an installation option below.

### Install in Codex

Paste this request into a **Codex chat** to install the skill from `main`.

```text
$skill-installer install skills/kanban4agents from corachalabs/kanban4agents
```

To try the terminal viewer, append `at commit 1d9bb7a` to use the [same revision as the CLI examples](https://github.com/corachalabs/kanban4agents/commit/1d9bb7a781be59896594aef9b9a7e78fb4e1ccde).

Installing the skill leaves your projects untouched. Open the project you want to manage and ask Codex to preview its configuration.

> Use $kanban4agents to preview a new board for this project with the software profile. Show me the proposed settings before writing anything.

If the project already has a board, try this instead.

> Use $kanban4agents to show the highest-priority available task and explain why the other cards are waiting. Leave the board unchanged.

### Install manually

For an agent that supports local skills, copy the entire [kanban4agents directory](skills/kanban4agents) into its skills directory. Keep `SKILL.md`, `scripts/`, `references/` and `agents/` together. For a project-specific Codex installation, the file should end up at `.agents/skills/kanban4agents/SKILL.md` in the target project.

<details>
<summary>Optional alternative using Vercel's skills CLI</summary>

If you already use [Vercel's skills CLI](https://github.com/vercel-labs/skills/blob/v1.11.0/docs/commands.md), run this from the target project with Node.js and npx available.

```sh
npx skills@1.11.0 add corachalabs/kanban4agents@1d9bb7a781be59896594aef9b9a7e78fb4e1ccde --skill kanban4agents --agent codex
```

This installs the skill for Codex in the current project. Use `--list` to inspect the available skills before installing. Only this optional installer needs Node.js.

</details>

### Install the CLI from GitHub

With [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git, run this once from any directory. uv creates a [dedicated tool environment](https://docs.astral.sh/uv/concepts/tools/) and can download Python 3.15 if needed. Add `--no-python-downloads` to use an existing interpreter only.

```sh
uv tool install --python 3.15 git+https://github.com/corachalabs/kanban4agents.git@1d9bb7a781be59896594aef9b9a7e78fb4e1ccde
k4a --help
```

For interactive browsing, use the [installation with Textual](#browse-a-board-in-the-terminal). If your shell cannot find `k4a`, run `uv tool update-shell` and open a new terminal.

To try it once without installing the command permanently, use

```sh
uvx --python 3.15 --from git+https://github.com/corachalabs/kanban4agents.git@1d9bb7a781be59896594aef9b9a7e78fb4e1ccde k4a --help
```

To upgrade, repeat the install command with `--reinstall` and the new revision after `@`. Run `uv tool uninstall kanban4agents` to remove the command. Your project configuration and board stay in the project directory.

### Use k4a with a legacy project

Suppose Atlas requires Python 3.9 and pins older libraries. Leave its virtual environment active. Keep Kanban4Agents and Textual out of the application's dependencies. After the one-time installation above, run these commands from the Atlas directory.

```sh
python --version              # The application still uses Python 3.9
uv tool list --show-python    # Kanban4Agents uses Python 3.15
k4a init --name "Atlas" --profile software
```

`init` previews the configuration. Review it, then repeat the command with `--apply TOKEN`, replacing `TOKEN` with the returned value. Skip initialization if Atlas already has a board.

```sh
k4a board
k4a next
python --version              # Still Python 3.9
```

Applying the configuration writes `.kanban4agents.toml`. Creating a card stores local data under `.kanban4agents/`. The application's `.python-version`, `.venv`, dependency manifest and lockfile stay unchanged. The [command guide](skills/kanban4agents/references/commands.md) shows how to create and manage cards.

For a project with a different toolchain, you can also run `k4a --root /path/to/atlas board` from outside the repository. Only the machine running `k4a` needs its Python runtime.

### Run the standalone script

The skill includes the same CLI. With Python 3.15 or newer, you can run it directly. From a Kanban4Agents checkout, try the offline demo.

```sh
python3.15 examples/demo.py
```

The demo uses a temporary directory, synthetic evidence and two cards. It shows a refused delivery, an independent review and a newly unblocked release. It makes no network requests.

To preview a board in another project, set `PROJECT` to an existing directory. If you already installed the skill, set `SKILL` to its installed directory instead.

```sh
SKILL="$PWD/skills/kanban4agents"
PROJECT="/path/to/your/project"
python3.15 "$SKILL/scripts/kanban.py" --root "$PROJECT" init --name "Atlas" --profile software
```

Review the proposed TOML. To write `.kanban4agents.toml`, repeat the same command with `--apply TOKEN` using the returned token. Once configured, you can inspect the board and ask for the next available task.

```sh
python3.15 "$SKILL/scripts/kanban.py" --root "$PROJECT" board
python3.15 "$SKILL/scripts/kanban.py" --root "$PROJECT" next
```

Both entry points share the same local board and return the same JSON for `board` and `next`.

With [uv](https://docs.astral.sh/uv/guides/scripts/), run the bundled script from any directory in a temporary environment. Use the same `SKILL` and `PROJECT` paths as above.

```sh
uv run --no-project --isolated --python 3.15 "$SKILL/scripts/kanban.py" --root "$PROJECT" board
```

## Browse a board in the terminal

Install the optional `tui` extra to keep Textual in the tool's environment. This command also upgrades a core-only installation.

```sh
uv tool install --python 3.15 --reinstall "kanban4agents[tui] @ git+https://github.com/corachalabs/kanban4agents.git@1d9bb7a781be59896594aef9b9a7e78fb4e1ccde"
```

Run `k4a view` in your project or `k4a --root "$PROJECT" view --all` to include delivered cards. See the [viewer guide](skills/kanban4agents/references/commands.md#terminal-viewer) for standalone setup, keyboard controls and plain text output.

From a Kanban4Agents checkout, try a disposable board.

```sh
uv run --locked --extra tui python examples/viewer.py
```

Select card 2 and press **Enter** to see why publishing depends on card 1. Press **Esc** to return, **Tab** to switch between table and Kanban layouts, and **q** to quit. The demo uses the bundled script to create four synthetic cards in a temporary directory. Once the dependencies are installed, it runs offline.

## Choose a workflow for each card type

A hotfix may skip a planning stage and still need every production check. A research task can require a report and sources on the same board. Try the [sample configuration](examples/card-types.toml) in isolation.

```sh
python3.15 examples/card_types.py
```

Define named profiles under `[profiles]` and map types to them in `[routing]`. A profile can extend a preset or another named profile. It inherits omitted fields and replaces any list it supplies. Use `profiles` to see the rules for new cards, `create --type hotfix` to select a route and `show ID` to inspect the rules saved on an existing card.

The board keeps its original project settings and shared priority order. You can edit routes and their child profiles for future work without changing existing cards. If upgrading from alpha.1, update every client that shares the board before writing. Older clients cannot read the new board format after the first write.

## Classify a request

Try `python3.15 examples/classification.py` to compare three modes with simulated proposals and approval. See the [sample TOML](examples/classification.toml) and [command guide](skills/kanban4agents/references/commands.md#classification).

| Mode | Who chooses the type |
| --- | --- |
| `explicit` | A creator supplies a type and reason. |
| `assisted` | An agent or a project rule proposes a type. A human approves the exact preview. |
| `automatic` | The proposal is applied without a separate classification approval unless overridden. |

The skill interprets the type descriptions. The CLI can also classify from optional keywords without a model. Conflicting or missing signals in assisted and automatic modes select the conservative fallback. It must cover the required checks of every configured route. The card and its creation event preserve the decision and justification. Existing projects keep their routing behavior until classification is configured.

## Set staleness thresholds

This preview includes the alpha.4 observation policy. Upgrade all clients that share a board before enabling it. Earlier alpha.3 clients cannot read the new section.

- Existing boards stay off until you opt in. Their history stays intact.
- New boards use `observe` with 24 hours for inactivity and 72 hours without progress. Use `init --staleness off` to keep the previous configuration format.
- Run `profiles --card 1` on a configured project to inspect the effective thresholds for card 1. This reads the policy only. Health reports, reminders and recovery are separate work.

See the [staleness policy](skills/kanban4agents/references/commands.md#staleness-policy) for inheritance, examples and compatibility.

## Boundaries of this preview

- The local SQLite board is authoritative. Processes sharing one project directory serialize updates. Separate clones and hosts do not synchronize.
- Mutations require the matching preview token. A conflicting change invalidates pending previews. Repeating an applied request with its original token returns the current card and the original snapshot.
- Human, AI and automation aliases identify participants by convention. The tool checks the presence of evidence and recorded ownership. People remain responsible for verifying identity, permission and evidence.
- The optional GitHub and GitLab adapters read individual issues with an authenticated `gh` or `glab` client. Local delivery never closes an external issue. The tool does not launch agents, queues or deployments.
- Share the TOML if appropriate. Keep the board database private. Review criteria and proofs before recording them because history persists.

## Develop and verify

Follow the [Coracha Labs Python decision](https://github.com/corachalabs/corachalabs.github.io/blob/149c7cd64277e5367399e8fb4f959a880415c985/docs/decisions/python-style.md)
and the [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html).
Search for existing behavior before adding another implementation. Prefer a
private module helper unless a closure needs to remember a local value and
does so more clearly than passing an argument. Keep optional imports at
the feature boundary so the standalone CLI works with the standard library.

Run the **uv** commands from the repository root. The optional **mise** tasks run the same commands and select the uv version used in CI. Review `mise.toml` before trusting it.

| Task | Direct commands | Optional shortcut |
| --- | --- | --- |
| Prepare the environment | `uv sync --locked` | `mise run setup` |
| Format Python files | `uv run --locked ruff format .` | `mise run format` |
| Check formatting, lint and new duplicates | Run the three [Python checks](#python-checks) below | `mise run lint` |
| Review semantic matches on this machine | See [local semantic review](#local-semantic-review) | `mise run semantic` |
| Run unit tests | `uv run --locked python -m pytest -q` | `mise run test` |
| Run standard checks | Run lint and unit tests, then `uv run --locked --isolated --extra tui python -m pytest -q tests/viewer_tui_test.py`, `uv run --locked python -m pytest -q tests/check_hooks.py`, `uv run --locked python tests/check_worktrees.py` and `uv build` | `mise run check` |
| Run full local checks | Run the standard checks, then `uv run --locked --isolated --group properties python -m pytest -q properties` | `mise run check-full` |

### Python checks

Only `format` rewrites source files. Ruff targets Python 3.15 and 88 columns.
GitHub Actions runs the same checks across the full checkout and exercises
the hook in temporary repositories, including changes to the task and hook settings.

```sh
uv run --locked ruff format --check --diff .
uv run --locked ruff check --no-fix .
uv run --locked jscpd --baseline .jscpd-baseline.json --fail-on-new-clones --new-only .
```

jscpd compares Python files, including examples, tests and stubs, starting at
45 tokens and five lines. Resolve new copies before merging. [Issue #62](https://github.com/corachalabs/kanban4agents/issues/62)
tracks the five matches from `ed981a6` and the seven functions with
Ruff complexity exceptions. When changing one of these functions, run
`uv run --locked ruff check --ignore-noqa <file>` on the merge base and
the proposed revision with the same Ruff version and settings. Report each
affected metric in the PR and fix any increase before merging.

To inspect all duplicate matches, run
`uv run --locked jscpd .`. After removing a copy, run
`uv run --locked jscpd --baseline .jscpd-baseline.json --update-baseline .`
and review the diff. Keep only the remaining historical fingerprints.

### Local semantic review

Use this optional search when functions might perform the same job with
different code. Download the default CodeRankEmbed model once (548 MB),
then run the second command on demand.

```sh
uv run --locked jscpd --semantic-download
uv run --locked jscpd --semantic --semantic-provider local --semantic-scope same --kind semantic .
```

The model runs on the local CPU and caches embeddings. Keep API keys and
remote endpoints out of this workflow. Inspect each candidate before
sharing code. Similarity does not establish equivalent behavior.
Setup, hooks, `check`, `check-full` and GitHub Actions skip both steps.

### Run and write tests

Pytest runs the existing `unittest` cases and new pytest functions. Write new unit tests in `tests/*_test.py`. Use fixtures for shared setup and [parameterize cases](tests/staleness_duration_test.py) that should run independently. Migrate existing cases as their behavior changes.

For a focused run, select a case by name or rerun failures recorded in this worktree's pytest cache.

```sh
uv run --locked python -m pytest -q -k two_day_idle_threshold
uv run --locked python -m pytest -q --lf
```

For a failing `unittest` subtest, use `-k` with the parent method name. If the cache has no recorded failures, `--lf` runs the full suite.

Run the standard checks before submitting a change. With Python alone, `python3.15 -m unittest discover -s tests -v` runs only the legacy `test_*.py` cases. The `check_*.py` scripts run separately because they need Git, uv or an installed CLI. The worktree check can start with an empty package cache, and the installation checks run without pytest.

### Local property tests

Run `mise run check-full` or the direct commands above when changing complex rules or their property tests. Record the revision, command and local result on the issue. GitHub Actions verifies the standard suite separately.

Default pytest discovery stays in `tests/`. Only the full local check adds the optional `properties` group in a temporary environment, keeping Hypothesis out of the worktree's `.venv`, hooks and hosted CI. The first run may download packages. Keep `.hypothesis/` local to each worktree.

The [staleness property](properties/test_staleness_boundaries.py) varies durations and UTC offsets over 100 reproducible examples. It checks both thresholds just before, at and after the boundary. If a property finds a bug, reproduce the smallest failing example as a deterministic test in `tests/` so CI covers the fix without Hypothesis.

### Work in parallel branches

Run `uv sync --locked` in each Git worktree. Keep a separate `.venv` in each one so the editable install points to that checkout. Avoid setting `UV_PROJECT_ENVIRONMENT` to a shared absolute path. Use `uv cache dir` to check which package cache each worktree uses.

With the same Python version and all locked packages cached, try `uv sync --locked --offline` in a fresh worktree. If a package is missing, rerun `uv sync --locked` with network access.

Run `uv run --locked python tests/check_worktrees.py` to verify this behavior. The test prepares two temporary Git worktrees. Only the first setup may fetch packages. After the second setup runs offline, the test checks both editable installs, Ruff, jscpd, Lefthook and the shared Git hook.

### Optional pre-commit check

Setup leaves Git hooks alone. With uv on your PATH, enable the check explicitly.

```sh
uv run --locked python tools/hooks.py install
```

Git shares the hook across linked worktrees. It skips branches without the staged-file helper. The installer refuses to replace an existing hook or change a custom `core.hooksPath`. To remove the project's hook, run `uv run --locked python tools/hooks.py uninstall` from a checkout containing the same installer.

Lefthook checks staged `.py` and `.pyi` files with Ruff. It runs conventional
jscpd over a temporary copy of the full Python index, including unchanged
files and staged scan settings. This catches a new copy of an existing
helper even when the original has unstaged edits. The hook leaves your
index and working files untouched. For formatting failures run
`uv run --locked ruff format -- path/to/file.py`, review the diff and use
`git add -p` to stage only the intended changes.

### Installation checks

To compare an installed tool with a standalone copy of the skill, run `uv run --locked python tests/check_install.py "$(uv tool dir --bin)/k4a"`. To test a public commit from this repository, use `uv run --locked python tests/check_install.py --git COMMIT`. The latter runs `uvx`, installs and removes the tool in a temporary directory, then reads the same board with the isolated script. It checks that a project pinned to Python 3.9 keeps its original files and gains no virtual environment or lockfile.

Tests include simultaneous claims, idempotent retries, dependency cycles, handoffs, independent review, inherited profiles, mixed workflows, legacy boards and installing the skill into an unrelated directory. Provider tests use offline fixtures.
