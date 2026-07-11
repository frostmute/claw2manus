import re
import yaml

class ManusSkillValidator:
    MAX_NAME_LENGTH = 64
    MAX_DESCRIPTION_LENGTH = 1024
    ALLOWED_FRONTMATTER_FIELDS = {'name', 'description', 'license', 'allowed-tools', 'metadata'}

    RE_NAME_VALID = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
    RE_FRONTMATTER_SPLIT = re.compile(r'^---\s*$', re.MULTILINE)

    @staticmethod
    def validate_name(name: str) -> bool:
        """Validates if the skill name is hyphen-case, lowercase, and within max length."""
        if not isinstance(name, str):
            return False
        if not ManusSkillValidator.RE_NAME_VALID.fullmatch(name):
            return False
        if len(name) > ManusSkillValidator.MAX_NAME_LENGTH:
            return False
        return True

    @staticmethod
    def validate_description(description: str) -> bool:
        """Validates if the description is within max length and contains no angle brackets."""
        if not isinstance(description, str):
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
            # Remove UTF-8 BOM and strip leading/trailing whitespace
            cleaned_content = skill_content.lstrip('\ufeff').strip()
            
            # Split frontmatter and body
            parts = ManusSkillValidator.RE_FRONTMATTER_SPLIT.split(cleaned_content, maxsplit=2)
            if len(parts) > 2 and parts[0] == "":
                frontmatter_str = parts[1]
                body = parts[2]
            else:
                errors.append("SKILL.md must have YAML frontmatter delimited by '---'.")
                return errors

            frontmatter = yaml.safe_load(frontmatter_str)

            if not frontmatter:
                errors.append("Frontmatter is empty or invalid YAML.")
                return errors

            if 'name' not in frontmatter:
                errors.append("Frontmatter missing 'name' field.")
            elif not ManusSkillValidator.validate_name(frontmatter['name']):
                errors.append(f"Invalid name format: '{frontmatter['name']}'. Must be hyphen-case, lowercase, max {ManusSkillValidator.MAX_NAME_LENGTH} chars.")

            if 'description' not in frontmatter:
                errors.append("Frontmatter missing 'description' field.")
            else:
                desc = frontmatter['description']
                if not ManusSkillValidator.validate_description(desc):
                    errors.append(f"Invalid description: '{desc}'. Max {ManusSkillValidator.MAX_DESCRIPTION_LENGTH} chars, no angle brackets.")
                else:
                    desc_lower = str(desc).lower()
                    if "what it does" not in desc_lower or "when to use it" not in desc_lower:
                        errors.append("Description must contain both 'what it does' and 'when to use it' specifications.")

            if not ManusSkillValidator.validate_frontmatter_fields(frontmatter):
                unsupported_fields = set(frontmatter.keys()) - ManusSkillValidator.ALLOWED_FRONTMATTER_FIELDS
                errors.append(f"Unsupported frontmatter fields found: {', '.join(unsupported_fields)}. Allowed: {', '.join(ManusSkillValidator.ALLOWED_FRONTMATTER_FIELDS)}.")

            # New: Validate presence of required sections in body
            required_sections = ["How To Use", "Prerequisites", "Usage"]
            body_lower = body.lower()
            found_section = any(section.lower() in body_lower for section in required_sections)
            if not found_section:
                 errors.append("Body missing a usage-related section (e.g., '## How To Use' or '## Prerequisites').")

        except yaml.YAMLError as e:
            errors.append(f"YAML parsing error in frontmatter: {e}")
        except Exception as e:
            errors.append(f"An unexpected error occurred during validation: {e}")

        return errors


