from __future__ import annotations

import hashlib
import logging
import os
import re
import urllib.parse
from pathlib import PurePosixPath

import requests

try:
    from requests.exceptions import RequestException
except (AttributeError, ImportError, ModuleNotFoundError):

    class RequestException(Exception):
        pass


logger = logging.getLogger(__name__)


def _github_auth_headers() -> dict[str, str]:
    """Headers for GitHub API calls.

    When GITHUB_TOKEN is set in the environment, attach a Bearer token so
    the request uses the authenticated rate limit (5,000/hr vs the
    unauthenticated 60/hr). Without a token we send nothing extra, so
    unauthenticated behavior is preserved.
    """
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}


def _quote_path_segment(value: str) -> str:
    """URL-encode a path segment; dots encoded to block traversal via '..'."""
    return urllib.parse.quote(value, safe="").replace(".", "%2E")


class SkillFetcher:
    CLAW_HUB_RAW_GITHUB_URL = "https://raw.githubusercontent.com/openclaw/skills/main/skills/{author}/{name}/SKILL.md"
    CLAW_HUB_WEBSITE_URL = "https://clawhub.ai/skills/{name}"
    CLAW_HUB_FILE_API_URL = "https://clawhub.ai/api/v1/skills/{name}/file"
    CLAW_HUB_API_URL = "https://clawhub.ai/api/v1/skills/{name}"
    GITHUB_SEARCH_API_URL = "https://api.github.com/search/code?q=repo:openclaw/skills+filename:SKILL.md+path:skills/*/{name}"
    GITHUB_HOSTS = frozenset({
        "github.com",
        "www.github.com",
        "api.github.com",
        "raw.githubusercontent.com",
    })

    def __init__(self):
        self._resource_source = None
        self._source_skill_digest = None
        self._clawhub_ambiguous = False

    @staticmethod
    def _resource_name(name: str) -> str:
        path = PurePosixPath(name)
        if (not name or "\\" in name or ":" in name or path.is_absolute() or not path.parts or
                any(part in {".", ".."} for part in path.parts) or
                path.parts[0].lower() in {"skill.md", "conversion_report.md"}):
            raise ValueError(f"Unsafe supporting file path: {name!r}")
        return str(path)

    def fetch_related_files(self) -> dict[str, bytes]:
        """Fetch supporting files from the same public source as SKILL.md.

        A failure is reported to the caller rather than silently producing a
        seemingly complete skill. Paths received from a server are untrusted.
        """
        if not self._resource_source:
            return {}
        try:
            if self._resource_source[0] == "clawhub":
                return self._clawhub_related_files(*self._resource_source[1:])
            return self._github_related_files(self._resource_source[1])
        except (RequestException, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Supporting file download failed: {exc}") from exc

    def _clawhub_related_files(self, name: str, owner: str | None) -> dict[str, bytes]:
        quoted_name = _quote_path_segment(name)
        base = f"https://clawhub.ai/api/v1/skills/{quoted_name}"
        params = {"ownerHandle": owner.lstrip("@")} if owner else {}
        metadata = requests.get(base, params=params, timeout=(3.05, 10))
        metadata.raise_for_status()
        version = metadata.json()["latestVersion"]["version"]
        inventory = requests.get(
            f"{base}/versions/{_quote_path_segment(version)}", params=params, timeout=(3.05, 10)
        )
        inventory.raise_for_status()
        files = inventory.json()["version"]["files"]
        if not isinstance(files, list):
            raise ValueError("Invalid ClawHub file inventory")
        result = {}
        found_skill = False
        for entry in files:
            name = entry["path"]
            if name == "SKILL.md":
                found_skill = True
                digest = entry.get("sha256")
                if digest and self._source_skill_digest and digest != self._source_skill_digest:
                    raise ValueError("ClawHub skill changed while fetching its supporting files")
                continue
            if name.lower() == "conversion_report.md":
                continue
            safe_name = self._resource_name(name)
            response = requests.get(
                f"{base}/file", params={**params, "path": name, "version": version}, timeout=(3.05, 10)
            )
            response.raise_for_status()
            result[safe_name] = response.content
        if not found_skill:
            raise ValueError("ClawHub file inventory does not contain SKILL.md")
        return result

    def _github_related_files(self, raw_url: str) -> dict[str, bytes]:
        parts = [urllib.parse.unquote(part) for part in urllib.parse.urlparse(raw_url).path.split("/") if part]
        owner, repo, ref, *path = parts
        directory = "/".join(path[:-1])
        base = f"https://api.github.com/repos/{_quote_path_segment(owner)}/{_quote_path_segment(repo)}/contents"
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "claw2manus", **_github_auth_headers()}
        result = {}
        pending = [directory]
        while pending:
            current = pending.pop()
            quoted = "/".join(_quote_path_segment(part) for part in current.split("/") if part)
            listing = requests.get(f"{base}/{quoted}", params={"ref": ref}, headers=headers, timeout=(3.05, 10))
            listing.raise_for_status()
            entries = listing.json()
            if not isinstance(entries, list):
                raise ValueError("Invalid GitHub directory listing")
            for entry in entries:
                path = entry["path"]
                prefix = directory + "/" if directory else ""
                if not path.startswith(prefix):
                    raise ValueError(f"Unexpected GitHub path: {path!r}")
                relative = path[len(prefix):]
                if relative.lower() in {"skill.md", "conversion_report.md"}:
                    continue
                safe_name = self._resource_name(relative)
                if entry["type"] == "dir":
                    pending.append(path)
                elif entry["type"] == "file":
                    url = entry["download_url"]
                    parsed = urllib.parse.urlparse(url)
                    if parsed.scheme != "https" or parsed.netloc != "raw.githubusercontent.com":
                        raise ValueError("Unsafe GitHub download URL")
                    response = requests.get(url, headers=_github_auth_headers(), timeout=(3.05, 10))
                    response.raise_for_status()
                    result[safe_name] = response.content
                else:
                    raise ValueError(f"Unsupported GitHub entry type: {entry['type']}")
        return result

    def _skill_name_from_path(self, path: str, fallback: str | None = None) -> str | None:
        parts = [part for part in path.split("/") if part]
        if not parts or parts[-1].lower() != "skill.md":
            return None
        if len(parts) >= 2:
            return parts[-2]
        return fallback

    def _raw_github_url_from_identifier(
        self, skill_identifier: str
    ) -> tuple[str, str] | None:
        parsed = urllib.parse.urlparse(skill_identifier)
        if parsed.scheme.lower() != "https":
            return None
        netloc = parsed.netloc.lower()
        path_parts = [part for part in parsed.path.split("/") if part]

        if netloc == "raw.githubusercontent.com" and len(path_parts) >= 4:
            repo = path_parts[1]
            skill_name = self._skill_name_from_path("/".join(path_parts[3:]), fallback=repo)
            if skill_name:
                return skill_identifier, skill_name

        if netloc in {"github.com", "www.github.com"} and len(path_parts) >= 5:
            owner, repo, marker, ref, *skill_path = path_parts
            if marker != "blob":
                return None
            skill_name = self._skill_name_from_path("/".join(skill_path), fallback=repo)
            if not skill_name:
                return None
            raw_path = "/".join(
                urllib.parse.quote(urllib.parse.unquote(part), safe="")
                for part in [owner, repo, ref, *skill_path]
            )
            return f"https://raw.githubusercontent.com/{raw_path}", skill_name

        return None

    def _http_get_text(self, url: str, error_message: str) -> str | None:
        try:
            kwargs: dict = {"timeout": (3.05, 10)}
            parsed = urllib.parse.urlparse(url)
            if parsed.scheme == "https" and parsed.netloc.lower() in self.GITHUB_HOSTS:
                auth = _github_auth_headers()
                if auth:
                    kwargs["headers"] = auth
            response = requests.get(url, **kwargs)
            response.raise_for_status()
            self._resource_source = ("github", url)
            self._source_skill_digest = hashlib.sha256(response.content).hexdigest() if isinstance(response.content, bytes) else None
            response.encoding = "utf-8"
            return response.text
        except RequestException:
            logger.exception(error_message)
            return None

    def fetch_skill_from_raw_github_url(self, url: str) -> str | None:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme.lower() != "https" or parsed.netloc.lower() != "raw.githubusercontent.com":
            logger.error("Refusing non-HTTPS or non-GitHub raw URL")
            return None
        return self._http_get_text(url, "Error fetching raw GitHub skill")

    def fetch_skill_from_github(self, author: str, name: str) -> str | None:
        quoted_author = _quote_path_segment(author)
        quoted_name = _quote_path_segment(name)
        url = self.CLAW_HUB_RAW_GITHUB_URL.format(
            author=quoted_author, name=quoted_name
        )
        return self._http_get_text(url, "Error fetching from GitHub")

    def fetch_skill_from_clawhub_api(self, name: str) -> str | None:
        """Fetches raw SKILL.md content from the ClawHub v1 JSON API."""
        quoted_name = _quote_path_segment(name)
        url = self.CLAW_HUB_API_URL.format(name=quoted_name)
        try:
            response = requests.get(url, timeout=(3.05, 10))
            response.raise_for_status()
            data = response.json()
            skill = data.get("skill") if isinstance(data, dict) else None
            content = skill.get("description") if isinstance(skill, dict) else None
            if isinstance(content, str) and content.strip():
                return content
            return None
        except (RequestException, ValueError):
            logger.exception("Error fetching from ClawHub API")
            return None

    def fetch_skill_from_clawhub_website(self, name: str, owner: str | None = None) -> str | None:
        """Fetch the exact stored SKILL.md through ClawHub's public file API."""
        quoted_name = _quote_path_segment(name)
        url = self.CLAW_HUB_FILE_API_URL.format(name=quoted_name)
        params = {"path": "SKILL.md"}
        if owner:
            params["ownerHandle"] = owner.lstrip("@")
        try:
            response = requests.get(url, params=params, timeout=(3.05, 10))
            if response.status_code == 409:
                self._clawhub_ambiguous = True
                logger.error("ClawHub skill '%s' is ambiguous; specify owner/name", name)
                return None
            response.raise_for_status()
            self._resource_source = ("clawhub", name, owner)
            self._source_skill_digest = hashlib.sha256(response.content).hexdigest() if isinstance(response.content, bytes) else None
            response.encoding = "utf-8"
            return response.text or None
        except RequestException:
            logger.exception("Error fetching from the ClawHub file API")
            return None

    def discover_author_via_github(self, name: str) -> str | None:
        """Uses GitHub Search API to find the author of a skill."""
        quoted_name = _quote_path_segment(name)
        url = self.GITHUB_SEARCH_API_URL.format(name=quoted_name)
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "claw2manus",
            **_github_auth_headers(),
        }
        exact_path_re = re.compile(rf"^skills/(?P<author>[^/]+)/{re.escape(name)}/SKILL\.md$")
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=(3.05, 10),
            )
            response.raise_for_status()
            data = response.json()
            authors = set()
            for item in data.get("items", []):
                path = item.get("path", "") if isinstance(item, dict) else ""
                match = exact_path_re.match(path)
                if match:
                    authors.add(match.group("author"))
            if len(authors) == 1:
                return authors.pop()
            if len(authors) > 1:
                logger.error("GitHub skill '%s' is ambiguous; specify author/name", name)
        except (RequestException, ValueError, KeyError, IndexError):
            logger.exception("Error discovering author via GitHub")
        return None

    def _fetch_by_github_url(
        self, skill_identifier: str
    ) -> tuple[str | None, str | None]:
        github_target = self._raw_github_url_from_identifier(skill_identifier)
        if not github_target:
            return None, None
        raw_url, skill_name = github_target
        skill_content = self.fetch_skill_from_raw_github_url(raw_url)
        if skill_content:
            return skill_content, skill_name
        return None, None

    def _fetch_by_author_and_name(
        self, skill_identifier: str
    ) -> tuple[str | None, str | None]:
        author, name = skill_identifier.split("/", 1)
        skill_content = self.fetch_skill_from_github(author, name)
        if skill_content:
            return skill_content, name
        skill_content = self.fetch_skill_from_clawhub_website(name, owner=author)
        if skill_content:
            return skill_content, name
        return None, None

    def _fetch_by_name_with_fallback(
        self, skill_identifier: str
    ) -> tuple[str | None, str | None]:
        # The registry supports anonymous exact-slug lookup; GitHub code search does not.
        skill_content = self.fetch_skill_from_clawhub_website(skill_identifier)
        if skill_content:
            return skill_content, skill_identifier
        if self._clawhub_ambiguous:
            return None, None

        common_authors = ["openclaw", "peterskoett"]
        for author in common_authors:
            skill_content = self.fetch_skill_from_github(author, skill_identifier)
            if skill_content:
                return skill_content, skill_identifier

        logger.info(
            "Author not specified for '%s'. Attempting to discover via GitHub API...",
            skill_identifier,
        )
        discovered_author = self.discover_author_via_github(skill_identifier) if _github_auth_headers() else None
        if discovered_author:
            logger.info("Discovered author: %s", discovered_author)
            skill_content = self.fetch_skill_from_github(
                discovered_author, skill_identifier
            )
            if skill_content:
                return skill_content, skill_identifier

        return None, None

    def fetch_skill(self, skill_identifier: str) -> tuple[str | None, str | None]:
        """
        Fetches a skill from the ClawHub API or GitHub.
        Returns (skill_content, skill_name).
        """
        self._resource_source = None
        self._source_skill_digest = None
        self._clawhub_ambiguous = False
        parsed = urllib.parse.urlparse(skill_identifier)
        netloc = parsed.netloc.lower()
        is_url = bool(parsed.scheme or "://" in skill_identifier)

        if is_url:
            if parsed.scheme == "https" and netloc in {"github.com", "www.github.com", "raw.githubusercontent.com"}:
                return self._fetch_by_github_url(skill_identifier)
            logger.warning("Unsupported URL host for skill fetch: %s", skill_identifier)
            return None, None

        if "/" in skill_identifier:
            parts = skill_identifier.split("/")
            if len(parts) == 2 and all(parts):
                return self._fetch_by_author_and_name(skill_identifier)
            logger.warning("Invalid author/name identifier: %s", skill_identifier)
            return None, None

        return self._fetch_by_name_with_fallback(skill_identifier)
