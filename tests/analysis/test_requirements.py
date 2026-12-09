from pathlib import Path

import pytest


def write(root, name, body):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body if isinstance(body, bytes) else body.encode("utf-8"))
    return path


def test_readme_requirements_keep_provenance_and_stable_ids(tmp_path):
    from testrepair.analysis.requirements import RequirementsCollector

    path = write(tmp_path, "README.md", "# Example\n\n## Requirements\n\n- A total must include tax.\n"
                     "  The same rounding applies to every order.\n\n## Installation\n\nInstall the package.\n")
    collector = RequirementsCollector()
    result = collector.collect(tmp_path)
    requirement, = result.items
    assert result.status == "available"
    assert requirement.source_file == str(path)
    assert (requirement.relative_path, requirement.section) == ("README.md", "Example / Requirements")
    assert (requirement.start_line, requirement.end_line) == (5, 6)
    assert requirement.text == "A total must include tax. The same rounding applies to every order."
    path.write_text("\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    moved, = collector.collect(tmp_path).items
    assert (moved.id, moved.start_line, moved.end_line) == (requirement.id, 6, 7)


def test_multiple_paths_and_custom_patterns_support_markdown_and_text(tmp_path):
    from testrepair.analysis.requirements import RequirementsCollector

    write(tmp_path, "README.md", "The parser must accept UTF-8.\n")
    write(tmp_path, "docs/expected.md", "## Acceptance criteria\n\n- Invalid rows are skipped.\n")
    write(tmp_path, "product notes/spec/output.txt", "Results shall be sorted by name.\n")
    result = RequirementsCollector(("README.md", "docs/*.md", "product notes/**/*.txt")).collect(tmp_path)
    assert {item.relative_path for item in result.items} == {
        "README.md", "docs/expected.md", "product notes/spec/output.txt",
    }
    assert len({item.id for item in result.items}) == 3


@pytest.mark.parametrize("kind", ["empty", "no_requirements", "unsupported", "malformed", "binary", "oversized"])
def test_unusable_documents_are_reported(kind, tmp_path):
    from testrepair.analysis.requirements import RequirementsCollector

    name, body = {
        "empty": ("README.md", ""),
        "no_requirements": ("README.md", "# Welcome\n\nThe project is a demo."),
        "unsupported": ("requirements.pdf", "Users must be able to sign in."),
        "malformed": ("README.md", b"The parser must accept invalid UTF-8: \xff\xfe"),
        "binary": ("README.md", b"An embedded\x00byte must not be interpreted as documentation."),
        "oversized": ("README.md", "The queue must be empty.\n" * 250),
    }[kind]
    write(tmp_path, name, body)
    result = RequirementsCollector(("*",), max_file_bytes=100).collect(tmp_path)
    assert result.status == "unavailable" and result.items == ()
    assert result.warnings


def test_collect_skips_private_generated_content_and_code(tmp_path, monkeypatch):
    from testrepair.analysis.requirements import RequirementsCollector

    monkeypatch.setenv("COLLECTION_TEST_PASSWORD", "fixture-known-private-value")
    from testrepair.pipeline.external_runner import execution_redactor

    write(tmp_path, ".env.txt", "The password must be fixture-env-file.")
    write(tmp_path, "docs/output/README.md", "The footer must show fixture-generated.")
    write(tmp_path, "docs/credentials.md", "The header must show fixture-credential-file.")
    write(tmp_path, "README.md", """# Requirements

- Password: fixture-inline-secret
- The raw fixture-known-private-value must remain hidden.
- The endpoint must accept https://user:fixture-url-secret@example.test.
- The parser must keep original timestamps.

```text
A token must be fixture-code-secret.
```

-----BEGIN PRIVATE KEY-----
The private key must contain fixture-private-key.
-----END PRIVATE KEY-----
""")
    result = RequirementsCollector(("**/*",), redact=execution_redactor()).collect(tmp_path)
    item, = result.items
    assert item.text == "The parser must keep original timestamps."
    assert "fixture-" not in repr(result)


def test_extraction_limit_and_paths_stay_inside_project(tmp_path):
    from testrepair.analysis.requirements import RequirementsCollector

    project = tmp_path / "external project"
    outside = write(tmp_path, "outside.md", "A path must contain fixture-external-data.")
    write(project, "spec.md", "# Requirements\n\n- First behavior.\n- Second behavior.\n")
    if not Path.cwd().drive:
        (project / "linked.md").symlink_to(outside)
    with pytest.raises(ValueError, match="relative"):
        RequirementsCollector(("../*.md",))
    with pytest.raises(ValueError, match="relative"):
        RequirementsCollector(("D:/project/*.md",))
    with pytest.raises(ValueError, match="relative"):
        RequirementsCollector(("README.md:secret",))
    result = RequirementsCollector(("*.md",), max_requirements=1).collect(project)
    assert [item.text for item in result.items] == ["First behavior."]
    assert any("limite" in warning.lower() for warning in result.warnings)
