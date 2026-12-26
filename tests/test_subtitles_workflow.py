"""The Claude token's job runs nothing that was not pinned.

A package released a minute ago runs with whatever its job can reach. So the
speech recognition, with its large unpinned tree, has a job without the token,
and the agent's CLI is the one the pinned action installs for itself.
"""

import os
import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "subtitles.yml"
JOBS = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]


def _text(job):
    return yaml.safe_dump(job, width=10_000)


def _holding_token():
    return {name: job for name, job in JOBS.items() if job.get("environment") or "secrets." in _text(job)}


def test_one_job_holds_the_token():
    assert list(_holding_token()) == ["subtitles"]


def test_the_token_job_installs_no_package():
    runs = "\n".join(step.get("run", "") for step in JOBS["subtitles"]["steps"])
    assert not re.search(r"\b(pip3?|uv|bun|npm|npx|brew|apt|apt-get|curl|wget)\b", runs)


def test_the_token_job_restores_no_cache():
    # Another job, with unpinned packages, could have written it.
    assert not [s for s in JOBS["subtitles"]["steps"] if s.get("uses", "").startswith("actions/cache")]


def test_the_agent_is_the_pinned_actions_own():
    [agent] = [s for s in JOBS["subtitles"]["steps"] if s.get("uses", "").startswith("anthropics/")]
    assert re.fullmatch(r"anthropics/claude-code-action@[0-9a-f]{40}", agent["uses"])
    assert not [key for key in agent["with"] if key.startswith("path_to_")]
    assert agent["env"]["DISABLE_AUTOUPDATER"] == "1"


def test_the_checkouts_beside_the_agent_keep_no_token():
    checkouts = [s for s in JOBS["subtitles"]["steps"] if s.get("uses", "").startswith("actions/checkout")]
    assert checkouts
    assert all(s["with"]["persist-credentials"] is False for s in checkouts)


def test_the_agents_job_gets_the_files_the_prompt_names():
    [upload] = [s for s in JOBS["cues"]["steps"] if s.get("uses", "").startswith("actions/upload-artifact")]
    [download] = [s for s in JOBS["subtitles"]["steps"] if s.get("uses", "").startswith("actions/download-artifact")]
    assert upload["with"]["name"] == download["with"]["name"]
    assert download["with"]["path"] == JOBS["subtitles"]["env"]["WORK"]
    sent = {Path(line).name for line in upload["with"]["path"].splitlines()}
    prompt = (WORKFLOW.parent.parent.parent / "templates" / "help_subtitles_prompt.md").read_text(encoding="utf-8")
    inputs = prompt.split("## Input")[1].split("## Output")[0]
    assert sent == set(re.findall(r"^- `(\w+\.json)`", inputs, re.M))


def test_one_failed_recording_does_not_stop_the_others():
    assert JOBS["subtitles"]["needs"] == ["discover", "cues"]
    assert "!cancelled()" in JOBS["subtitles"]["if"]


def test_the_interface_strings_are_read_from_the_file_the_portal_keeps_them_in():
    # The same path that test_ui_strings_read_the_real_portal reads.
    path = "site/js/i18n_strings.js"
    [portal] = [s for s in JOBS["cues"]["steps"] if (s.get("with") or {}).get("path") == "portal"]
    assert path in portal["with"]["sparse-checkout"].split()
    runs = "\n".join(s.get("run", "") for s in JOBS["cues"]["steps"])
    assert re.findall(r"--strings (\S+)", runs) == [f"portal/{path}"]


@pytest.mark.skipif(not Path("portal/glossary").exists() and not os.environ.get("CI"), reason="no portal checkout")
def test_the_portal_files_the_prompt_names_hold_what_it_says():
    prompt = (WORKFLOW.parent.parent.parent / "templates" / "help_subtitles_prompt.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`(portal/[\w./]+)`", prompt)) - {"portal/"}
    assert len(named) == 2
    # Not a stub that points to another file: the agent reads what it is told to.
    assert all(Path(name).stat().st_size > 1000 for name in named), named
