import os
import tempfile
import pytest
from unittest.mock import patch, MagicMock
from claw2manus.cli import _derive_skill_name, convert_skill, convert_all_skills

def test_derive_skill_name_from_frontmatter():
    content = """---
name: custom-yaml-name
description: "what it does: test. when to use it: test."
---
## How To Use
Step 1.
"""
    derived = _derive_skill_name("some/path/SKILL.md", content)
    assert derived == "custom-yaml-name"

def test_derive_skill_name_fallback():
    # If frontmatter has no name or invalid yaml
    content = "invalid yaml content"
    derived = _derive_skill_name("some/my-skill-dir/SKILL.md", content)
    assert derived == "my-skill-dir"

    # If parent dir is '.'
    derived = _derive_skill_name("SKILL.md", content)
    # should fallback to current directory name or default
    assert derived == os.path.basename(os.getcwd())

def test_convert_skill_missing_file():
    with patch('builtins.print') as mock_print:
        convert_skill("non_existent_file.md", "out_dir", False)
        mock_print.assert_called_with("Error: Input file not found at non_existent_file.md")

def test_convert_skill_success():
    with tempfile.TemporaryDirectory() as tmpdir:
        input_file = os.path.join(tmpdir, "SKILL.md")
        with open(input_file, "w") as f:
            f.write("""---
name: sample-skill
description: "what it does: sample. when to use it: sample."
---
## How To Use
Step 1.
""")
        output_dir = os.path.join(tmpdir, "output")
        convert_skill(input_file, output_dir, False)
        
        # Verify output files
        expected_skill_dir = os.path.join(output_dir, "sample-skill")
        assert os.path.exists(expected_skill_dir)
        assert os.path.exists(os.path.join(expected_skill_dir, "SKILL.md"))
        assert os.path.exists(os.path.join(expected_skill_dir, "CONVERSION_REPORT.md"))
