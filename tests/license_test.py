"""The skill can be installed without the rest of the repository."""

from pathlib import Path


def test_standalone_skill_includes_the_project_license():
    root = Path(__file__).resolve().parents[1]
    skill = root / "skills" / "kanban4agents"
    assert (skill / "LICENSE").read_bytes() == (root / "LICENSE").read_bytes()
