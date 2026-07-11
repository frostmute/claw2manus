import argparse
import os
import shutil
import glob
import logging
import re
import yaml
from claw2manus.converter import SkillConverter
from claw2manus.fetcher import SkillFetcher
from claw2manus.validators import ManusSkillValidator

def on_unresolved_tool_cli(tool_name, default_instruction):
    print(f"\nUnresolved tool mapping found: '{tool_name}'")
    print(f"Default instruction: {default_instruction}")
    user_input = input("Enter custom instruction (or press Enter to use default): ").strip()
    return user_input if user_input else default_instruction

def _print_conversion_report(report: list[str]) -> None:
    print("\n--- Conversion Report ---")
    if report:
        for item in report:
            print(f"- {item}")
    else:
        print("No specific changes noted during conversion.")
    print("-------------------------")

def _derive_skill_name(input_path: str, manus_skill_content: str) -> str:
    # Try parsing yaml first
    try:
        cleaned_content = manus_skill_content.lstrip('\ufeff').strip()
        parts = re.split(r'^---\s*$', cleaned_content, maxsplit=2, flags=re.MULTILINE)
        if len(parts) > 2 and parts[0] == "":
            frontmatter = yaml.safe_load(parts[1])
            if frontmatter and frontmatter.get("name"):
                return frontmatter["name"]
    except Exception:
        pass
    
    # Fallback to directory/filename logic, avoiding '.' bug
    parent_dir = os.path.dirname(input_path)
    if parent_dir and parent_dir != "." and parent_dir != "/":
        return os.path.basename(parent_dir)
        
    base = os.path.basename(input_path)
    if base.lower() == "skill.md":
        # Check parent of parent, or use current directory name
        cwd_name = os.path.basename(os.getcwd())
        return cwd_name or "converted-skill"
        
    return base.replace(".md", "")

def save_conversion_results(output_dir, skill_name, content, report, original_path=None):
    os.makedirs(output_dir, exist_ok=True)
    
    # Save SKILL.md
    skill_path = os.path.join(output_dir, "SKILL.md")
    with open(skill_path, "w") as f:
        f.write(content)
    
    # Save CONVERSION_REPORT.md
    report_path = os.path.join(output_dir, "CONVERSION_REPORT.md")
    with open(report_path, "w") as f:
        f.write(f"# Conversion Report for {skill_name}\n\n")
        if report:
            for item in report:
                f.write(f"- {item}\n")
        else:
            f.write("No specific changes noted during conversion.\n")

    # Automatic soul.md generation
    if original_path:
        original_dir = os.path.dirname(original_path)
        claude_md_path = os.path.join(original_dir, "CLAUDE.md")
        if os.path.exists(claude_md_path):
            soul_md_path = os.path.join(output_dir, "soul.md")
            shutil.copy(claude_md_path, soul_md_path)
            print(f"Automatically generated soul.md from CLAUDE.md")

    return skill_path

def convert_skill(input_path: str, output_dir: str, dry_run: bool, interactive: bool = False, config_path: str = None):
    if not os.path.exists(input_path):
        print(f"Error: Input file not found at {input_path}")
        return

    converter = SkillConverter(config_path=config_path)
    
    with open(input_path, "r") as f:
        clawhub_skill_content = f.read()

    manus_skill_content, report = converter.convert(
        clawhub_skill_content, 
        interactive=interactive, 
        on_unresolved_tool=on_unresolved_tool_cli if interactive else None
    )

    _print_conversion_report(report)

    if not dry_run:
        skill_name = _derive_skill_name(input_path, manus_skill_content)
        output_skill_dir = os.path.join(output_dir, skill_name)
        save_conversion_results(output_skill_dir, skill_name, manus_skill_content, report, input_path)
        print(f"\nConverted skill saved to: {output_skill_dir}")
    else:
        print("\n--- Converted Skill (Dry Run) ---")
        print(manus_skill_content)
        print("---------------------------------")

def convert_all_skills(input_dir: str, output_dir: str, interactive: bool = False, config_path: str = None):
    if not os.path.isdir(input_dir):
        print(f"Error: Input directory not found at {input_dir}")
        return

    # Find all SKILL.md files recursively
    skill_files = glob.glob(os.path.join(input_dir, "**/SKILL.md"), recursive=True)
    
    if not skill_files:
        print(f"No SKILL.md files found in {input_dir}")
        return

    print(f"Found {len(skill_files)} skills to convert.")
    
    for skill_file in skill_files:
        print(f"\nProcessing: {skill_file}")
        
        converter = SkillConverter(config_path=config_path)
        with open(skill_file, "r") as f:
            content = f.read()
        
        manus_content, report = converter.convert(
            content, 
            interactive=interactive,
            on_unresolved_tool=on_unresolved_tool_cli if interactive else None
        )
        
        skill_name = _derive_skill_name(skill_file, manus_content)
        output_skill_dir = os.path.join(output_dir, skill_name)
        save_conversion_results(output_skill_dir, skill_name, manus_content, report, skill_file)
        print(f"Converted {skill_name} to {output_skill_dir}")

def fetch_and_convert_skill(skill_identifier: str, output_dir: str, interactive: bool = False, config_path: str = None):
    fetcher = SkillFetcher()
    converter = SkillConverter(config_path=config_path)

    print(f"Attempting to fetch skill: {skill_identifier}")
    clawhub_skill_content, skill_name = fetcher.fetch_skill(skill_identifier)

    if not clawhub_skill_content:
        print(f"Error: Could not fetch skill '{skill_identifier}'. Please check the identifier or URL.")
        return
    
    manus_skill_content, report = converter.convert(
        clawhub_skill_content,
        interactive=interactive,
        on_unresolved_tool=on_unresolved_tool_cli if interactive else None
    )

    _print_conversion_report(report)

    if not skill_name:
        skill_name = _derive_skill_name(skill_identifier, manus_skill_content)
        if not skill_name:
            skill_name = "fetched-skill"

    output_skill_dir = os.path.join(output_dir, skill_name)
    save_conversion_results(output_skill_dir, skill_name, manus_skill_content, report)
    print(f"\nFetched and converted skill saved to: {output_skill_dir}")

def validate_skill(skill_path: str):
    if not os.path.exists(skill_path):
        print(f"Error: Skill file not found at {skill_path}")
        return

    # If a directory is given, resolve to SKILL.md inside it
    if os.path.isdir(skill_path):
        skill_path = os.path.join(skill_path, "SKILL.md")
        if not os.path.exists(skill_path):
            print(f"Error: No SKILL.md found in directory {skill_path}")
            return

    with open(skill_path, "r") as f:
        skill_content = f.read()

    errors = ManusSkillValidator.validate_manus_skill(skill_content)

    if errors:
        print(f"\n--- Validation Errors for {skill_path} ---")
        for error in errors:
            print(f"- {error}")
        print("------------------------------------------")
    else:
        print(f"\nSkill {skill_path} is valid according to Manus requirements.")

def main():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    parser = argparse.ArgumentParser(description="Convert ClawHub SKILL.md to Manus-compatible skills.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Convert command
    convert_parser = subparsers.add_parser("convert", help="Convert a local ClawHub SKILL.md file.")
    convert_parser.add_argument("input_path", help="Path to the ClawHub SKILL.md file.")
    convert_parser.add_argument("--output", "-o", default=".", help="Output directory for the converted skill.")
    convert_parser.add_argument("--dry-run", action="store_true", help="Show conversion report and output without saving.")
    convert_parser.add_argument("--interactive", "-i", action="store_true", help="Enable interactive tool mapping.")
    convert_parser.add_argument("--config", "-c", default=None, help="Path to custom config.yaml file.")
    convert_parser.set_defaults(func=lambda args: convert_skill(args.input_path, args.output, args.dry_run, args.interactive, args.config))

    # Convert-all command
    convert_all_parser = subparsers.add_parser("convert-all", help="Convert all SKILL.md files in a directory.")
    convert_all_parser.add_argument("input_dir", help="Directory to search for SKILL.md files.")
    convert_all_parser.add_argument("--output", "-o", default="converted_skills", help="Output directory.")
    convert_all_parser.add_argument("--interactive", "-i", action="store_true", help="Enable interactive tool mapping.")
    convert_all_parser.add_argument("--config", "-c", default=None, help="Path to custom config.yaml file.")
    convert_all_parser.set_defaults(func=lambda args: convert_all_skills(args.input_dir, args.output, args.interactive, args.config))

    # Fetch-and-convert command
    fetch_parser = subparsers.add_parser("fetch-and-convert", help="Fetch a skill from ClawHub and convert it.")
    fetch_parser.add_argument("skill_identifier", help="Skill name or full GitHub raw URL.")
    fetch_parser.add_argument("--output", "-o", default=".", help="Output directory.")
    fetch_parser.add_argument("--interactive", "-i", action="store_true", help="Enable interactive tool mapping.")
    fetch_parser.add_argument("--config", "-c", default=None, help="Path to custom config.yaml file.")
    fetch_parser.set_defaults(func=lambda args: fetch_and_convert_skill(args.skill_identifier, args.output, args.interactive, args.config))

    # Validate command
    validate_parser = subparsers.add_parser("validate", help="Validate an existing Manus SKILL.md file.")
    validate_parser.add_argument("skill_path", help="Path to the Manus SKILL.md file or directory containing it.")
    validate_parser.set_defaults(func=lambda args: validate_skill(args.skill_path))

    args = parser.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()

