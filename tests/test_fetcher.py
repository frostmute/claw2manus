import urllib.parse
from unittest.mock import MagicMock, patch

import pytest

from claw2manus.fetcher import RequestException, SkillFetcher, _quote_path_segment

# --- Escaping / injection tests (from original PR) ---


@pytest.mark.parametrize(
    "author,name",
    [
        ("user/repo", "skill#name"),
        ("..", ".."),
    ],
)
def test_fetch_skill_from_github_escaping(author, name):
    fetcher = SkillFetcher()
    expected_author = _quote_path_segment(author)
    expected_name = _quote_path_segment(name)
    expected_url = (
        "https://raw.githubusercontent.com/openclaw/skills/main/skills/"
        f"{expected_author}/{expected_name}/SKILL.md"
    )

    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_get.return_value = MagicMock(status_code=200, text="content")
        fetcher.fetch_skill_from_github(author, name)

        mock_get.assert_called_once_with(expected_url, timeout=(3.05, 10))


def test_fetch_skill_from_clawhub_website_escaping():
    fetcher = SkillFetcher()
    name = "skill name?"
    expected_name = _quote_path_segment(name)
    expected_url = f"https://clawhub.ai/api/v1/skills/{expected_name}/file"

    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_get.return_value = MagicMock(status_code=200, text="<html></html>")
        fetcher.fetch_skill_from_clawhub_website(name)

        mock_get.assert_called_once_with(expected_url, params={"path": "SKILL.md"}, timeout=(3.05, 10))


def test_discover_author_via_github_escaping():
    fetcher = SkillFetcher()
    name = "skill/name"
    quoted_name = _quote_path_segment(name)
    expected_url = SkillFetcher.GITHUB_SEARCH_API_URL.format(name=quoted_name)

    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock(status_code=200)
        mock_response.json.return_value = {"total_count": 0}
        mock_get.return_value = mock_response
        fetcher.discover_author_via_github(name)

        mock_get.assert_called_once()
        args, kwargs = mock_get.call_args
        assert args[0] == expected_url
        assert kwargs["timeout"] == (3.05, 10)


def test_raw_github_url_from_nested_raw_path():
    fetcher = SkillFetcher()
    raw_url = (
        "https://raw.githubusercontent.com/Xquik-dev/tweetclaw/master/"
        "skills/tweetclaw/SKILL.md"
    )

    assert fetcher._raw_github_url_from_identifier(raw_url) == (raw_url, "tweetclaw")


def test_raw_github_url_from_blob_path():
    fetcher = SkillFetcher()

    assert fetcher._raw_github_url_from_identifier(
        "https://github.com/Xquik-dev/tweetclaw/blob/master/skills/tweetclaw/SKILL.md"
    ) == (
        "https://raw.githubusercontent.com/Xquik-dev/tweetclaw/master/skills/tweetclaw/SKILL.md",
        "tweetclaw",
    )


def test_raw_github_url_from_blob_path_quotes_segments():
    fetcher = SkillFetcher()

    assert fetcher._raw_github_url_from_identifier(
        "https://github.com/org name/repo/blob/main/skills/tweet claw/SKILL.md"
    ) == (
        "https://raw.githubusercontent.com/"
        f"{urllib.parse.quote('org name', safe='')}/repo/main/skills/"
        f"{urllib.parse.quote('tweet claw', safe='')}/SKILL.md",
        "tweet claw",
    )
    assert fetcher._raw_github_url_from_identifier(
        "https://github.com/org%20name/repo/blob/main/skills/tweet%20claw/SKILL.md"
    )[0] == (
        "https://raw.githubusercontent.com/org%20name/repo/main/skills/tweet%20claw/SKILL.md"
    )


# --- Functional tests ---


def test_fetch_skill_from_github_success():
    fetcher = SkillFetcher()
    expected_url = SkillFetcher.CLAW_HUB_RAW_GITHUB_URL.format(
        author=_quote_path_segment("author1"),
        name=_quote_path_segment("skill1"),
    )
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.text = "test skill content"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        content = fetcher.fetch_skill_from_github("author1", "skill1")
        assert content == "test skill content"
        mock_get.assert_called_once_with(expected_url, timeout=(3.05, 10))


def test_fetch_skill_from_github_failure():
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_get.side_effect = RequestException("Network error")

        content = fetcher.fetch_skill_from_github("author1", "skill1")
        assert content is None


def test_fetch_skill_from_raw_github_url_success():
    fetcher = SkillFetcher()
    raw_url = "https://raw.githubusercontent.com/org/repo/main/skills/demo/SKILL.md"
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.text = "raw skill content"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        content = fetcher.fetch_skill_from_raw_github_url(raw_url)
        assert content == "raw skill content"
        mock_get.assert_called_once_with(raw_url, timeout=(3.05, 10))


def test_fetch_skill_from_raw_github_url_failure():
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_get.side_effect = RequestException("Network error")

        content = fetcher.fetch_skill_from_raw_github_url(
            "https://raw.githubusercontent.com/org/repo/main/skills/demo/SKILL.md"
        )
        assert content is None


def test_fetch_skill_from_clawhub_website_success_markdown():
    fetcher = SkillFetcher()
    expected_url = SkillFetcher.CLAW_HUB_FILE_API_URL.format(
        name=_quote_path_segment("skill1")
    )
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.text = "---\nname: skill1\n---\n## Usage\ncontent"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        content = fetcher.fetch_skill_from_clawhub_website("skill1")
        assert content == mock_response.text
        mock_get.assert_called_once_with(expected_url, params={"path": "SKILL.md"}, timeout=(3.05, 10))


def test_fetch_skill_from_clawhub_website_owner():
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.text = "test content"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        content = fetcher.fetch_skill_from_clawhub_website("skill1", owner="@alice")
        assert content == "test content"
        assert mock_get.call_args.kwargs["params"] == {"path": "SKILL.md", "ownerHandle": "alice"}


def test_fetch_skill_from_clawhub_website_failure():
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_get.side_effect = RequestException("Network error")

        content = fetcher.fetch_skill_from_clawhub_website("skill1")
        assert content is None


def test_discover_author_via_github_success():
    fetcher = SkillFetcher()
    quoted = _quote_path_segment("skill2")
    expected_url = SkillFetcher.GITHUB_SEARCH_API_URL.format(name=quoted)
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "total_count": 1,
            "items": [{"path": "skills/author2/skill2/SKILL.md"}],
        }
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        author = fetcher.discover_author_via_github("skill2")
        assert author == "author2"
        mock_get.assert_called_once()
        args, kwargs = mock_get.call_args
        assert args[0] == expected_url
        assert kwargs["timeout"] == (3.05, 10)
        assert kwargs["headers"]["User-Agent"] == "claw2manus"


def test_discover_author_via_github_not_found():
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.json.return_value = {"total_count": 0, "items": []}
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        author = fetcher.discover_author_via_github("skill2")
        assert author is None


def test_discover_author_via_github_exception():
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_get.side_effect = RequestException("Some error")

        author = fetcher.discover_author_via_github("skill2")
        assert author is None


def test_fetch_skill_with_github_url():
    fetcher = SkillFetcher()
    raw_url = (
        "https://raw.githubusercontent.com/openclaw/skills/main/skills/author3/"
        "skill3/SKILL.md"
    )
    with patch.object(
        fetcher, "fetch_skill_from_raw_github_url", return_value="github content"
    ) as mock_fetch:
        content, name = fetcher.fetch_skill(raw_url)
        assert content == "github content"
        assert name == "skill3"
        mock_fetch.assert_called_once_with(raw_url)


def test_fetch_skill_with_nested_raw_github_url():
    fetcher = SkillFetcher()
    raw_url = (
        "https://raw.githubusercontent.com/Xquik-dev/tweetclaw/master/"
        "skills/tweetclaw/SKILL.md"
    )
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.text = "---\nname: tweetclaw\n---\n# TweetClaw"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        content, skill_name = fetcher.fetch_skill(raw_url)

        assert content == "---\nname: tweetclaw\n---\n# TweetClaw"
        assert skill_name == "tweetclaw"
        mock_get.assert_called_once_with(raw_url, timeout=(3.05, 10))


def test_fetch_skill_converts_github_blob_url_to_raw():
    fetcher = SkillFetcher()
    raw_url = (
        "https://raw.githubusercontent.com/Xquik-dev/tweetclaw/master/"
        "skills/tweetclaw/SKILL.md"
    )
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.text = "---\nname: tweetclaw\n---\n# TweetClaw"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        content, skill_name = fetcher.fetch_skill(
            "https://github.com/Xquik-dev/tweetclaw/blob/master/"
            "skills/tweetclaw/SKILL.md",
        )

        assert content == "---\nname: tweetclaw\n---\n# TweetClaw"
        assert skill_name == "tweetclaw"
        mock_get.assert_called_once_with(raw_url, timeout=(3.05, 10))


def test_fetch_skill_github_url_failure_does_not_fall_through():
    fetcher = SkillFetcher()
    raw_url = (
        "https://raw.githubusercontent.com/Xquik-dev/tweetclaw/master/"
        "skills/tweetclaw/SKILL.md"
    )
    with (
        patch.object(
            fetcher, "fetch_skill_from_raw_github_url", return_value=None
        ) as mock_raw,
        patch.object(fetcher, "fetch_skill_from_github") as mock_github,
    ):
        content, skill_name = fetcher.fetch_skill(
            "https://github.com/Xquik-dev/tweetclaw/blob/master/"
            "skills/tweetclaw/SKILL.md",
        )

        assert content is None
        assert skill_name is None
        mock_raw.assert_called_once_with(raw_url)
        mock_github.assert_not_called()


def test_fetch_skill_with_author_and_name():
    fetcher = SkillFetcher()
    with patch.object(
        fetcher, "fetch_skill_from_github", return_value="github content"
    ) as mock_fetch:
        content, name = fetcher.fetch_skill("author4/skill4")
        assert content == "github content"
        assert name == "skill4"
        mock_fetch.assert_called_once_with("author4", "skill4")


def test_fetch_skill_with_discovery(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")
    fetcher = SkillFetcher()
    with (
        patch.object(fetcher, "fetch_skill_from_clawhub_website", return_value=None),
        patch.object(
            fetcher,
            "fetch_skill_from_github",
            side_effect=[None, None, "discovered content"],
        ) as mock_github,
        patch.object(
            fetcher, "discover_author_via_github", return_value="author5"
        ) as mock_discover,
    ):
        content, name = fetcher.fetch_skill("skill5")

        assert content == "discovered content"
        assert name == "skill5"
        mock_discover.assert_called_once_with("skill5")
        assert mock_github.call_count == 3


def test_fetch_skill_from_clawhub_api():
    fetcher = SkillFetcher()
    with (
        patch.object(fetcher, "fetch_skill_from_github", return_value=None),
        patch.object(fetcher, "discover_author_via_github", return_value=None),
        patch.object(fetcher, "fetch_skill_from_clawhub_api", return_value=None),
        patch.object(
            fetcher,
            "fetch_skill_from_clawhub_website",
            return_value="API content",
        ) as mock_api,
    ):
        content, name = fetcher.fetch_skill("skill6")

        assert content == "API content"
        assert name == "skill6"
        mock_api.assert_called_once_with("skill6")


def test_fetch_skill_not_found():
    fetcher = SkillFetcher()
    with (
        patch.object(fetcher, "fetch_skill_from_github", return_value=None),
        patch.object(fetcher, "discover_author_via_github", return_value=None),
        patch.object(fetcher, "fetch_skill_from_clawhub_api", return_value=None),
        patch.object(fetcher, "fetch_skill_from_clawhub_website", return_value=None),
    ):
        content, name = fetcher.fetch_skill("skill7")

        assert content is None
        assert name is None


# --- GITHUB_TOKEN support ---


def test_no_github_token_no_auth_header(monkeypatch):
    """Without GITHUB_TOKEN, requests must be issued with no Authorization header."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.text = "content"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        fetcher.fetch_skill_from_github("author", "skill")

        args, kwargs = mock_get.call_args
        # Either no headers=, or a headers dict with no Authorization
        assert "headers" not in kwargs or "Authorization" not in (kwargs.get("headers") or {})


def test_github_token_attaches_auth_header(monkeypatch):
    """With GITHUB_TOKEN set, fetch_skill_from_github sends an Authorization header."""
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_testtoken12345")
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.text = "content"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        fetcher.fetch_skill_from_github("author", "skill")

        args, kwargs = mock_get.call_args
        assert kwargs.get("headers", {}).get("Authorization") == "Bearer ghp_testtoken12345"


def test_github_token_empty_string_no_header(monkeypatch):
    """An empty GITHUB_TOKEN should be treated as unauthenticated."""
    monkeypatch.setenv("GITHUB_TOKEN", "")
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.text = "content"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        fetcher.fetch_skill_from_github("author", "skill")

        args, kwargs = mock_get.call_args
        assert "headers" not in kwargs or "Authorization" not in kwargs.get("headers", {})


def test_github_token_used_for_search_api(monkeypatch):
    """discover_author_via_github should also send the Authorization header."""
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_searchtest")
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.json.return_value = {"total_count": 0}
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        fetcher.discover_author_via_github("skill")

        args, kwargs = mock_get.call_args
        assert kwargs.get("headers", {}).get("Authorization") == "Bearer ghp_searchtest"


def test_github_token_used_for_raw_github_url(monkeypatch):
    """Raw-GitHub fetches should also use the token when set."""
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_rawtest")
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.text = "content"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        fetcher.fetch_skill_from_raw_github_url(
            "https://raw.githubusercontent.com/org/repo/main/skills/demo/SKILL.md"
        )

        args, kwargs = mock_get.call_args
        assert kwargs.get("headers", {}).get("Authorization") == "Bearer ghp_rawtest"


# --- Regression tests for audit findings ---


def test_fetch_skill_rejects_arbitrary_non_github_urls():
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        assert fetcher.fetch_skill("https://evil.com/foo/bar.md") == (None, None)
        assert fetcher.fetch_skill("https://evil.com/?github.com/x/SKILL.md") == (None, None)
        assert fetcher.fetch_skill("a/b/c") == (None, None)
        mock_get.assert_not_called()


def test_discover_author_requires_exact_skill_dir_match():
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "total_count": 2,
            "items": [
                {"path": "skills/bob/super-agent/SKILL.md"},
                {"path": "skills/alice/agent/SKILL.md"},
            ],
        }
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response
        assert fetcher.discover_author_via_github("agent") == "alice"


def test_raw_github_url_supports_root_skill_md():
    fetcher = SkillFetcher()
    raw = "https://raw.githubusercontent.com/org/demo-repo/main/SKILL.md"
    assert fetcher._raw_github_url_from_identifier(raw) == (raw, "demo-repo")
    blob = "https://github.com/org/demo-repo/blob/main/SKILL.md"
    assert fetcher._raw_github_url_from_identifier(blob) == (raw, "demo-repo")


def test_fetch_skill_from_clawhub_api_success():
    fetcher = SkillFetcher()
    raw_md = "---\nname: demo\ndescription: ok\n---\n## How To Use\nhi"
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.json.return_value = {"skill": {"description": raw_md}}
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response
        assert fetcher.fetch_skill_from_clawhub_api("demo") == raw_md


def test_github_token_not_sent_to_non_github_host(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret")
    fetcher = SkillFetcher()
    with patch("claw2manus.fetcher.requests.get") as mock_get:
        mock_response = MagicMock(text="ok")
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response
        assert fetcher.fetch_skill_from_raw_github_url("https://example.com/SKILL.md") is None
        assert fetcher.fetch_skill_from_raw_github_url("http://raw.githubusercontent.com/org/repo/main/SKILL.md") is None
        mock_get.assert_not_called()
        fetcher._http_get_text("https://example.com/SKILL.md", "err")
        _, kwargs = mock_get.call_args
        assert "headers" not in kwargs
        fetcher._http_get_text("http://raw.githubusercontent.com/org/repo/main/SKILL.md", "err")
        _, kwargs = mock_get.call_args
        assert "headers" not in kwargs
        assert fetcher.fetch_skill("http://github.com/org/repo/blob/main/SKILL.md") == (None, None)
