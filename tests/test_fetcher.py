import pytest
from unittest.mock import patch, MagicMock
from claw2manus.fetcher import SkillFetcher

@patch('requests.get')
def test_fetch_skill_from_github(mock_get):
    mock_response = MagicMock()
    mock_response.text = "skill content"
    mock_response.status_code = 200
    mock_get.return_value = mock_response

    fetcher = SkillFetcher()
    content = fetcher.fetch_skill_from_github("openclaw", "test-skill")
    assert content == "skill content"
    mock_get.assert_called_once()

@patch('requests.get')
def test_fetch_skill_from_clawhub_website(mock_get):
    mock_response = MagicMock()
    mock_response.text = '<html><body><div class="markdown-body">scraped content</div></body></html>'
    mock_response.status_code = 200
    mock_get.return_value = mock_response

    fetcher = SkillFetcher()
    content = fetcher.fetch_skill_from_clawhub_website("test-skill")
    assert content.strip() == "scraped content"

@patch('requests.get')
def test_discover_author_via_github(mock_get):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "total_count": 1,
        "items": [
            {
                "path": "skills/discovered-author/test-skill/SKILL.md"
            }
        ]
    }
    mock_get.return_value = mock_response

    fetcher = SkillFetcher()
    author = fetcher.discover_author_via_github("test-skill")
    assert author == "discovered-author"

@patch('requests.get')
def test_fetch_skill_routing(mock_get):
    # Setup mocks for github fetch
    mock_response = MagicMock()
    mock_response.text = "github skill"
    mock_response.status_code = 200
    mock_get.return_value = mock_response

    fetcher = SkillFetcher()
    content, name = fetcher.fetch_skill("openclaw/test-skill")
    assert content == "github skill"
    assert name == "test-skill"
