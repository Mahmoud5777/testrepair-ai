from difflib import unified_diff

import pytest

from testrepair.pipeline import patch_guard
from testrepair.pipeline.patch_guard import PatchError, apply_test_patch


S04_TEST = "tests/case_library.py"
S04_ORIGINAL = b"from library import Library\n\n\ndef test_value():\n    assert Library is not None\n"


@pytest.fixture
def import_workspace(tmp_path):
    source = tmp_path / S04_TEST
    source.parent.mkdir()
    source.write_bytes(S04_ORIGINAL)
    module = tmp_path / "catalog/library.py"
    module.parent.mkdir()
    module.write_bytes(b"class Library:\n    pass\n")
    return source


def import_diff(header, target=S04_TEST):
    return (
        f"--- a/{target}\n+++ b/{target}\n{header}\n"
        "-from library import Library\n+from catalog.library import Library\n"
    )


@pytest.mark.parametrize("path", ["library.py", "../outside.py", "tests/../library.py"])
def test_rejects_patch_outside_manifest(path, tmp_path):
    patch = f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-old\n+new\n"
    with pytest.raises(PatchError, match="not an authorized"):
        apply_test_patch(patch, tmp_path, frozenset({"tests/test_library.py"}))


@pytest.mark.parametrize("changed", [
    "def test_renamed():\n    assert len([1]) == 1\n",
    "def test_value():\n    assert True\n",
    "def test_value():\n    assert len([1]) == 1 or True\n",
    "def test_value():\n    assert len([1]) == len([1])\n",
    "def test_value():\n    assert (len([1]) == 1\n",
    "@pytest.mark.xfail\ndef test_value():\n    assert len([1]) == 1\n",
])
def test_rejects_removed_checks_and_syntax_errors(changed, tmp_path):
    target = "tests/test_library.py"
    initial = "def test_value():\n    assert len([1]) == 1\n"
    (tmp_path / "tests").mkdir()
    (tmp_path / target).write_text(initial, encoding="utf-8", newline="\n")
    patch = "".join(unified_diff(
        initial.splitlines(keepends=True), changed.splitlines(keepends=True),
        fromfile=f"a/{target}", tofile=f"b/{target}",
    ))
    with pytest.raises(PatchError):
        apply_test_patch(patch, tmp_path, frozenset({target}))
    assert (tmp_path / target).read_text(encoding="utf-8") == initial

def test_accepts_valid_patch_without_trailing_newline(tmp_path):
    target = "tests/test_library.py"
    initial = 'def test_value():\n    result = len([1])\n    assert result == 1\n'
    changed = 'def test_value():\n    result = len((1,))\n    assert result == 1\n'

    (tmp_path / "tests").mkdir()
    (tmp_path / target).write_text(initial, encoding="utf-8", newline="\n")

    patch = "".join(unified_diff(
        initial.splitlines(keepends=True),
        changed.splitlines(keepends=True),
        fromfile=f"a/{target}",
        tofile=f"b/{target}",
    )).rstrip("\n")

    apply_test_patch(patch, tmp_path, frozenset({target}))

    assert (tmp_path / target).read_text(encoding="utf-8") == changed


def test_repairs_bare_hunk_header_only_when_context_matches_uniquely(tmp_path):
    target = "tests/test_library.py"
    initial = "\n".join([
        "from library import Library", "", "",
        "def test_lookup_returns_the_expected_book_fields():",
        "    library = Library()",
        '    library.add_book("B7", "Algorithmique", 3)', "",
        '    result = library.find_book("B7")', "",
        '    assert (result.book_id, result.title, result.copies) == ("B7", "Algorithmique", 3)', "", "",
        "def test_new_book_has_its_initial_stock():",
        "    library = Library()",
        '    library.add_book("B2", "Git", 2)', "",
        '    assert library.available_copies("B2") == 2', "",
    ])
    (tmp_path / "tests").mkdir()
    (tmp_path / target).write_text(initial, encoding="utf-8", newline="\n")
    patch = "\n".join([
        "--- a/tests/test_library.py", "+++ b/tests/test_library.py", "@@",
        "     library = Library()",
        '     library.add_book("B7", "Algorithmique", 3)',
        " ",
        '     result = library.find_book("B7")',
        " ",
        '-    assert (result.book_id, result.title, result.copies) == ("B7", "Algorithmique", 3)',
        '+    assert (result["book_id"], result["title"], result["copies"]) == ("B7", "Algorithmique", 3)',
        "",
    ])

    apply_test_patch(patch, tmp_path, frozenset({target}), recover_hunks=True)

    updated = (tmp_path / target).read_text(encoding="utf-8")
    assert 'result["book_id"]' in updated
    assert 'assert library.available_copies("B2") == 2' in updated


def test_does_not_guess_location_for_ambiguous_bare_hunk(tmp_path):
    target = "tests/test_library.py"
    initial = "def test_one():\n    assert value == 1\n\ndef test_two():\n    assert value == 1\n"
    (tmp_path / "tests").mkdir()
    (tmp_path / target).write_text(initial, encoding="utf-8", newline="\n")
    patch = "\n".join([
        "--- a/tests/test_library.py", "+++ b/tests/test_library.py", "@@",
        "-    assert value == 1", "+    assert value == 2", "",
    ])

    with pytest.raises(PatchError, match="not unique"):
        apply_test_patch(patch, tmp_path, frozenset({target}), recover_hunks=True)


@pytest.mark.parametrize(("header", "prefix", "recover_hunks"), [
    ("@@ -1 +1 @@", b"", False),
    ("@@ -9,1 +9,1 @@", b"", True),
    ("@@ -1,2 +1,2 @@", b"", True),
    ("@@ -1,2 +1,2 @@", b"import pytest\n", True),
])
def test_rebuilds_s04_import_change_with_verified_context(
    header, prefix, recover_hunks, tmp_path, import_workspace,
):
    original = prefix + S04_ORIGINAL
    import_workspace.write_bytes(original)
    patch = import_diff(header)
    applied = apply_test_patch(patch, tmp_path, frozenset({S04_TEST}), recover_hunks=recover_hunks)
    assert applied != patch
    assert " def test_value():" in applied
    if prefix:
        assert " import pytest\n" in applied
    assert import_workspace.read_bytes() == original.replace(
        b"from library import Library", b"from catalog.library import Library",
    )


@pytest.mark.parametrize(("header", "message"), [
    ("@@ -1,2 +1,2 @@", "hunk size"),
    ("@@ -2 +2 @@", "original lines at the declared position"),
    ("@@ -1 +2 @@", "declared new line position"),
])
def test_default_mode_rejects_bad_counts_and_positions(header, message, tmp_path, import_workspace):
    with pytest.raises(PatchError, match=message):
        apply_test_patch(import_diff(header), tmp_path, frozenset({S04_TEST}))
    assert import_workspace.read_bytes() == S04_ORIGINAL


@pytest.mark.parametrize("header", [
    "@@ -1,2 +1 @@",
    "@@ -1 +1,2 @@",
    "@@ -1,9 +1,9 @@",
    "@@ -1,2 +2,2 @@",
    "@@ -0,2 +0,2 @@",
])
def test_rejects_inconsistent_count_reconstruction(header, tmp_path, import_workspace):
    with pytest.raises(PatchError, match="hunk"):
        apply_test_patch(import_diff(header), tmp_path, frozenset({S04_TEST}), recover_hunks=True)
    assert import_workspace.read_bytes() == S04_ORIGINAL


def test_counts_cannot_reconstruct_ambiguous_replacement(tmp_path, import_workspace):
    original = S04_ORIGINAL + b"\nfrom library import Library\n"
    import_workspace.write_bytes(original)
    with pytest.raises(PatchError, match="not unique"):
        apply_test_patch(import_diff("@@ -1,2 +1,2 @@"), tmp_path, frozenset({S04_TEST}), recover_hunks=True)
    assert import_workspace.read_bytes() == original


def test_reconstructed_context_cannot_overlap_another_edit(tmp_path, import_workspace):
    patch = import_diff("@@ -1,2 +1,2 @@") + "@@ -2 +2 @@\n-\n+# note\n"
    with pytest.raises(PatchError, match="overlap"):
        apply_test_patch(patch, tmp_path, frozenset({S04_TEST}), recover_hunks=True)
    assert import_workspace.read_bytes() == S04_ORIGINAL


def test_reconstructed_hunk_still_rejects_neutralized_assertion(tmp_path, import_workspace):
    patch = (
        f"--- a/{S04_TEST}\n+++ b/{S04_TEST}\n@@ -4,2 +4,2 @@\n"
        "-    assert Library is not None\n+    assert True\n"
    )
    with pytest.raises(PatchError, match="preserve test functions"):
        apply_test_patch(patch, tmp_path, frozenset({S04_TEST}), recover_hunks=True)
    assert import_workspace.read_bytes() == S04_ORIGINAL


def test_recovery_keeps_unlisted_test_and_source_files_unchanged(tmp_path, import_workspace):
    other = tmp_path / "tests/test_other.py"
    other.write_bytes(S04_ORIGINAL)
    module = tmp_path / "catalog/library.py"
    module_original = module.read_bytes()
    patch = import_diff("@@ -1,2 +1,2 @@") + import_diff("@@ -1 +1 @@", "tests/test_other.py")
    with pytest.raises(PatchError, match="not an authorized"):
        apply_test_patch(patch, tmp_path, frozenset({S04_TEST}), recover_hunks=True)
    assert import_workspace.read_bytes() == other.read_bytes() == S04_ORIGINAL
    assert module.read_bytes() == module_original


def test_restores_all_test_files_if_git_application_differs(tmp_path, import_workspace, monkeypatch):
    other_path = "tests/test_other.py"
    other = tmp_path / other_path
    other.write_bytes(S04_ORIGINAL)
    patch = import_diff("@@ -1,2 +1,2 @@") + import_diff("@@ -1 +1 @@", other_path)
    run_git = patch_guard.subprocess.run

    def apply_with_mismatch(command, **kwargs):
        result = run_git(command, **kwargs)
        if result.returncode == 0 and "--check" not in command:
            assert import_workspace.read_bytes() != S04_ORIGINAL
            assert other.read_bytes() != S04_ORIGINAL
            other.write_bytes(S04_ORIGINAL)
        return result

    monkeypatch.setattr(patch_guard.subprocess, "run", apply_with_mismatch)
    with pytest.raises(PatchError, match="exact validated changes"):
        apply_test_patch(patch, tmp_path, frozenset({S04_TEST, other_path}), recover_hunks=True)
    assert import_workspace.read_bytes() == other.read_bytes() == S04_ORIGINAL


def test_inconsistent_hunk_counts_are_rejected_without_mutation(tmp_path):
    target = "tests/test_value.py"
    (tmp_path / "tests").mkdir()
    source = tmp_path / target
    original = b"def test_value():\n    assert len([2]) == 2\n"
    source.write_bytes(original)
    patch = (
        f"--- a/{target}\n+++ b/{target}\n@@ -2,2 +2,1 @@\n"
        "-    assert len([2]) == 2\n+    assert len([2]) == 1\n"
    )
    with pytest.raises(PatchError, match="hunk size"):
        apply_test_patch(patch, tmp_path, frozenset({target}))
    assert source.read_bytes() == original
