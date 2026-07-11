import pytest
import inspect
from claw2manus.converter import SkillConverter

def test_basic_conversion():
    converter = SkillConverter()
    clawhub_skill = inspect.cleandoc("""
        ---
        name: Test Skill
        description: "A test skill."
        ---
        # Body
        ~/.openclaw/workspace/test
        sessions_list
    """)
    manus_content, report = converter.convert(clawhub_skill)
    
    assert "name: test-skill" in manus_content
    assert "What it does: A test skill." in manus_content
    assert "/home/ubuntu/workspace/test" in manus_content
    assert "Manus: Use `shell` tool" in manus_content
    assert any("Replaced OpenClaw tool 'sessions_list'" in item for item in report)

def test_stdio_detection():
    converter = SkillConverter()
    clawhub_skill = inspect.cleandoc("""
        ---
        name: Stdio Test
        description: "Testing stdio detection."
        ---
        # Body
        python script.py
        grep "pattern" file.txt
    """)
    manus_content, report = converter.convert(clawhub_skill)
    
    assert any("Potential stdio-only tool detected (Script execution)" in item for item in report)
    assert any("Potential stdio-only tool detected (Text processing utilities)" in item for item in report)

def test_missing_description():
    converter = SkillConverter()
    clawhub_skill = inspect.cleandoc("""
        ---
        name: No Description
        ---
        # Body
    """)
    manus_content, report = converter.convert(clawhub_skill)
    # Check if placeholder contains both required phrases
    assert "What it does:" in manus_content
    assert "When to use it:" in manus_content

def test_validation_error_in_report():
    converter = SkillConverter()
    # Name too long
    clawhub_skill = inspect.cleandoc("""
        ---
        name: a-very-long-name-that-exceeds-sixty-four-characters-and-should-trigger-a-validation-error-if-not-truncated
        description: "Testing validation."
        ---
        # Body
        ## How To Use
        Step 1.
    """)
    manus_content, report = converter.convert(clawhub_skill)
    assert any("Truncated skill name" in item for item in report)

def test_allowed_tools_updating():
    converter = SkillConverter()
    clawhub_skill = inspect.cleandoc("""
        ---
        name: Allowed Tools Test
        description: "Testing tool translation."
        allowed-tools:
          - sessions_list
          - some_other_tool
        ---
        # Body
        ## How To Use
        sessions_list is used here.
    """)
    manus_content, report = converter.convert(clawhub_skill)
    assert "allowed-tools:" in manus_content
    # sessions_list should be mapped to include shell or gws
    assert "shell" in manus_content
    assert "gws" in manus_content
    assert "sessions_list" not in manus_content

def test_bom_stripping():
    converter = SkillConverter()
    # Add BOM character at the start
    clawhub_skill = "\ufeff---\nname: bom-test\ndescription: \"what it does and when to use it description.\"\n---\n# Body\n## How To Use\nStep 1."
    manus_content, report = converter.convert(clawhub_skill)
    assert "name: bom-test" in manus_content
    assert not any("delimiters" in item for item in report)


