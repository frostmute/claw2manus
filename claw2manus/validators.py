import re

import yaml


class ManusSkillValidator:
    MAX_NAME_LENGTH = 64
    MAX_DESCRIPTION_LENGTH = 1024
    MAX_COMPATIBILITY_LENGTH = 500
    ALLOWED_FRONTMATTER_FIELDS = frozenset({
        "name",
        "description",
        "license",
        "compatibility",
        "allowed-tools",
        "metadata",
    })

    @staticmethod
    def validate_name(name: str) -> bool:
        """Validates if the skill name is hyphen-case, lowercase, and within max length."""
        if not isinstance(name, str):
            return False
        if not re.fullmatch(r'^[a-z0-9]+(?:-[a-z0-9]+)*$', name):
            return False
        if len(name) > ManusSkillValidator.MAX_NAME_LENGTH:
            return False
        return True

    @staticmethod
    def validate_description(description: str) -> bool:
        """Validates if the description is non-empty, within max length, and contains no angle brackets."""
        if not isinstance(description, str):
            return False
        if not description.strip():
            return False
        if len(description) > ManusSkillValidator.MAX_DESCRIPTION_LENGTH:
            return False
        if '<' in description or '>' in description:
            return False
        return True

    @staticmethod
    def validate_frontmatter_fields(frontmatter: dict) -> bool:
        """Validates if only allowed frontmatter fields are present."""
        if not isinstance(frontmatter, dict):
            return False
        return all(field in ManusSkillValidator.ALLOWED_FRONTMATTER_FIELDS for field in frontmatter.keys())

    @staticmethod
    def validate_manus_skill(skill_content: str) -> list[str]:
        """Validates a complete Manus SKILL.md content and returns a list of errors."""
        errors = []
        try:
            # More robust splitting that handles various newline formats and trailing content
            parts = re.split(r'^---\s*$', skill_content, maxsplit=2, flags=re.MULTILINE)
            # If it starts with ---, re.split will have an empty first element
            if len(parts) > 2 and parts[0].strip() == "":
                frontmatter_str = parts[1]
                body = parts[2]
            else:
                errors.append("SKILL.md must have YAML frontmatter delimited by '---'.")
                return errors

            frontmatter = yaml.safe_load(frontmatter_str)

            if not isinstance(frontmatter, dict) or not frontmatter:
                errors.append("Frontmatter must be a non-empty YAML mapping.")
                return errors
            if not all(isinstance(key, str) for key in frontmatter):
                errors.append("Frontmatter keys must be strings.")
                return errors

            if "name" not in frontmatter:
                errors.append("Frontmatter missing 'name' field.")
            elif not ManusSkillValidator.validate_name(frontmatter["name"]):
                errors.append(
                    f"Invalid name format: '{frontmatter['name']}'. "
                    f"Must be hyphen-case, lowercase, max {ManusSkillValidator.MAX_NAME_LENGTH} chars."
                )

            if "description" not in frontmatter:
                errors.append("Frontmatter missing 'description' field.")
            elif not ManusSkillValidator.validate_description(frontmatter["description"]):
                errors.append(
                    f"Invalid description: '{frontmatter['description']}'. "
                    f"Must be a non-empty string, max {ManusSkillValidator.MAX_DESCRIPTION_LENGTH} chars, no angle brackets."
                )

            if "compatibility" in frontmatter:
                compat = frontmatter["compatibility"]
                if (
                    not isinstance(compat, str)
                    or not compat.strip()
                    or len(compat) > ManusSkillValidator.MAX_COMPATIBILITY_LENGTH
                ):
                    errors.append(
                        f"Invalid compatibility: must be a non-empty string, max "
                        f"{ManusSkillValidator.MAX_COMPATIBILITY_LENGTH} chars."
                    )

            if not ManusSkillValidator.validate_frontmatter_fields(frontmatter):
                unsupported_fields = sorted(
                    set(frontmatter.keys()) - ManusSkillValidator.ALLOWED_FRONTMATTER_FIELDS
                )
                allowed_fields = sorted(ManusSkillValidator.ALLOWED_FRONTMATTER_FIELDS)
                errors.append(
                    f"Unsupported frontmatter fields found: {', '.join(unsupported_fields)}. "
                    f"Allowed: {', '.join(allowed_fields)}."
                )

            # Validate presence of required usage sections outside fenced code blocks.
            found_section = False
            fence = None
            previous_line = ""
            for line in body.splitlines():
                fence_match = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
                if fence_match:
                    marker = fence_match.group(1)
                    if fence is None:
                        fence = marker
                    elif marker[0] == fence[0] and len(marker) >= len(fence):
                        fence = None
                    previous_line = ""
                    continue
                if fence is not None:
                    continue
                if re.match(r"^\s{0,3}#{1,6}\s+(?:how to use|prerequisites|usage)\s*#*\s*$", line, re.IGNORECASE):
                    found_section = True
                    break
                if (re.match(r"^\s{0,3}(?:=+|-+)\s*$", line)
                        and re.fullmatch(r"\s*(?:how to use|prerequisites|usage)\s*", previous_line, re.IGNORECASE)):
                    found_section = True
                    break
                previous_line = line
            if not found_section:
                errors.append(
                    "Body missing a usage-related section (e.g., '## How To Use' or '## Prerequisites')."
                )

        except yaml.YAMLError as e:
            errors.append(f"YAML parsing error in frontmatter: {e}")
        except Exception as e:
            errors.append(f"An unexpected error occurred during validation: {e}")

        return errors
