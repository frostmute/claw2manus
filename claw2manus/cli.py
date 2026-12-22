import argparse
import difflib
import glob
import logging
import os
import re
import shutil
import sys
from pathlib import Path, PurePosixPath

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


def _print_diff(input_path: str, input_text: str, output_text: str) -> None:
    """Print a unified diff between the input SKILL.md and the converted output.

    Useful when reviewing what the converter actually changed — `--dry-run`
    shows the full output, but a diff highlights exactly which lines moved.
    """
    from_name = os.path.basename(input_path) if input_path else "input.md"
    diff = difflib.unified_diff(
        input_text.splitlines(),
        output_text.splitlines(),
        fromfile=f"a/{from_name}",
        tofile=f"b/{from_name}",
        lineterm="",
    )
    lines = list(diff)
    if not lines:
        print("\nNo textual changes (only frontmatter/reporting).")
        return
    print("\n--- Unified Diff (input -> output) ---")
    for line in lines:
        print(line)
    print("--------------------------------------")

def save_conversion_results(output_dir, skill_name, content, report, original_path=None, resources=None):
    if original_path and resources:
        raise ValueError("Cannot combine local and remote supporting files")
    output = Path(output_dir).resolve()
    prepared_resources = []
    for name, data in (resources or {}).items():
        relative = PurePosixPath(name)
        if (not name or "\\" in name or ":" in name or relative.is_absolute() or not relative.parts or
                any(part in {".", ".."} for part in relative.parts) or
                relative.parts[0].lower() in {"skill.md", "conversion_report.md"}):
            raise ValueError(f"Unsafe supporting file path: {name!r}")
        destination = output.joinpath(*relative.parts)
        if not destination.resolve().is_relative_to(output):
            raise ValueError(f"Unsafe supporting file path: {name!r}")
        prepared_resources.append((destination, data))
    if original_path:
        source = Path(original_path).resolve().parent
        if output == source or output.is_relative_to(source):
            raise ValueError(f"Output directory must not be inside the input skill: {output_dir}")
    # Never overwrite an existing skill or its resources, including through a symlink.
    os.makedirs(output_dir, exist_ok=False)

    if original_path:
        def ignore_generated(directory, names):
            if Path(directory).resolve() == source:
                excluded = {Path(original_path).name.lower(), "skill.md", "conversion_report.md"}
                return {name for name in names if name.lower() in excluded}
            return set()

        shutil.copytree(source, output, dirs_exist_ok=True, symlinks=True, ignore=ignore_generated)
    for destination, data in prepared_resources:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    # Save SKILL.md
    skill_path = os.path.join(output_dir, "SKILL.md")
    with open(skill_path, "w", encoding="utf-8") as f:
        f.write(content)

    # Save CONVERSION_REPORT.md
    report_path = os.path.join(output_dir, "CONVERSION_REPORT.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(f"# Conversion Report for {skill_name}\n\n")
        if report:
            f.writelines(f"- {item}\n" for item in report)
        else:
            f.write("No specific changes noted during conversion.\n")

    # Preserve existing Manus files; otherwise derive them from their source equivalents.
    for source_name, target_name in (("CLAUDE.md", "soul.md"), ("AGENTS.md", "subtasks.md")):
        original = output / source_name
        target = output / target_name
        if original.is_file() and not original.is_symlink() and not (target.exists() or target.is_symlink()):
            shutil.copy2(original, target)
            print(f"Automatically generated {target_name} from {source_name}")

    return skill_path


def convert_skill(
    input_path: str,
    output_dir: str,
    dry_run: bool,
    interactive: bool = False,
    show_diff: bool = False,
) -> int:
    if not os.path.exists(input_path):
        print(f"Error: Skill file not found at {input_path}")
        return 1

    converter = SkillConverter()

    with open(input_path, encoding="utf-8") as f:
        clawhub_skill_content = f.read()

    manus_skill_content, report = converter.convert(
        clawhub_skill_content,
        interactive=interactive,
        on_unresolved_tool=on_unresolved_tool_cli if interactive else None,
    )

    _print_conversion_report(report)

    if converter.conversion_failed:
        return 1

    if show_diff:
        _print_diff(input_path, clawhub_skill_content, manus_skill_content)

    if not dry_run:
        # derive skill name from directory or file name
        parent_dir = os.path.dirname(input_path)
        if not parent_dir or parent_dir == ".":
            skill_name = os.path.basename(input_path).removesuffix(".md")
        else:
            skill_name = os.path.basename(parent_dir) or "converted-skill"
        skill_name = _safe_dir_name(skill_name)

        output_skill_dir = os.path.join(output_dir, skill_name)
        save_conversion_results(output_skill_dir, skill_name, manus_skill_content, report, input_path)
        print(f"\nConverted skill saved to: {output_skill_dir}")
    else:
        print("\n--- Converted Skill (Dry Run) ---")
        print(manus_skill_content)
        print("---------------------------------")
    return int(bool(converter.validation_errors))

def _safe_dir_name(name: str) -> str:
    """Sanitize a string for use as an output directory name.

    Strips path separators and traversal sequences so a malformed skill_name
    (e.g. derived from a fetched URL) cannot escape the output directory.
    Returns 'converted-skill' when nothing usable remains.
    """
    # Replace path separators and traversal characters with '-'
    cleaned = re.sub(r"[\\/]+", "-", name)
    cleaned = cleaned.replace("..", "-")
    cleaned = cleaned.strip().strip(".-")
    if not cleaned or not re.match(r"^[A-Za-z0-9._-]+$", cleaned):
        return "converted-skill"
    return cleaned


def _skill_name_from_path(skill_file: str, input_dir: str) -> str:
    """Derive a stable, collision-resistant skill name from a SKILL.md path.

    Uses the path relative to input_dir so multiple skills under a single
    parent directory (e.g. input/author/{a,b}/SKILL.md) don't overwrite each
    other. Falls back to the immediate parent directory name if input_dir
    isn't a prefix of skill_file.
    """
    abs_input = os.path.abspath(input_dir)
    abs_skill = os.path.abspath(skill_file)
    try:
        rel = os.path.relpath(abs_skill, abs_input)
    except ValueError:
        return os.path.basename(os.path.dirname(abs_skill)) or "converted-skill"
    # If input_dir isn't a prefix of skill_file, relpath starts with '..'.
    # Fall back to the immediate parent directory's name so we don't emit
    # traversal sequences as part of a derived name.
    if rel.split(os.sep)[0] == "..":
        return os.path.basename(os.path.dirname(abs_skill)) or "converted-skill"
    parts = rel.split(os.sep)
    # drop the trailing SKILL.md
    parts = parts[:-1]
    if not parts:
        return os.path.basename(skill_file).removesuffix(".md") or "converted-skill"
    # Use the full relative path joined with '-' to preserve disambiguation
    return "-".join(parts) if len(parts) > 1 else parts[0]


def convert_all_skills(input_dir: str, output_dir: str, interactive: bool = False) -> int:
    # Find all SKILL.md files recursively in deterministic order
    skill_files = sorted(glob.glob(os.path.join(input_dir, "**/SKILL.md"), recursive=True))
    input_root = Path(input_dir).resolve()
    output_root = Path(output_dir).resolve()
    if output_root != input_root and output_root.is_relative_to(input_root):
        skill_files = [path for path in skill_files if not Path(path).resolve().is_relative_to(output_root)]

    if not skill_files:
        print(f"No SKILL.md files found in {input_dir}")
        return 1

    print(f"Found {len(skill_files)} skills to convert.")

    converter = SkillConverter()
    failed = False
    used_names = set()
    for skill_file in skill_files:
        print(f"\nProcessing: {skill_file}")
        base_name = _safe_dir_name(_skill_name_from_path(skill_file, input_dir))
        skill_name = base_name
        suffix = 2
        while skill_name in used_names or os.path.lexists(os.path.join(output_dir, skill_name)):
            skill_name = f"{base_name}-{suffix}"
            suffix += 1
        used_names.add(skill_name)
        try:
            with open(skill_file, encoding="utf-8") as f:
                content = f.read()

            manus_content, report = converter.convert(
                content,
                interactive=interactive,
                on_unresolved_tool=on_unresolved_tool_cli if interactive else None,
            )
            if converter.conversion_failed:
                _print_conversion_report(report)
                failed = True
                continue
            output_skill_dir = os.path.join(output_dir, skill_name)
            save_conversion_results(output_skill_dir, skill_name, manus_content, report, skill_file)
            print(f"Converted {skill_name} to {output_skill_dir}")
            failed = failed or bool(converter.validation_errors)
        except (OSError, UnicodeError, ValueError) as exc:
            print(f"Error converting {skill_file}: {exc}")
            failed = True
    return int(failed)


def fetch_and_convert_skill(skill_identifier: str, output_dir: str, interactive: bool = False) -> int:
    converter = SkillConverter()
    fetcher = SkillFetcher()

    print(f"Attempting to fetch skill: {skill_identifier}")
    clawhub_skill_content, skill_name = fetcher.fetch_skill(skill_identifier)

    if not clawhub_skill_content:
        print(f"Error: Could not fetch skill '{skill_identifier}'. Please check the identifier or URL.")
        return 1

    if not skill_name:
        # Derive a name if not explicitly found during fetch
        leaf = skill_identifier.rstrip("/").split("/")[-1].removesuffix(".md")
        skill_name = "" if leaf.upper() == "SKILL" else leaf.strip("-")
        if not skill_name:
            skill_name = "fetched-skill"
    skill_name = _safe_dir_name(skill_name)

    manus_skill_content, report = converter.convert(
        clawhub_skill_content,
        interactive=interactive,
        on_unresolved_tool=on_unresolved_tool_cli if interactive else None,
    )

    _print_conversion_report(report)

    if converter.conversion_failed:
        return 1

    resources_failed = False
    try:
        resources = fetcher.fetch_related_files()
    except (OSError, ValueError) as exc:
        message = f"Could not retrieve the skill's supporting files: {exc}"
        print(f"Warning: {message}")
        report.append(message)
        resources = {}
        resources_failed = True
    output_skill_dir = os.path.join(output_dir, skill_name)
    save_conversion_results(output_skill_dir, skill_name, manus_skill_content, report, resources=resources)
    print(f"\nFetched and converted skill saved to: {output_skill_dir}")
    return int(resources_failed or bool(converter.validation_errors))


def validate_skill(skill_path: str) -> int:
    if not os.path.exists(skill_path):
        print(f"Error: Skill file not found at {skill_path}")
        return 1

    # If a directory is given, resolve to SKILL.md inside it
    if os.path.isdir(skill_path):
        skill_path = os.path.join(skill_path, "SKILL.md")
        if not os.path.exists(skill_path):
            print(f"Error: No SKILL.md found in directory {skill_path}")
            return 1

    with open(skill_path, encoding="utf-8") as f:
        skill_content = f.read()

    errors = ManusSkillValidator.validate_manus_skill(skill_content)

    if errors:
        print(f"\n--- Validation Errors for {skill_path} ---")
        for error in errors:
            print(f"- {error}")
        print("------------------------------------------")
        return 1
    else:
        print(f"\nSkill {skill_path} is valid according to Manus requirements.")
        return 0

def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = argparse.ArgumentParser(description="Convert ClawHub SKILL.md to Manus-compatible skills.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Convert command
    convert_parser = subparsers.add_parser("convert", help="Convert a local ClawHub SKILL.md file.")
    convert_parser.add_argument("input_path", help="Path to the ClawHub SKILL.md file.")
    convert_parser.add_argument("--output", "-o", default=".", help="Output directory for the converted skill.")
    convert_parser.add_argument("--dry-run", action="store_true", help="Show conversion report and output without saving.")
    convert_parser.add_argument("--diff", action="store_true", dest="show_diff", help="Show a unified diff between input and output (in addition to the report).")
    convert_parser.add_argument("--interactive", "-i", action="store_true", help="Enable interactive tool mapping.")
    convert_parser.set_defaults(func=lambda args: convert_skill(args.input_path, args.output, args.dry_run, args.interactive, args.show_diff))

    # Convert-all command
    convert_all_parser = subparsers.add_parser("convert-all", help="Convert all SKILL.md files in a directory.")
    convert_all_parser.add_argument("input_dir", help="Directory to search for SKILL.md files.")
    convert_all_parser.add_argument("--output", "-o", default="converted_skills", help="Output directory.")
    convert_all_parser.add_argument("--interactive", "-i", action="store_true", help="Enable interactive tool mapping.")
    convert_all_parser.set_defaults(func=lambda args: convert_all_skills(args.input_dir, args.output, args.interactive))

    # Fetch-and-convert command
    fetch_parser = subparsers.add_parser("fetch-and-convert", help="Fetch a skill from ClawHub and convert it.")
    fetch_parser.add_argument("skill_identifier", help="Skill name or full GitHub raw URL.")
    fetch_parser.add_argument("--output", "-o", default=".", help="Output directory.")
    fetch_parser.add_argument("--interactive", "-i", action="store_true", help="Enable interactive tool mapping.")
    fetch_parser.set_defaults(func=lambda args: fetch_and_convert_skill(args.skill_identifier, args.output, args.interactive))

    # Validate command
    validate_parser = subparsers.add_parser("validate", help="Validate an existing Manus SKILL.md file.")
    validate_parser.add_argument("skill_path", help="Path to the Manus SKILL.md file or directory containing it.")
    validate_parser.set_defaults(func=lambda args: validate_skill(args.skill_path))

    args = parser.parse_args()
    try:
        return args.func(args)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
