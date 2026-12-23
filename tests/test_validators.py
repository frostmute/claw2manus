import inspect

import pytest

from claw2manus.validators import ManusSkillValidator


def test_validate_name():
    assert ManusSkillValidator.validate_name("valid-name")
    assert not ManusSkillValidator.validate_name("Invalid Name")
    assert not ManusSkillValidator.validate_name("a" * 65)


def test_validate_description():
    assert ManusSkillValidator.validate_description("A valid description.")
    assert not ManusSkillValidator.validate_description("No <brackets> allowed.")

def test_validate_manus_skill():
    valid_skill = inspect.cleandoc("""
        ---
        name: valid-skill
        description: "What it does: test. When to use it: test."
        ---
        ## How To Use
        Step 1.
    """)
    errors = ManusSkillValidator.validate_manus_skill(valid_skill)
    assert len(errors) == 0

    invalid_skill = inspect.cleandoc("""
        ---
        name: Invalid Name
        description: <bracket>
        ---
        Missing required section here.
    """)
    errors = ManusSkillValidator.validate_manus_skill(invalid_skill)
    assert len(errors) > 0
    assert any("Invalid name format" in e for e in errors)
    assert any("no angle brackets" in e for e in errors)
    assert any("Body missing a usage-related section" in e for e in errors)


@pytest.mark.parametrize(
    "skill_content",
    [
        "",
        "No frontmatter here.",
        "---",
    ],
)
def test_validate_manus_skill_missing_frontmatter(skill_content):
    errors = ManusSkillValidator.validate_manus_skill(skill_content)
    assert errors == ["SKILL.md must have YAML frontmatter delimited by '---'."]


@pytest.mark.parametrize("raw_fm", ["- a\n- b", "scalar"])
def test_validate_manus_skill_non_dict_frontmatter(raw_fm):
    errors = ManusSkillValidator.validate_manus_skill(f"---\n{raw_fm}\n---\n## How To Use\nok")
    assert errors == ["Frontmatter must be a non-empty YAML mapping."]


def test_validate_manus_skill_compatibility_field():
    valid = inspect.cleandoc("""
        ---
        name: compat-skill
        description: "What it does: x. When to use it: y."
        compatibility: Requires git and Python 3.10+
        ---
        ## Usage
        Run it.
    """)
    assert ManusSkillValidator.validate_manus_skill(valid) == []

    too_long = inspect.cleandoc(f"""
        ---
        name: compat-skill
        description: "What it does: x. When to use it: y."
        compatibility: {"x" * 501}
        ---
        ## Usage
        Run it.
    """)
    assert any("Invalid compatibility" in e for e in ManusSkillValidator.validate_manus_skill(too_long))


def test_validate_manus_skill_usage_section_requires_heading():
    prose_only = inspect.cleandoc("""
        ---
        name: prose-skill
        description: "What it does: x. When to use it: y."
        ---
        This has normal usage text without a heading.
    """)
    errors = ManusSkillValidator.validate_manus_skill(prose_only)
    assert any("Body missing a usage-related section" in e for e in errors)


def test_validate_manus_skill_non_string_description():
    skill = inspect.cleandoc("""
        ---
        name: num-desc
        description: 123
        ---
        ## How To Use
        Step 1.
    """)
    errors = ManusSkillValidator.validate_manus_skill(skill)
    assert any("non-empty string" in e for e in errors)
