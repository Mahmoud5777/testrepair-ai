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
