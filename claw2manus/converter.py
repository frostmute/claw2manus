import logging
import os
import re

import yaml

from claw2manus.validators import ManusSkillValidator

logger = logging.getLogger(__name__)


def _compile_rule_pattern(rule: dict) -> re.Pattern:
    """Compile a body rule's regex, applying identifier boundaries when requested."""
    pattern = rule.get("pattern")
    if not isinstance(pattern, str):
        raise ValueError(f"Rule pattern must be a string: {rule!r}")
    if rule.get("boundary"):
        pattern = rf"(?<![A-Za-z0-9_.-])(?:{pattern})(?![A-Za-z0-9_.-])"
    return re.compile(pattern)


def _apply_body_rules(body: str, rules: list, report: list, compiled: list | None = None) -> str:
    """Apply a sequence of regex-based substitution rules to a SKILL.md body.

    Each rule is a dict with:
        - id: short identifier (for logs/debugging)
        - pattern: regex string
        - replacement: literal string (with backrefs) or callable used as re.subn replacement
        - boundary: optional bool; wraps pattern in identifier look-arounds
        - log: template added to `report` when at least one replacement is made.
               Supports {count} and {plural} (s if count != 1) placeholders.

    The rules are applied in order and the body is threaded through. Returns
    the transformed body string.
    """
    transformed = body
    for idx, rule in enumerate(rules):
        if "pattern" not in rule or "replacement" not in rule:
            logger.warning("Skipping malformed rule (missing pattern/replacement): %r", rule)
            continue
        regex = compiled[idx] if compiled is not None and idx < len(compiled) else None
        if regex is None:
            try:
                regex = _compile_rule_pattern(rule)
            except (re.error, ValueError) as e:
                logger.exception("Invalid regex in rule %r: %s", rule.get("id"), e)
                continue
        try:
            new_body, count = regex.subn(rule["replacement"], transformed)
        except re.error as e:
            logger.exception("Invalid replacement in rule %r: %s", rule.get("id"), e)
            continue
        if count:
            transformed = new_body
            log_template = rule.get("log")
            if log_template:
                plural = "s" if count != 1 else ""
                try:
                    report.append(log_template.format(count=count, plural=plural))
                except (KeyError, IndexError, ValueError):
                    logger.warning("Invalid log template in rule %r: %r", rule.get("id"), log_template)
                    report.append(str(log_template))
    return transformed


class SkillConverter:
    def __init__(self, config_path: str = None):
        self.report = []
        self.conversion_failed = False
        self.validation_errors = []
        self.config = self._load_config(config_path)
        self._body_rules = self._compile_body_rules(self.config.get("body_rules", []))
        self._compiled_body_rules = [self._safe_compile(r) for r in self._body_rules]

    def _safe_compile(self, rule: dict) -> re.Pattern | None:
        try:
            return _compile_rule_pattern(rule)
        except (re.error, ValueError):
            return None

    def _load_config(self, config_path: str) -> dict:
        default_config = {
            "tool_replacements": {},
            "stdio_patterns": [],
            "body_rules": [],
        }

        if config_path is None:
            # Look for config.yaml in the same directory as this file
            config_path = os.path.join(os.path.dirname(__file__), "config.yaml")

        if os.path.exists(config_path):
            try:
                with open(config_path, encoding="utf-8") as f:
                    config = yaml.safe_load(f)
                    if not isinstance(config, dict):
                        # Mock or unexpected return type — fall back to defaults.
                        return default_config
                    # Ensure all expected keys exist
                    for key, default in default_config.items():
                        config.setdefault(key, default)
                    return config
            except Exception:
                logger.exception("Error loading config from %s", config_path)

        return default_config

    def _compile_body_rules(self, raw_rules: list) -> list:
        """Pre-validate regexes at load time so any user-supplied rule error
        surfaces immediately rather than mid-conversion."""
        compiled = []
        for rule in raw_rules or []:
            if "pattern" not in rule or "replacement" not in rule:
                logger.warning("Skipping malformed rule (missing pattern/replacement): %r", rule)
                continue
            try:
                _compile_rule_pattern(rule)
            except (re.error, ValueError) as e:
                logger.error("Discarding rule %r: invalid regex (%s)", rule.get("id"), e)
                continue
            compiled.append(rule)
        return compiled

    def add_rule(self, rule: dict) -> None:
        """Append a single body-transformation rule at runtime. Useful for
        plugins or one-off conversions that need a behavior not in the
        bundled config.yaml.

        The rule must follow the same shape as the YAML entries: at minimum
        a `pattern` and a `replacement`. The regex is validated before being
        added; a ValueError is raised on failure.
        """
        if "pattern" not in rule or "replacement" not in rule:
            raise ValueError(f"Rule must include 'pattern' and 'replacement': {rule!r}")
        if not (isinstance(rule["replacement"], str) or callable(rule["replacement"])):
            raise ValueError(f"Rule 'replacement' must be a string or callable: {rule!r}")
        try:
            pattern = _compile_rule_pattern(rule)
        except re.error as e:
            raise ValueError(f"Invalid pattern in rule {rule!r}: {e}") from e
        self._body_rules.append(rule)
        if not hasattr(self, "_compiled_body_rules"):
            self._compiled_body_rules = [self._safe_compile(r) for r in self._body_rules[:-1]]
        self._compiled_body_rules.append(pattern)

    def _log_change(self, message: str, report: list[str] | None = None):
        target = self.report if report is None else report
        target.append(message)

    def _transform_frontmatter(
        self, frontmatter: dict, report: list[str] | None = None
    ) -> dict:
        if not isinstance(frontmatter, dict):
            self._log_change("Frontmatter is not a YAML mapping; skipping transformation.", report)
            return {}

        transformed = {}
        original_name = frontmatter.get("name", "unknown")

        # 1. Name transformation
        raw_name = frontmatter.get("name")
        name = ("" if raw_name is None else str(raw_name)).lower().replace(" ", "-")
        if len(name) > ManusSkillValidator.MAX_NAME_LENGTH:
            name = name[: ManusSkillValidator.MAX_NAME_LENGTH]
            self._log_change(
                f"Truncated skill name from '{original_name}' to '{name}' (max {ManusSkillValidator.MAX_NAME_LENGTH} chars).",
                report,
            )
        if not ManusSkillValidator.validate_name(name):
            # Attempt a more aggressive cleanup if initial conversion fails
            name = re.sub(r"[^a-z0-9-]+", "", name)
            name = re.sub(r"--+", "-", name).strip("-")
            if len(name) > ManusSkillValidator.MAX_NAME_LENGTH:
                name = name[: ManusSkillValidator.MAX_NAME_LENGTH].rstrip("-")
            self._log_change(
                f"Cleaned up skill name from '{original_name}' to '{name}' for Manus compatibility.",
                report,
            )
        transformed["name"] = name

        # 2. Description transformation
        description = frontmatter.get("description", "")
        if not description:
            description = f"A skill derived from ClawHub. Original name: {original_name}. Please update this description."
            self._log_change(
                f"Generated placeholder description for skill '{original_name}' as it was missing.",
                report,
            )

        description = str(description)

        # Reject angle brackets before wrapping/truncating — silent stripping would destroy intent.
        if ">" in description or "<" in description:
            self._log_change(
                f"Removed description for skill '{original_name}': contains angle brackets "
                f"which are not allowed by Manus. Author must rewrite the description.",
                report,
            )
            description = ""
        else:
            # Ensure description covers both "what it does" and "when to use it".
            desc_lower = description.lower()
            has_what = "what it does" in desc_lower
            has_when = "when to use it" in desc_lower or "use when:" in desc_lower
            if not (has_what and has_when):
                suffix = ". When to use it: This is a converted skill from ClawHub, review its content for usage instructions."
                prefix = "What it does: "
                base = description.rstrip().removesuffix(".")
                max_base = ManusSkillValidator.MAX_DESCRIPTION_LENGTH - len(prefix) - len(suffix)
                if len(base) > max_base:
                    base = base[: max(0, max_base - 3)] + "..."
                    self._log_change(
                        f"Truncated description for skill '{original_name}' (max {ManusSkillValidator.MAX_DESCRIPTION_LENGTH} chars).",
                        report,
                    )
                description = f"{prefix}{base}{suffix}"
                self._log_change(
                    f"Enhanced description for skill '{original_name}' to include 'what it does' and 'when to use it'.",
                    report,
                )
            elif len(description) > ManusSkillValidator.MAX_DESCRIPTION_LENGTH:
                description = description[: ManusSkillValidator.MAX_DESCRIPTION_LENGTH - 3] + "..."
                self._log_change(
                    f"Truncated description for skill '{original_name}' (max {ManusSkillValidator.MAX_DESCRIPTION_LENGTH} chars).",
                    report,
                )
        transformed["description"] = description

        # 3. Keep only allowed fields, dropping empty/None values so yaml.dump
        # doesn't emit `metadata: null` or similar noise.
        for field in sorted(ManusSkillValidator.ALLOWED_FRONTMATTER_FIELDS):
            if field in frontmatter and field not in transformed:
                value = frontmatter[field]
                if value in (None, "", [], {}):
                    continue
                transformed[field] = value

        unsupported_fields = sorted(
            set(frontmatter.keys()) - ManusSkillValidator.ALLOWED_FRONTMATTER_FIELDS
        )
        if unsupported_fields:
            self._log_change(
                f"Removed unsupported frontmatter fields for skill '{original_name}': {', '.join(unsupported_fields)}.",
                report,
            )

        return transformed

    def _transform_tool_replacements(
        self,
        body: str,
        interactive: bool,
        on_unresolved_tool,
        report: list[str] | None = None,
    ) -> str:
        """Replace OpenClaw tool references with their Manus equivalents.

        Uses word-bounded single-pass matching so substrings inside longer
        identifiers aren't corrupted and earlier replacements aren't re-matched.
        """
        tool_replacements = self.config.get("tool_replacements", {})
        if not tool_replacements:
            return body

        # Sort longest-first so more specific tool names win on overlap.
        names = sorted(tool_replacements.keys(), key=len, reverse=True)
        pattern = re.compile(
            r"(?<![A-Za-z0-9_])(" + "|".join(re.escape(n) for n in names) + r")(?![A-Za-z0-9_])"
        )
        if not pattern.search(body):
            return body

        resolved: dict[str, str] = {}

        def _replace(match: re.Match) -> str:
            tool = match.group(1)
            if tool not in resolved:
                default_instruction = tool_replacements[tool]
                instruction = (
                    on_unresolved_tool(tool, default_instruction)
                    if interactive and on_unresolved_tool
                    else default_instruction
                )
                resolved[tool] = instruction
                self._log_change(
                    f"Replaced OpenClaw tool '{tool}' with Manus instruction: {instruction}",
                    report,
                )
            return resolved[tool]

        return pattern.sub(_replace, body)

    def _transform_body(
        self,
        body: str,
        interactive: bool = False,
        on_unresolved_tool=None,
        report: list[str] | None = None,
    ) -> str:
        active_report = self.report if report is None else report
        compiled = getattr(self, "_compiled_body_rules", None)
        # 1. Plugin-driven substitutions from config.yaml (and any runtime-added rules).
        transformed = _apply_body_rules(body, self._body_rules, active_report, compiled)

        # 2. Tool replacements (interactive-aware, word-bounded single pass).
        transformed = self._transform_tool_replacements(
            transformed, interactive, on_unresolved_tool, active_report
        )

        # 3. Compatibility notes and stdio-pattern detection remain inline because
        # they aren't pure text substitutions — they emit report entries without
        # rewriting the body.
        stdio_patterns = self.config.get("stdio_patterns", [])
        categories_logged = set()
        for item in stdio_patterns:
            pattern = item.get("pattern")
            category = item.get("category", "General")
            if category in categories_logged:
                continue

            if pattern and re.search(pattern, transformed, re.IGNORECASE):
                suggestion = item.get("mcp_suggestion", "Check if an MCP bridge is available.")
                self._log_change(
                    f"Potential stdio-only tool detected ({category}) (pattern: {pattern}). {suggestion}",
                    active_report,
                )
                categories_logged.add(category)

        if "OpenClaw workspace" in transformed:
            self._log_change(
                "Noted 'OpenClaw workspace' concepts may not have direct 1:1 mapping in Manus; review for manual adaptation.",
                active_report,
            )

        return transformed

    def convert(
        self, clawhub_skill_content: str, interactive: bool = False, on_unresolved_tool=None
    ) -> tuple[str, list[str]]:
        report: list[str] = []
        self.report = report
        self.conversion_failed = False
        self.validation_errors = []

        # Robust splitting
        parts = re.split(r"^---\s*$", clawhub_skill_content, maxsplit=2, flags=re.MULTILINE)
        if len(parts) > 2 and parts[0].strip() == "":
            frontmatter_str = parts[1]
            body = parts[2]
        else:
            self._log_change("Input SKILL.md does not have valid YAML frontmatter delimiters.", report)
            self.conversion_failed = True
            return clawhub_skill_content, report

        try:
            frontmatter = yaml.safe_load(frontmatter_str)
        except yaml.YAMLError as e:
            self._log_change(f"YAML parsing error in frontmatter: {e}", report)
            self.conversion_failed = True
            return clawhub_skill_content, report

        if not isinstance(frontmatter, dict) or not all(isinstance(key, str) for key in frontmatter):
            self._log_change("Frontmatter must be a YAML mapping with string keys.", report)
            self.conversion_failed = True
            return clawhub_skill_content, report
        if "name" in frontmatter and not isinstance(frontmatter["name"], str):
            self._log_change("Frontmatter 'name' must be a string.", report)
            self.conversion_failed = True
            return clawhub_skill_content, report

        if not isinstance(frontmatter, dict):
            self._log_change("YAML frontmatter must be a mapping (key: value pairs).", report)
            return clawhub_skill_content, report

        transformed_frontmatter = self._transform_frontmatter(frontmatter, report)
        transformed_body = self._transform_body(body, interactive, on_unresolved_tool, report)

        # Reconstruct the Manus SKILL.md
        manus_skill_content = (
            "---\n"
            + yaml.dump(
                transformed_frontmatter,
                sort_keys=False,
                default_flow_style=False,
                allow_unicode=True,
            )
            + "---\n"
            + transformed_body
        )

        # Validate the generated Manus skill
        self.validation_errors = ManusSkillValidator.validate_manus_skill(manus_skill_content)
        if self.validation_errors:
            self._log_change("--- Manus Validation Errors ---", report)
            for error in self.validation_errors:
                self._log_change(error, report)
            self._log_change("-------------------------------", report)

        return manus_skill_content, report
