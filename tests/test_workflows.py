"""Every workflow file must parse: GitHub fails an unparseable one on every push and never runs it
(os-core shipped three with a bare ': ' in a run line)."""
from pathlib import Path

import pytest
import yaml

WF = sorted((Path(__file__).resolve().parents[1] / ".github" / "workflows").glob("*.yml"))


@pytest.mark.parametrize("path", WF, ids=lambda p: p.name)
def test_workflow_parses(path):
    spec = yaml.safe_load(path.read_text())
    assert isinstance(spec, dict) and spec.get(True) and spec.get("jobs"), f"{path.name} has no triggers or jobs"
