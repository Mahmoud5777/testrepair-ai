from difflib import unified_diff

import pytest

from testrepair.pipeline.patch_guard import PatchError, apply_test_patch


@pytest.mark.parametrize("path", ["library.py", "../outside.py", "tests/../library.py"])
def test_rejects_patch_outside_manifest(path, tmp_path):
    patch = f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-old\n+new\n"
    with pytest.raises(PatchError, match="not an authorized"):
        apply_test_patch(patch, tmp_path, frozenset({"tests/test_library.py"}))


@pytest.mark.parametrize("changed", [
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

    apply_test_patch(patch, tmp_path, frozenset({target}))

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
        apply_test_patch(patch, tmp_path, frozenset({target}))


def test_rebuilds_s04_import_change_with_verified_context(tmp_path):
    target = "tests/case_library.py"
    (tmp_path / "tests").mkdir()
    (tmp_path / "catalog").mkdir()
    (tmp_path / "catalog/library.py").write_text("class Library:\n    pass\n", encoding="utf-8")
    source = tmp_path / target
    source.write_bytes(b"from library import Library\n\n\ndef test_value():\n    assert Library is not None\n")
    patch = (
        f"--- a/{target}\n+++ b/{target}\n@@ -9,1 +9,1 @@\n"
        "-from library import Library\n+from catalog.library import Library\n"
    )
    applied = apply_test_patch(patch, tmp_path, frozenset({target}))
    assert applied != patch
    assert "     assert Library is not None" in applied or " def test_value():" in applied
    assert source.read_bytes().endswith(b"    assert Library is not None\n")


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
