# Changelog

All notable changes to `claw2manus` are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.1] — 2026-12-13

### Changed
- The `release` workflow now builds the GitHub Release body from the
  `CHANGELOG.md` section that matches the pushed tag. GitHub's generated
  notes are used only when that section is missing.
- `body_path` and `generate_release_notes` are now mutually exclusive in the
  `publish` job, so a release body is never a mix of changelog text and
  generated notes.
- The `publish` job checks out the repository so it can read `CHANGELOG.md`.

## [0.3.0] — 2026-12-08

### Added
- `fetch-and-convert` now saves a skill's supporting files (scripts, assets,
  nested directories) next to the converted `SKILL.md`, using the ClawHub
  version inventory or the GitHub contents API.
- `AGENTS.md` is copied to `subtasks.md` alongside the existing `CLAUDE.md`
  to `soul.md` copy. Existing Manus files are never replaced.
- `SkillConverter.conversion_failed` and `SkillConverter.validation_errors`
  so callers can tell malformed input apart from a valid conversion that
  only has lint warnings.
- Regression suite in `tests/test_audit_regressions.py` covering output
  directory safety, supporting-file paths, exit codes, frontmatter failures
  and ambiguous fetch results.

### Changed
- Every subcommand returns a meaningful exit code: `0` on success, `1` on
  validation errors, a fatal conversion failure or a failed fetch.
  `main()` turns `OSError`, `UnicodeError` and `ValueError` into exit `1`
  instead of a traceback.
- `convert` and `convert-all` refuse to write into an existing output
  directory or one inside the input skill. `convert-all` disambiguates
  colliding names with `-2`, `-3`, … instead of overwriting.
- Local supporting files are copied with the skill, including nested
  directories. Symlinks are preserved but never followed.
- `fetch-and-convert` resolves names through ClawHub's public file API
  first. An ambiguous slug (HTTP 409) is reported instead of being resolved
  to an arbitrary author.
- GitHub author discovery only runs with `GITHUB_TOKEN` set, and only
  accepts a single unambiguous `skills/<author>/<name>/SKILL.md` match.
- Tool replacements match whole identifiers, so `sessions_list2` and
  `my_sessions_list_backup` are left untouched.
- The required-section check accepts only real Markdown headings (ATX or
  setext) outside fenced code blocks, not prose mentions or code samples.
- Frontmatter validation rejects non-mapping frontmatter and non-string
  keys with a clear report entry.
- Fetched `SKILL.md` content is decoded as UTF-8, and all file reads and
  writes declare UTF-8 explicitly.

### Fixed
- A malformed `SKILL.md` (invalid YAML, non-mapping frontmatter, non-string
  `name`) no longer crashes or gets written out; the error is reported and
  the command exits nonzero.
- Non-HTTPS URLs are refused before any request, so `GITHUB_TOKEN` is never
  sent over plaintext.
- Supporting files whose server-supplied paths contain `..`, absolute paths,
  backslashes or drive letters — or that collide with `SKILL.md` or
  `CONVERSION_REPORT.md` — are rejected.
- A ClawHub skill whose digest changed between fetching `SKILL.md` and its
  supporting files is reported instead of producing a mismatched skill.
- GitHub download URLs that do not point at `raw.githubusercontent.com`
  over HTTPS are rejected.

### Removed
- `beautifulsoup4` dependency; `clawhub.ai` HTML scraping is replaced by the
  public file API.

## [0.2.0] — 2026-09-20

### Added
- `convert --diff` flag for unified-diff review of a single conversion.
- Plugin-style `body_rules` in `config.yaml` so users can add their own
  body substitutions without editing source.
- `SkillConverter.add_rule(...)` API for programmatic rule registration
  with up-front regex validation.
- Optional `GITHUB_TOKEN` support that lifts GitHub's request limit from
  60 to 5,000 req/hr when set.
- End-to-end integration tests in `tests/test_integration.py` against a
  synthetic three-skill fixture repo.
- GitHub Actions workflow running `pytest` on Python 3.10, 3.11, 3.12.
- `pre-commit` configuration with `ruff` and hygiene hooks.
- `pyproject.toml` with project metadata and tool configuration.

### Changed
- `CLAUDE.md` and `AGENTS.md` references are now replaced with the literal
  filenames `soul.md` and `subtasks.md` (not long-form prose) using
  word-bounded regexes.
- Descriptions containing `<` or `>` are now *rejected* instead of silently
  stripped, so validators can flag empty descriptions clearly.
- Empty / null frontmatter values (`""`, `None`, `[]`, `{}`) are dropped
  before `yaml.dump` so output never contains `metadata: null` noise.
- `_safe_dir_name()` and `_skill_name_from_path()` helpers sanitize output
  directory names to prevent `..` traversal and to disambiguate skills
  under a shared author.
- `setup.py` removed in favor of declarative `pyproject.toml`.

### Fixed
- The committed example output (`examples/output/.../SKILL.md`) showed
  malformed filename replacement and now matches the converter's actual
  output.
- The duplicated `~/.openclaw/` path-replacement now has an explicit
  `id` and `log` template that reports accurate occurrence counts.
- The "Replaced CLAUDE.md" report entry no longer fires when zero matches
  were made.

## [0.1.0] — Initial release

- Batch conversion (`convert-all`)
- Skill fetching from ClawHub / GitHub (`fetch-and-convert`)
- Interactive tool-replacement overrides (`--interactive`)
- Manus skill validation (`validate`)
- Conversion-report generation (`CONVERSION_REPORT.md`)
- Bundled `config.yaml` with tool replacements and stdio patterns

[Unreleased]: https://github.com/frostmute/claw2manus/compare/0.3.1...HEAD
[0.3.1]: https://github.com/frostmute/claw2manus/releases/tag/v0.3.1
[0.3.0]: https://github.com/frostmute/claw2manus/releases/tag/v0.3.0
[0.2.0]: https://github.com/frostmute/claw2manus/releases/tag/0.2.0
[0.1.0]: https://github.com/frostmute/claw2manus/releases/tag/v0.1.0
