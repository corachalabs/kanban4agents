# Kanban4Agents

An agent skill and a Python CLI for people, AI assistants and automation sharing a local project board. A Coracha Labs preview.

A critical release can depend on a lower-priority fix. Kanban4Agents recommends the fix first. It records who owns the work, what needs to happen next and which acceptance checks still need evidence. The release becomes available when the fix reaches `Delivered`.

## Try it locally

Use Python 3.11 or newer. The local workflow uses only the standard library. Run the demonstration from the repository root

```sh
python3 examples/demo.py
```

The demo uses a temporary directory, synthetic evidence and two cards. It shows a refused delivery, an independent review and a newly unblocked release. It makes no network requests.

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

## Use it in another project

Copy the entire [skill folder](skills/kanban4agents) into your agent's skill directory under the name `kanban4agents`. The same directory also works directly as a standalone CLI. To preview initialization from this checkout

```sh
SKILL="$PWD/skills/kanban4agents"
PROJECT="/path/to/your/project"
python3 "$SKILL/scripts/kanban.py" --root "$PROJECT" init --name "Atlas" --profile software
```

Review the proposed TOML. Append `--apply TOKEN` with the returned token to write it. Set the base profile and overrides before creating cards. The [command guide](skills/kanban4agents/references/commands.md) covers inheritance, routing, ownership, blockers and delivery.

For an installed skill, try this request

> Use $kanban4agents to show the highest-priority available task and explain why the other cards are waiting. Leave the board unchanged.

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
