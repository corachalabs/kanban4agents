# Contributing to Kanban4Agents

Anyone can [open an issue](https://github.com/corachalabs/kanban4agents/issues)
to report a bug or propose a change. Search existing issues first.

- For a bug, include the version or revision, how you installed the tool,
  the smallest example that reproduces the problem and the expected and
  actual results. Use synthetic cards and remove private project data.
- For a proposal, explain what you are trying to do and how the change
  would help. A short example is enough.

Maintainers decide what to prioritize, review and merge. We cannot
guarantee a reply, review, acceptance or individual support. There are
no response or review deadlines.

## Pull requests

Only repository collaborators can open pull requests for now. Please wait
for a maintainer to agree on the scope in an issue before writing a patch
for this repository. An issue or invitation alone does not grant access.

Collaborators should link the agreed issue, keep the change focused and
follow the [development instructions](README.md#develop-and-verify). Include
the results of relevant checks, address failures and respond to review
feedback. Explain any impact on the CLI, standalone skill or existing boards.

These rules govern contributions to this repository. The
[AGPL-3.0-only license](LICENSE) governs the software. See the Coracha Labs
[contribution policy](https://github.com/corachalabs/corachalabs.github.io/blob/fadfdc64f61aa2bbe414510e3aa4e4d59e318f2a/docs/decisions/contributions.md)
and [licensing decision](https://github.com/corachalabs/corachalabs.github.io/blob/fadfdc64f61aa2bbe414510e3aa4e4d59e318f2a/docs/decisions/licensing.md).

## Boy Scout Rule

Before committing, people and agents must consider whether a small
improvement would help the next reader of the code or tests they touch.
Use your judgment. Include it only if it fits the agreed issue, preserves
behavior and is easy to verify. If it makes the PR harder to review,
leave it out.

For example, when extending `k4a show`, you might extract the code that
reads a card's history. Check that existing calls return the same data
and leave the board unchanged. Explain the extraction in the PR if it
helps the reviewer. Leave a redesign of the other commands for a separate
issue.
