# Operating the board

Use the installed skill directory as `SKILL` and the target project as `PROJECT`. Example for a POSIX shell

```sh
k4a() { python3 "$SKILL/scripts/kanban.py" --root "$PROJECT" "$@"; }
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

- `profiles` shows the default and available types for new cards. In the example, `--type research` selects `study`. Type names are exact routing keys. An unknown or repeated type fails. Without `--type`, creation uses `routing.default` or falls back to `project.profile`.
- Each profile can extend one preset or named parent. Omitted fields inherit. An explicit `stages` or `required` list replaces the entire inherited list. An empty `required` removes profile gates. Card acceptance criteria always apply. A standalone profile supplies both lists. Unknown parents, cycles and names that shadow presets are refused.
- The project can use a named profile as its base. Explicit `workflow.stages` and `delivery.required` apply to that base and flow to children unless overridden. Priorities are shared across the board.
- Creation records the chosen `type`, `profile`, `stages` and `required` on the card. They remain fixed through handoffs and future routing edits. Inspect them in the creation preview and later with `show ID`. A `null` type means the default was used.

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
