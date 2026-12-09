import json
from pathlib import Path

import pytest

from testrepair.analysis.project_detector import ProjectDetector
from testrepair.cli import main


def write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def test_pyproject_metadata_with_local_environment_and_no_execution(tmp_path, capsys):
    root = tmp_path / "Projet Python & Café (local)"
    write(root, "pyproject.toml", """
[project]
name = "arbitrary-project"
requires-python = ">=3.11"
[project.optional-dependencies]
test = ["pytest>=8"]
[build-system]
build-backend = "setuptools.build_meta"
[tool.pytest.ini_options]
testpaths = ["test suite", "../outside"]
addopts = "--token configuration-private-value"
""")
    write(root, ".python-version", "3.12.2\n")
    write(root, "uv.lock", "")
    write(root, "src/app.py", "def main(): return 0\n")
    write(root, "test suite/test_it.py", "def test_it(): assert True\n")
    write(root, ".venv/pyvenv.cfg", "home = private-home-value\nversion_info = 3.11.9.final.0\n")
    write(root, "setup.py", "from pathlib import Path\nPath(__file__).with_name('ran-setup').touch()\n")
    (tmp_path / "outside").mkdir()

    assert main(["detect", str(root)]) == 0
    output = capsys.readouterr().out
    data = json.loads(output)
    assert (data["path"], data["language"], data["name"]) == (str(root), "python", "arbitrary-project")
    assert (data["python_version"], data["requires_python"]) == ("3.12.2", ">=3.11")
    assert data["python_version_source"] == ".python-version"
    assert data["build_backend"] == "setuptools.build_meta"
    assert data["dependency_manager"] == "uv"
    assert data["source_directory"] == "src"
    assert data["test_directories"] == ["test suite"]
    assert data["pytest"] == {"file": "pyproject.toml", "testpaths": ["test suite"]}
    assert data["test_framework"] == "pytest"
    assert data["virtual_environments"][0]["python_version"] == "3.11.9"
    assert {"pyproject.toml", ".python-version", "setup.py"} <= set(data["configuration_files"])
    assert "configuration-private-value" not in output and "private-home-value" not in output
    assert not (root / "ran-setup").exists()
    assert data["warnings"]


def test_requirements_only_project_identifies_pip_and_pytest(tmp_path):
    write(tmp_path, "requirements.txt", "requests >= 2\npytest>=8 # test framework\n")
    write(tmp_path, "main.py", "print('fixture')\n")
    data = ProjectDetector().detect(tmp_path)
    assert data.language == "python"
    assert data.dependency_manager == "pip"
    assert data.dependency_files == ["requirements.txt"]
    assert data.test_framework == "pytest"
    assert data.python_version is None
    assert data.source_directory == "."


@pytest.mark.parametrize(("name", "content"), [
    ("pytest.ini", '[pytest]\ntestpaths = "test suite"\n'),
    ("tox.ini", '[tox]\nenv_list = py311\n[pytest]\ntestpaths = "test suite"\n'),
    ("setup.cfg", '[options]\npython_requires = >=3.10\n[tool:pytest]\ntestpaths = "test suite"\n'),
    ("pytest.toml", '[pytest]\ntestpaths = ["test suite"]\n'),
    ("pyproject.toml", '[tool.pytest]\ntestpaths = ["test suite"]\n'),
])
def test_classic_and_native_pytest_configurations(tmp_path, name, content):
    write(tmp_path, name, content)
    write(tmp_path, "test suite/test_sample.py", "def test_sample(): assert True\n")
    data = ProjectDetector().detect(tmp_path)
    assert data.test_framework == "pytest"
    assert data.pytest.file == name
    assert data.test_directories == ["test suite"]
    if name == "setup.cfg":
        assert data.requires_python == ">=3.10"


def test_detects_static_unittest_and_handles_malformed_config(tmp_path):
    write(tmp_path, "pyproject.toml", "[tool.broken\nprivate-content = 'configuration-token-indicator'\n")
    write(tmp_path, "tests/test_test.py", "import unittest\nclass TestX(unittest.TestCase): pass\n")
    data = ProjectDetector().detect(tmp_path)
    assert data.test_framework == "unittest"
    assert data.test_directories == ["tests"]
    assert data.warnings == ["Could not safely read or parse pyproject.toml."]


def test_static_pytest_recognizes_nonstandard_test_directory(tmp_path):
    write(tmp_path, "checks/test_app.py", "class TestApp:\n    def test_app(self): assert True\n")
    data = ProjectDetector().detect(tmp_path)
    assert data.test_framework == "pytest"
    assert data.test_directories == ["checks"]


def test_invalid_paths_fail_cleanly(tmp_path, capsys):
    missing = tmp_path / "not-found"
    file_path = write(tmp_path, "ordinary.txt", "")
    for path in (missing, file_path):
        assert main(["detect", str(path)]) == 1
        stdout, stderr = capsys.readouterr()
        assert stdout == ""
        assert "existing, accessible directory" in stderr
