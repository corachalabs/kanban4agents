# Kanban4Agents

An agent skill and a Python command-line interface (CLI) for people, AI assistants and automation sharing a local project board. A Coracha Labs preview.

A critical release can depend on a lower-priority fix. Kanban4Agents recommends the fix first. It records who owns the work, what needs to happen next and which acceptance checks still need evidence. The release becomes available when the fix reaches `Delivered`.

## Get started

The skill lets an agent manage a board from a conversation. You can also run the same Python commands yourself in a terminal or script. Both use Python 3.11 or newer and the standard library.

### Install in Codex

Paste this request into a **Codex chat** to install the skill from the `v0.1.0-alpha.3` tag.

```text
$skill-installer install https://github.com/corachalabs/kanban4agents/tree/v0.1.0-alpha.3/skills/kanban4agents
```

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
npx skills@1.11.0 add corachalabs/kanban4agents@v0.1.0-alpha.3 --skill kanban4agents --agent codex
```

This installs the skill for Codex in the current project. Use `--list` to inspect the available skills before installing. Only this optional installer needs Node.js.

</details>

### Run from a terminal

The CLI is the Python script bundled with the skill. You can use it without an agent. From the root of a Kanban4Agents checkout, try the offline demo.

```sh
python3 examples/demo.py
```

The demo uses a temporary directory, synthetic evidence and two cards. It shows a refused delivery, an independent review and a newly unblocked release. It makes no network requests.

To preview a board in another project, set `PROJECT` to an existing directory. If you already installed the skill, set `SKILL` to its installed directory instead.

```sh
SKILL="$PWD/skills/kanban4agents"
PROJECT="/path/to/your/project"
python3 "$SKILL/scripts/kanban.py" --root "$PROJECT" init --name "Atlas" --profile software
```

Review the proposed TOML. To write `.kanban4agents.toml`, repeat the same command with `--apply TOKEN` using the returned token. Once configured, you can inspect the board and ask for the next available task.

```sh
python3 "$SKILL/scripts/kanban.py" --root "$PROJECT" board
python3 "$SKILL/scripts/kanban.py" --root "$PROJECT" next
```

Commands return JSON. The [command guide](skills/kanban4agents/references/commands.md) defines a shell shortcut called `k4a` for these examples. Alpha.3 does not install a global `k4a` command. [Issue #15](https://github.com/corachalabs/kanban4agents/issues/15) tracks direct installation from GitHub.

If you use [uv](https://docs.astral.sh/uv/guides/scripts/), you can also run the script directly from the checkout. This example selects Python 3.12 and displays the available commands.

```sh
uv run --python 3.12 skills/kanban4agents/scripts/kanban.py --help
```

Kanban4Agents does not bundle Python. By default, uv can [download a compatible interpreter](https://docs.astral.sh/uv/concepts/python-versions/#disabling-automatic-python-downloads) separately if it cannot find one locally. Pass `--no-python-downloads` to uv to require an existing interpreter.

## Choose a workflow for each card type

A hotfix may skip a planning stage and still need every production check. A research task can require a report and sources on the same board. Try the [sample configuration](examples/card-types.toml) in isolation.

```sh
python3 examples/card_types.py
```

Define named profiles under `[profiles]` and map types to them in `[routing]`. A profile can extend a preset or another named profile. It inherits omitted fields and replaces any list it supplies. Use `profiles` to see the rules for new cards, `create --type hotfix` to select a route and `show ID` to inspect the rules saved on an existing card.

The board keeps its original project settings and shared priority order. You can edit routes and their child profiles for future work without changing existing cards. If upgrading from alpha.1, update every client that shares the board before writing. Older clients cannot read the new board format after the first write.

## Classify a request

Try `python3 examples/classification.py` to compare three modes with simulated proposals and approval. See the [sample TOML](examples/classification.toml) and [command guide](skills/kanban4agents/references/commands.md#classification).

| Mode | Who chooses the type |
| --- | --- |
| `explicit` | A creator supplies a type and reason. |
| `assisted` | An agent or a project rule proposes a type. A human approves the exact preview. |
| `automatic` | The proposal is applied without a separate classification approval unless overridden. |

The skill interprets the type descriptions. The CLI can also classify from optional keywords without a model. Conflicting or missing signals in assisted and automatic modes select the conservative fallback. It must cover the required checks of every configured route. The card and its creation event preserve the decision and justification. Existing projects keep their routing behavior until classification is configured.

## Boundaries of this preview

- The local SQLite board is authoritative. Processes sharing one project directory serialize updates. Separate clones and hosts do not synchronize.
- Mutations require the matching preview token. A conflicting change invalidates pending previews. Repeating an applied request with its original token returns the current card and the original snapshot.
- Human, AI and automation aliases identify participants by convention. The tool checks the presence of evidence and recorded ownership. People remain responsible for verifying identity, permission and evidence.
- The optional GitHub and GitLab adapters read individual issues with an authenticated `gh` or `glab` client. Local delivery never closes an external issue. The tool does not launch agents, queues or deployments.
- Share the TOML if appropriate. Keep the board database private. Review criteria and proofs before recording them because history persists.

## Verify

```sh
python3 -m unittest discover -s tests -v
```

Tests include simultaneous claims, idempotent retries, dependency cycles, handoffs, independent review, inherited profiles, mixed workflows, legacy boards and installing the skill into an unrelated directory. Provider tests use offline fixtures.
