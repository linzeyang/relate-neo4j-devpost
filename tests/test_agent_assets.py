"""
test_agent_assets.py
"""

import json
from pathlib import Path
from typing import Any

ROOT: Path = Path(__file__).parent.parent


def test_mcp_config_points_at_committed_store():
    cfg: dict[str, Any] = json.loads(
        ROOT.joinpath(".mcp.json").read_text(encoding="utf-8")
    )["mcpServers"]["cxray"]

    assert "--read-only" in cfg["args"] and "store/cpython.rl" in " ".join(cfg["args"])
    assert cfg["command"] == "relate"


def test_skill_states_the_limits():
    text: str = ROOT.joinpath("skill/SKILL.md").read_text(encoding="utf-8")

    for needle in (
        "100 rows",
        "LIMIT",
        "--read-only",
        "1.6.0",
        "out_of_scope",
        "file",
        "line",
    ):
        assert needle in text
