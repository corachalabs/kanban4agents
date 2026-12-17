# Operating the board

With the installed `k4a` command, run these examples from the project directory.
Use `k4a --root /path/to/project` before the subcommand to work elsewhere.

If you only have the skill, set `SKILL` to its directory and `PROJECT` to the target
project. Define this shortcut in a POSIX shell to run the same examples.

```sh
k4a() { python3 "$SKILL/scripts/kanban.py" --root "$PROJECT" "$@"; }
```

Preview a new board with either setup.

```sh
k4a --help
k4a init --name "Atlas" --profile minimal
```

Every mutation returns a JSON preview with `applied: false` and a token. Inspect the preview. To apply an authorized change, append `--apply` and the exact token from that command. For example, after putting the returned value in `TOKEN`

```sh
k4a init --name "Atlas" --profile minimal --apply "$TOKEN"
```

Every mutation below is also shown in preview form. Apply each authorized step before previewing the next. Commands return JSON on stdout and report errors on stderr with nonzero status.

## Inspect and plan

```sh
k4a board --all
k4a create "Sort dates" --actor human:pat --priority P1 --accept "Oldest date first" --next "Add a regression test"
k4a show 1
k4a next
k4a claim 1 --actor ai:builder
k4a move 1 Ready --actor ai:builder
k4a move 1 Doing --actor ai:builder --next "Verify the order"
k4a prove 1 A1 "Dates 2025 and 2024 sorted as 2024 then 2025 in run 47" --actor ai:builder
k4a deliver 1 --actor ai:builder
```

`board` lists open cards. `show` includes the request history, owner, next action, pending dependencies and missing evidence. The first configured priority ranks highest. Ties use ascending local ID. An omitted priority defaults to the lowest. The first stage is the intake stage and the last is the required stage for `deliver`. Forward movement is one stage at a time. Delivery removes the stage and makes the card immutable.

## Interruptions and dependencies

```sh
k4a plan 3 --actor human:pat --priority P0 --depends-on 1 2
k4a block 3 --actor human:pat --reason "Missing sample" --until "Sample received"
k4a unblock 3 --actor human:pat --reason "Sample attached in issue 29"
k4a handoff 3 --actor human:pat --to bot:checks --next "Verify the sample"
```

These examples assume card 3 exists and Pat owns it. `--depends-on` replaces the entire list. Use `--clear-dependencies` only for an authorized removal. Cycles and unknown IDs are refused. Blockers are independent of dependencies. While blocked, planning and a handoff are possible, but claiming, moving, proving and delivery are not. Changing dependencies or moving backwards clears current evidence and preserves history.

## Profiles and proof

| Profile | Stages after Backlog, Ready, Doing | Required gates |
| --- | --- | --- |
| minimal | None | None |
| software | Review, Testing | tests, review |
| open-source | Review, Testing | tests, review, integration, documentation |
| production | Review, Testing, Release | tests, review, integration, documentation, production, cleanup |

Each card needs evidence for every criterion (`A1`, `A2`, in creation order) in all profiles. Use a gate's exact name with the `gate:` prefix. For instance

```sh
k4a prove 2 gate:tests "All 14 tests passed in run 17 on revision 732a1ef" --actor ai:builder
k4a prove 2 gate:review "Approved revision 732a1ef in review 49" --actor human:reviewer
```

Only `gate:review` has special independence rules. Its reviewer cannot be a current or previous owner. Assigning the reviewer to the card or revising acceptance evidence invalidates that review. Distinct aliases cannot establish that two actors are different people. Check this separately. There is no automatic exemption for missing evidence.

An outstanding review already prevents delivery. If the owner explicitly blocked the card while waiting for an external decision, the owner first clears the blocker when the decision arrives. The reviewer can then record approval. Clearing a blocker never counts as proof.

## Card types and inheritance

These settings can be added to a project TOML. Here an urgent fix keeps all production gates while shortening the path to release. A study requires a report and sources. A survey adds a drafting stage to that study workflow.

```toml
[profiles.hotfix]
extends = "production"
stages = ["Backlog", "Doing", "Testing", "Release"]

[profiles.study]
extends = "minimal"
required = ["report", "sources"]

[profiles.survey]
extends = "study"
stages = ["Backlog", "Ready", "Doing", "Draft"]

[routing]
default = "production"
bug = "hotfix"
research = "study"
poll = "survey"
```

```sh
k4a profiles
k4a create "Compare indexes" --type research --actor human:pat --accept "Latency compared" --next "Run benchmark"
```

- `profiles` shows the default and available types for new cards. In the example, `--type research` selects `study`. Type names are exact routing keys. An unknown or repeated type fails. Without a classification policy, omitting `--type` selects `routing.default` or the project profile.
- Each profile can extend one preset or named parent. Omitted fields inherit. An explicit `stages` or `required` list replaces the entire inherited list. An empty `required` removes profile gates. Card acceptance criteria always apply. A standalone profile supplies both lists. Unknown parents, cycles and names that shadow presets are refused.
- The project can use a named profile as its base. Explicit `workflow.stages` and `delivery.required` apply to that base and flow to children unless overridden. Priorities are shared across the board.
- Creation records the chosen `type`, `profile`, `stages` and `required` on the card. They remain fixed through handoffs and future routing edits. A `null` type can mean a legacy default or a classification fallback. Inspect the decision in the creation preview and later with `show ID`.

## Classification

Enable one mode in the project TOML. This example is a complete configuration.

```toml
[project]
name = "Atlas"
profile = "software"

[classification]
mode = "assisted"
fallback = "production"
allow_override = false

[types.docs]
profile = "minimal"
description = "Changes confined to documentation."
keywords = ["user guide", "manual"]

[types.fix]
profile = "production"
description = "Changes to a deployed service."
keywords = ["deploy", "live service"]
```

Run `k4a profiles` to inspect the effective rules. An existing `[routing]` entry can supply the profile for a type. If both tables specify a profile, they must agree. Each `[types.NAME]` needs a description for the agent. Keywords are optional.

| Mode | Creation decision | Human approval |
| --- | --- | --- |
| `explicit` | Declare `--type docs --reason "Only README examples change"` | No extra classification approval |
| `assisted` | Propose `--suggest docs --reason "Only README examples change"` or flag ambiguity | Always required |
| `automatic` | Same proposal or ambiguity flags as assisted | Required for overrides |

For example, preview an assisted proposal.

```sh
k4a create "Correct the user guide" --actor ai:ember --suggest docs \
  --reason "Only the example date changes" --accept "ISO date shown" --next "Check example"
```

When `confirmation_required` is true, show the proposal to the human first. After approval, repeat the exact command and append `--apply "$TOKEN" --confirmed-by human:pat`, using the actual approver's alias. The approver must differ from the creator. A changed reason, type, configuration or board state requires a fresh preview and approval. For retries, keep the same token and approver. Local aliases record attestations and do not authenticate people.

**Safeguard.** For uncertain work, use `--ambiguous --reason "The request may change both the guide and the service"`. Assisted and automatic modes use the configured fallback profile when the agent reports uncertainty, keyword rules identify multiple types, the proposal conflicts with a rule, or no signal identifies a type. Assisted fallback still requires confirmation. Unknown type names and unexplained proposals fail.

The fallback supplies the stages and must include every required gate from the project base, default route and declared types. If a specialist profile adds a gate such as `audit`, define a fallback that includes it along with the other gates. The CLI reports missing gates at configuration load. The project selects the stage order.

**Without an agent.** In assisted or automatic mode, omit the proposal and reason to rely on keywords alone. The CLI matches case-insensitive, whole literal words or phrases in the title and acceptance criteria. One matching type wins. Its matching terms appear in the decision. Descriptions guide an agent and never trigger a model call from the CLI.

**Corrections.** In assisted or automatic mode, set `allow_override = true` to permit an explicit correction of a clear proposal. Include both `--override-type fix` and `--override-reason "The endpoint also changes"` when previewing. The corrected decision needs independent human approval even in automatic mode. A fallback cannot be overridden. Clarify the scope and make a fresh proposal instead.

**History.** `show ID` returns the decision on the card and the original creation event, with actor, mode, source, proposed and final types, profile, reason, matches, fallback, override and approver. The event also includes the recording time. Keep reasons concise and safe to retain. Review the project ignore rules before committing any changes to a repository containing board data.

## Project settings and issue sources

`init` writes explicit configuration. Customize the TOML before the first applied card. Explicit values override profile defaults. To use a custom flow, write a file like this one

```toml
[project]
name = "Studio"
profile = "custom"

[workflow]
stages = ["Inbox", "Editing", "Proofing"]
priorities = ["Urgent", "Normal"]

[delivery]
required = ["proofread"]
```

For external references, set `provider = "github"` and `repository = "owner/repo"` in the project table, or choose `"gitlab"` and a namespace/project path. The equivalent init options are `--provider` and `--repository`. Use the usual authenticated `gh` or `glab` CLI. `issue 29` performs a read on github.com or gitlab.com. `create ... --issue 29` adds a local reference using a number you verified. It makes no network request. No synchronization or remote writes occur.

The first card pins the project identity, provider, priority order and resolved base profile. Change `[routing]` and other profiles for future cards while keeping that base intact. Cards created before type support retain the original project rules even when a new default is set. Upgrade all clients sharing the board before writing. The first write prevents older clients from applying the wrong rules.

Keep the project config and the local `.kanban4agents/board.sqlite3` together for recovery. Separate clones have separate boards. Use one trusted local filesystem. The SQLite write lock protects cooperating processes, not hostile actors. Each applied event invalidates all older pending previews. An identical replay returns `replayed: true`, the original snapshot and the current card. Never store secrets in arguments or evidence.
