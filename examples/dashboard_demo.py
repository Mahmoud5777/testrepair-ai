"""Generate a small project for the offline dashboard walkthrough."""

from argparse import ArgumentParser
from pathlib import Path


def make_project(target: Path) -> Path:
    target = target.expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise ValueError("Choose an empty directory for the demo.")
    files = {
        "pytest.ini": "[pytest]\npythonpath = billing\ntestpaths = checks\n",
        "billing/fees.py": "def rate():\n    return 1\n",
        "checks/test_fees.py": (
            "from fees import rate\n\n"
            "def test_rate():\n    assert rate() == 2\n\n"
            "def test_rate_is_positive():\n    assert rate() > 0\n"
        ),
        "README.md": "# Requirements\n\n- `fees.rate()` must return `2`.\n",
    }
    for name, content in files.items():
        file = target / name
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
    return target


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        print(make_project(args.directory))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
