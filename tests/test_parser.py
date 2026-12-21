"""Check the requests the CLI builds for previewing card changes."""

import pytest

from kanban4agents.cli import parser


@pytest.mark.parametrize(
    ("operation", "options", "fields"),
    [
        ("plan", ["--priority", "P1"], {"priority": "P1"}),
        ("plan", ["--depends-on", "2", "3"], {"depends_on": [2, 3]}),
        ("plan", ["--clear-dependencies"], {"clear_dependencies": True}),
        (
            "handoff",
            ["--to", "ai:dev", "--next", "Test"],
            {"to": "ai:dev", "next": "Test"},
        ),
        (
            "block",
            ["--reason", "Review", "--until", "Approved"],
            {"reason": "Review", "until": "Approved"},
        ),
        ("unblock", ["--reason", "Approved"], {"reason": "Approved"}),
    ],
)
def test_preview_omits_unspecified_options(tmp_path, operation, options, fields):
    args = parser().parse_args(
        ["--root", str(tmp_path), operation, "1", "--actor", "human:pat", *options]
    )
    assert vars(args) == {
        "root": tmp_path,
        "op": operation,
        "id": 1,
        "actor": "human:pat",
        **fields,
    }
