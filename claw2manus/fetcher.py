import requests
import os
import re
import logging
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

class SkillFetcher:
    CLAW_HUB_RAW_GITHUB_URL = "https://raw.githubusercontent.com/openclaw/skills/main/skills/{author}/{name}/SKILL.md"
    CLAW_HUB_WEBSITE_URL = "https://clawhub.ai/skills/{name}"
    GITHUB_SEARCH_API_URL = "https://api.github.com/search/code?q=repo:openclaw/skills+filename:SKILL.md+{name}"

    def _get_headers(self) -> dict:
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "claw2manus"
        }
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if token:
            headers["Authorization"] = f"token {token}"
        return headers

    def fetch_skill_from_github(self, author: str, name: str) -> str | None:
        url = self.CLAW_HUB_RAW_GITHUB_URL.format(author=author, name=name)
        try:
            # Raw content fetch might benefit from token if it's a private repo (using standard headers)
            response = requests.get(url, headers=self._get_headers(), timeout=(3.05, 10))
            response.raise_for_status()  # Raise an exception for HTTP errors
            return response.text
        except requests.exceptions.RequestException as e:
            logger.exception("Error fetching from GitHub for author '%s' and name '%s'", author, name)
            return None

    def fetch_skill_from_clawhub_website(self, name: str) -> str | None:
        """Scrapes SKILL.md content from clawhub.ai."""
        url = self.CLAW_HUB_WEBSITE_URL.format(name=name)
        try:
            response = requests.get(url, headers={"User-Agent": "claw2manus"}, timeout=(3.05, 10))
            response.raise_for_status()
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Heuristic: find markdown content in common containers
            content_element = soup.find(class_='markdown-body') or soup.find('article')
            if content_element:
                return content_element.get_text()
            
            # Fallback: look for any large pre/code block
            code_block = soup.find('pre') or soup.find('code')
            if code_block:
                return code_block.get_text()

            return None
        except requests.exceptions.RequestException as e:
            logger.exception("Error scraping from clawhub.ai for skill '%s'", name)
            return None

    def discover_author_via_github(self, name: str) -> str | None:
        """Uses GitHub Search API to find the author of a skill."""
        url = self.GITHUB_SEARCH_API_URL.format(name=name)
        headers = self._get_headers()
        try:
            response = requests.get(url, headers=headers, timeout=(3.05, 10))
            if response.status_code == 401:
                logger.warning("GitHub API returned 401 Unauthorized. Set GITHUB_TOKEN environment variable to authorize search requests.")
                return None
            if response.status_code == 403:
                logger.warning("GitHub API returned 403 Forbidden (Rate limit exceeded or authentication issue).")
                return None
            
            response.raise_for_status()
            data = response.json()
            if data.get("total_count", 0) > 0:
                # Path format must contain the skill name segment
                for item in data.get("items", []):
                    path = item.get("path", "")
                    # Match /skills/{author}/{name}/SKILL.md
                    match = re.search(r"skills/(?P<author>[^/]+)/" + re.escape(name) + r"/SKILL.md", path)
                    if match:
                        return match.group("author")
        except Exception as e:
            logger.exception("Error discovering author via GitHub search for '%s'", name)
        return None

    def fetch_skill(self, skill_identifier: str) -> tuple[str | None, str | None]:
        """
        Fetches a skill, trying GitHub first, then falling back to scraping.
        Returns (skill_content, skill_name).
        """
        skill_content = None
        skill_name = None

        # Try to parse as a GitHub URL first
        if "github.com" in skill_identifier and "SKILL.md" in skill_identifier:
            # Example: https://raw.githubusercontent.com/openclaw/skills/main/skills/peterskoett/self-improving-agent/SKILL.md
            match = re.search(r"skills/(?P<author>[^/]+)/(?P<name>[^/]+)/SKILL.md", skill_identifier)
            if match:
                author = match.group("author")
                name = match.group("name")
                skill_content = self.fetch_skill_from_github(author, name)
                skill_name = name
                if skill_content:
                    return skill_content, skill_name

        # Assume it's a skill name (e.g., "pwnclaw-security-scan")
        # We need to guess the author for GitHub. For now, we'll use a common one or require full path.
        if "/" in skill_identifier:
            author, name = skill_identifier.split("/", 1)
            skill_content = self.fetch_skill_from_github(author, name)
            skill_name = name
            if skill_content:
                return skill_content, skill_name
        else:
            # Try with a common author like 'openclaw' or 'peterskoett'
            common_authors = ["openclaw", "peterskoett"]
            for author in common_authors:
                skill_content = self.fetch_skill_from_github(author, skill_identifier)
                if skill_content:
                    skill_name = skill_identifier
                    return skill_content, skill_name
            
            # Try to discover author via GitHub Search API
            logger.info("Author not specified for '%s'. Attempting to discover via GitHub API...", skill_identifier)
            discovered_author = self.discover_author_via_github(skill_identifier)
            if discovered_author:
                logger.info("Discovered author: %s", discovered_author)
                skill_content = self.fetch_skill_from_github(discovered_author, skill_identifier)
                if skill_content:
                    return skill_content, skill_identifier

            # Fallback to scraping if GitHub fails and no author was specified
            logger.info("Falling back to scraping from %s...", self.CLAW_HUB_WEBSITE_URL.format(name=skill_identifier))
            skill_content = self.fetch_skill_from_clawhub_website(skill_identifier)
            if skill_content:
                skill_name = skill_identifier
                return skill_content, skill_name

        return None, None

