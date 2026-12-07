import pytest

from testrepair.ai.patch_validator import (
    InvalidPatch,
    validate_patch,
)


def valid_diff():
    return """--- a/scenarios/S04/tests/test_import.py
+++ b/scenarios/S04/tests/test_import.py
@@ -1,3 +1,3 @@
-from old_module import Library
+from new_module import Library
 def test_import():
     assert Library is not None
"""


def test_accepts_patch_inside_current_scenario_tests():
    result = validate_patch(valid_diff(), scenario_id="S04")
    assert result.valid is True
    assert result.files == ("scenarios/S04/tests/test_import.py",)


@pytest.mark.parametrize("counts", ["@@ -1,4 +1,4 @@", "@@ -1,4 +1,3 @@"])
def test_rejects_overcount_when_no_workspace_is_available(counts):
    patch = valid_diff().replace("@@ -1,3 +1,3 @@", counts)
    with pytest.raises(InvalidPatch, match="Compteurs"):
        validate_patch(patch, scenario_id="S04")


def test_accepts_single_line_replacement_with_implicit_counts():
    patch = """--- a/tests/test_import.py
+++ b/tests/test_import.py
@@ -1 +1 @@
-from old_module import Library
+from new_module import Library
"""
    assert validate_patch(patch).files == ("tests/test_import.py",)


@pytest.mark.parametrize(
    "path",
    [
        "../src/library.py",
        "/tmp/tests/test_x.py",
        "C:/project/tests/test_x.py",
        "scenarios/S05/tests/test_x.py",
        "scenarios/S04/src/library.py",
    ],
)
def test_rejects_unsafe_or_out_of_scope_paths(path):
    patch = f"""--- a/{path}
+++ b/{path}
@@ -1 +1 @@
-old
+new
"""
    with pytest.raises(InvalidPatch):
        validate_patch(patch, scenario_id="S04")


def test_rejects_absolute_and_parent_traversal_paths():
    patch = """--- a/scenarios/S04/tests/../../src/app.py
+++ b/scenarios/S04/tests/../../src/app.py
@@ -1 +1 @@
-old
+new
"""
    with pytest.raises(InvalidPatch):
        validate_patch(patch, scenario_id="S04")


@pytest.mark.parametrize(
    "added",
    [
        "@pytest.mark.skip",
        "@pytest.mark.xfail",
        "pytest.skip('not implemented')",
        "assert True",
        "pass",
    ],
)
def test_rejects_test_neutralization(added):
    patch = f"""--- a/scenarios/S04/tests/test_x.py
+++ b/scenarios/S04/tests/test_x.py
@@ -1 +1,2 @@
 def test_behavior():
+    {added}
"""
    with pytest.raises(InvalidPatch):
        validate_patch(patch, scenario_id="S04")


def test_rejects_removal_of_assertion():
    patch = """--- a/scenarios/S04/tests/test_x.py
+++ b/scenarios/S04/tests/test_x.py
@@ -1,2 +1 @@
 def test_behavior():
-    assert result == expected
"""
    with pytest.raises(InvalidPatch):
        validate_patch(patch, scenario_id="S04")


def test_rejects_file_deletion_or_creation():
    patch = """--- a/scenarios/S04/tests/test_x.py
+++ /dev/null
@@ -1 +0,0 @@
-assert True
"""
    with pytest.raises(InvalidPatch):
        validate_patch(patch, scenario_id="S04")


def test_rejects_empty_or_malformed_patch():
    with pytest.raises(InvalidPatch):
        validate_patch("", scenario_id="S04")
    with pytest.raises(InvalidPatch):
        validate_patch("not a diff", scenario_id="S04")
