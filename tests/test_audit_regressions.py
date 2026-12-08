import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from claw2manus.cli import convert_all_skills, convert_skill, save_conversion_results
from claw2manus.converter import SkillConverter
from claw2manus.fetcher import SkillFetcher
from claw2manus.validators import ManusSkillValidator


VALID = "---\nname: demo\ndescription: demo\n---\n## Usage\nRun the skill.\n"
ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args, cwd):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "claw2manus.cli", *map(str, args)],
        cwd=cwd, env=env, text=True, capture_output=True,
    )


def response(*, text="", content=b"", json=None):
    result = Mock(text=text, content=content)
    result.json.return_value = json
    return result


def test_default_output_does_not_overwrite_input(tmp_path):
    source = tmp_path / "demo"
    source.mkdir()
    (source / "SKILL.md").write_text(VALID)
    result = run_cli("convert", "./demo/SKILL.md", cwd=tmp_path)
    assert result.returncode == 1
    assert (source / "SKILL.md").read_text() == VALID
    assert not (source / "CONVERSION_REPORT.md").exists()


def test_existing_output_is_not_overwritten(tmp_path):
    source = tmp_path / "demo"
    source.mkdir()
    (source / "SKILL.md").write_text(VALID)
    destination = tmp_path / "out" / "demo"
    destination.mkdir(parents=True)
    (destination / "SKILL.md").write_text("existing")
    result = run_cli("convert", source / "SKILL.md", "--output", tmp_path / "out", cwd=tmp_path)
    assert result.returncode == 1
    assert (destination / "SKILL.md").read_text() == "existing"


def test_batch_names_are_collision_free_and_preserve_existing_output(tmp_path):
    source = tmp_path / "input"
    for relative, marker in (("a-b/c", "first"), ("a/b-c", "second")):
        directory = source / relative
        directory.mkdir(parents=True)
        (directory / "SKILL.md").write_text(VALID + marker)
    existing = tmp_path / "out" / "a-b-c"
    existing.mkdir(parents=True)
    (existing / "SKILL.md").write_text("existing")
    assert convert_all_skills(str(source), str(tmp_path / "out")) == 0
    files = list((tmp_path / "out").glob("*/SKILL.md"))
    assert len(files) == 3
    assert {"existing", "first", "second"} == {
        "existing" if f.read_text() == "existing" else f.read_text().splitlines()[-1]
        for f in files
    }


def test_local_resources_and_translated_files_are_preserved(tmp_path):
    source = tmp_path / "input" / "demo"
    (source / "scripts").mkdir(parents=True)
    (source / "SKILL.md").write_text(VALID + "See `AGENTS.md` and `CLAUDE.md`.\n")
    (source / "scripts" / "run.py").write_bytes(b"print('ok')\n")
    (source / "AGENTS.md").write_text("agent instructions")
    (source / "CLAUDE.md").write_text("behavior")
    assert convert_skill(str(source / "SKILL.md"), str(tmp_path / "out"), False) == 0
    output = tmp_path / "out" / "demo"
    assert (output / "scripts" / "run.py").read_bytes() == b"print('ok')\n"
    assert (output / "subtasks.md").read_text() == "agent instructions"
    assert (output / "soul.md").read_text() == "behavior"
    assert "`subtasks.md`" in (output / "SKILL.md").read_text()


def test_existing_manus_resource_is_not_replaced(tmp_path):
    source = tmp_path / "demo"
    source.mkdir()
    (source / "SKILL.md").write_text(VALID)
    (source / "AGENTS.md").write_text("upstream")
    (source / "subtasks.md").write_text("existing manus")
    convert_skill(str(source / "SKILL.md"), str(tmp_path / "out"), False)
    assert (tmp_path / "out" / "demo" / "subtasks.md").read_text() == "existing manus"


def test_broken_manus_symlink_is_not_followed(tmp_path):
    source = tmp_path / "demo"
    source.mkdir()
    (source / "SKILL.md").write_text(VALID)
    (source / "CLAUDE.md").write_text("behavior")
    outside = tmp_path / "outside"
    (source / "soul.md").symlink_to(outside)
    convert_skill(str(source / "SKILL.md"), str(tmp_path / "out"), False)
    assert not outside.exists()
    assert (tmp_path / "out" / "demo" / "soul.md").is_symlink()


def test_source_skill_symlink_is_not_followed_when_input_has_another_name(tmp_path):
    source = tmp_path / "demo"
    source.mkdir()
    (source / "input.md").write_text(VALID)
    outside = tmp_path / "outside"
    outside.write_text("do not overwrite")
    (source / "SKILL.md").symlink_to(outside)
    assert convert_skill(str(source / "input.md"), str(tmp_path / "out"), False) == 0
    assert outside.read_text() == "do not overwrite"
    assert not (tmp_path / "out" / "demo" / "SKILL.md").is_symlink()


@pytest.mark.parametrize("path", [".", "../escape", "/absolute", "scripts/../../escape", "scripts\\escape", "C:/escape", "SKILL.md", "skill.md"])
def test_remote_resource_paths_cannot_escape_output(tmp_path, path):
    with pytest.raises(ValueError):
        save_conversion_results(str(tmp_path / "out"), "demo", VALID, [], resources={path: b"bad"})
    assert not (tmp_path / "escape").exists()
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("file_content", ["", "not frontmatter", "---\n- item\n---\n## Usage\n"])
def test_invalid_validation_returns_nonzero(tmp_path, file_content):
    path = tmp_path / "bad.md"
    path.write_text(file_content)
    assert run_cli("validate", path, cwd=tmp_path).returncode == 1


def test_missing_validation_target_returns_nonzero(tmp_path):
    assert run_cli("validate", tmp_path / "missing", cwd=tmp_path).returncode == 1


def test_valid_validation_returns_zero(tmp_path):
    path = tmp_path / "SKILL.md"
    path.write_text(VALID)
    assert run_cli("validate", path, cwd=tmp_path).returncode == 0


def test_failed_fetch_returns_nonzero(monkeypatch, tmp_path):
    from claw2manus.cli import fetch_and_convert_skill
    monkeypatch.setattr(SkillFetcher, "fetch_skill", lambda self, identifier: (None, None))
    assert fetch_and_convert_skill("missing", str(tmp_path)) == 1


def test_fetched_skill_saves_supporting_files(monkeypatch, tmp_path):
    from claw2manus.cli import fetch_and_convert_skill
    monkeypatch.setattr(SkillFetcher, "fetch_skill", lambda self, identifier: (VALID + "Read `AGENTS.md`.\n", "demo"))
    monkeypatch.setattr(SkillFetcher, "fetch_related_files", lambda self: {"AGENTS.md": b"instructions", "scripts/run.py": b"script"})
    assert fetch_and_convert_skill("demo", str(tmp_path)) == 0
    assert (tmp_path / "demo" / "subtasks.md").read_text() == "instructions"
    assert (tmp_path / "demo" / "scripts" / "run.py").read_bytes() == b"script"


def test_failed_supporting_file_download_is_reported(monkeypatch, tmp_path):
    from claw2manus.cli import fetch_and_convert_skill
    monkeypatch.setattr(SkillFetcher, "fetch_skill", lambda self, identifier: (VALID, "demo"))
    def fail(self):
        raise ValueError("unavailable")
    monkeypatch.setattr(SkillFetcher, "fetch_related_files", fail)
    assert fetch_and_convert_skill("demo", str(tmp_path)) == 1
    assert "supporting files" in (tmp_path / "demo" / "CONVERSION_REPORT.md").read_text()


@pytest.mark.parametrize("frontmatter", ["", "- item", "hello", "name: 123\ndescription: test", "123: value"])
def test_bad_frontmatter_reports_error_without_crashing(frontmatter):
    converter = SkillConverter()
    content = f"---\n{frontmatter}\n---\n## Usage\n"
    result, report = converter.convert(content)
    assert result == content
    assert converter.conversion_failed
    assert report


def test_bad_conversion_does_not_write_output(tmp_path):
    source = tmp_path / "demo"
    source.mkdir()
    (source / "SKILL.md").write_text("not a skill")
    result = run_cli("convert", source / "SKILL.md", "--output", tmp_path / "out", cwd=tmp_path)
    assert result.returncode == 1
    assert not (tmp_path / "out" / "demo").exists()


def test_conversion_validation_error_returns_nonzero(tmp_path):
    source = tmp_path / "demo"
    source.mkdir()
    (source / "SKILL.md").write_text(VALID.replace("description: demo", 'description: "<invalid>"'))
    result = run_cli("convert", source / "SKILL.md", "--output", tmp_path / "out", cwd=tmp_path)
    assert result.returncode == 1
    assert (tmp_path / "out" / "demo" / "CONVERSION_REPORT.md").exists()


def test_tool_replacement_only_matches_complete_identifiers():
    converter = SkillConverter()
    body = converter._transform_body("sessions_list my_sessions_list_backup sessions_list2")
    assert "Manus: Use" in body
    assert "my_sessions_list_backup" in body
    assert "sessions_list2" in body


@pytest.mark.parametrize("body", ["This is a usage example.", "```md\n## Usage\n```", "## Misusage"])
def test_required_heading_is_not_prose_or_fenced_code(body):
    errors = ManusSkillValidator.validate_manus_skill(VALID.split("## Usage")[0] + body)
    assert any("usage-related section" in error for error in errors)


@pytest.mark.parametrize("body", ["## Usage", "### How To Use ###", "Prerequisites\n-------------"])
def test_required_heading_accepts_markdown_headings(body):
    assert not ManusSkillValidator.validate_manus_skill(VALID.split("## Usage")[0] + body)


def test_http_raw_url_never_sends_github_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as get:
        assert fetcher.fetch_skill("http://raw.githubusercontent.com/a/b/main/demo/SKILL.md") == (None, None)
        assert fetcher.fetch_skill_from_raw_github_url("http://raw.githubusercontent.com/a/b/main/demo/SKILL.md") is None
        get.assert_not_called()


def test_anonymous_name_discovery_uses_public_file_api(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get", return_value=response(text=VALID)) as get:
        assert fetcher.fetch_skill("demo") == (VALID, "demo")
        assert get.call_count == 1
        assert get.call_args.kwargs["params"] == {"path": "SKILL.md"}


def test_ambiguous_clawhub_slug_is_not_resolved_to_an_arbitrary_author(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fetcher = SkillFetcher()
    ambiguous = response()
    ambiguous.status_code = 409
    with patch("claw2manus.fetcher.requests.get", return_value=ambiguous) as get:
        assert fetcher.fetch_skill("demo") == (None, None)
        assert get.call_count == 1


def test_github_discovery_requires_an_exact_unambiguous_path():
    fetcher = SkillFetcher()
    unrelated = {"path": "skills/other/not-demo/SKILL.md"}
    exact = {"path": "skills/alice/demo/SKILL.md"}
    with patch("claw2manus.fetcher.requests.get", return_value=response(json={"items": [unrelated, exact]})):
        assert fetcher.discover_author_via_github("demo") == "alice"
    ambiguous = {"path": "skills/bob/demo/SKILL.md"}
    with patch("claw2manus.fetcher.requests.get", return_value=response(json={"items": [exact, ambiguous]})):
        assert fetcher.discover_author_via_github("demo") is None


def test_clawhub_related_files_use_version_inventory():
    fetcher = SkillFetcher()
    fetcher._resource_source = ("clawhub", "demo", "alice")
    answers = [
        response(json={"latestVersion": {"version": "1.0.0"}}),
        response(json={"version": {"files": [{"path": "SKILL.md"}, {"path": "scripts/run.py"}]}}),
        response(content=b"print('ok')"),
    ]
    with patch("claw2manus.fetcher.requests.get", side_effect=answers) as get:
        assert fetcher.fetch_related_files() == {"scripts/run.py": b"print('ok')"}
        assert get.call_args.kwargs["params"] == {"ownerHandle": "alice", "path": "scripts/run.py", "version": "1.0.0"}


def test_clawhub_related_files_reject_mismatched_skill_version():
    fetcher = SkillFetcher()
    fetcher._resource_source = ("clawhub", "demo", None)
    fetcher._source_skill_digest = "original"
    answers = [
        response(json={"latestVersion": {"version": "1.0.0"}}),
        response(json={"version": {"files": [{"path": "SKILL.md", "sha256": "changed"}]}}),
    ]
    with patch("claw2manus.fetcher.requests.get", side_effect=answers):
        with pytest.raises(ValueError, match="changed"):
            fetcher.fetch_related_files()


def test_github_related_files_include_nested_resources():
    fetcher = SkillFetcher()
    fetcher._resource_source = ("github", "https://raw.githubusercontent.com/a/b/main/demo/SKILL.md")
    answers = [
        response(json=[{"path": "demo/SKILL.md", "type": "file"}, {"path": "demo/scripts", "type": "dir"}]),
        response(json=[{"path": "demo/scripts/run.py", "type": "file", "download_url": "https://raw.githubusercontent.com/a/b/main/demo/scripts/run.py"}]),
        response(content=b"print('ok')"),
    ]
    with patch("claw2manus.fetcher.requests.get", side_effect=answers):
        assert fetcher.fetch_related_files() == {"scripts/run.py": b"print('ok')"}


def test_github_related_files_reject_untrusted_download_host():
    fetcher = SkillFetcher()
    fetcher._resource_source = ("github", "https://raw.githubusercontent.com/a/b/main/demo/SKILL.md")
    listing = response(json=[{"path": "demo/run.py", "type": "file", "download_url": "https://evil.test/run.py"}])
    with patch("claw2manus.fetcher.requests.get", return_value=listing):
        with pytest.raises(ValueError, match="Unsafe GitHub"):
            fetcher.fetch_related_files()
