"""Assertion-preservation guard for JUnit test edits (the Java counterpart of the ast checks).

No external parser: the file is tokenized (comments removed) and each statement is
reduced to a *skeleton*. Literals and ordinary identifiers are erased, assertion
names, keywords, annotations and declarations are kept. An edit is accepted only if
the skeleton is unchanged, so it can rename calls or change expected values but
cannot delete, weaken, disable or add checks.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .patch_guard import PatchError

Token = tuple[str, str]  # (kind, text) with kind in id/num/str/op

KEYWORDS = frozenset(
    "abstract assert boolean break byte case catch char class continue default do double else "
    "enum extends final finally float for if implements import instanceof int interface long "
    "new package private protected public return short static super switch synchronized this "
    "throw throws try var void volatile while true false null record".split()
)
CONTROL = frozenset("if for while switch catch try else do finally synchronized return throw".split())
ASSERTISH = re.compile(
    r"^(assert|verify|fail|is[A-Z]|has[A-Z]|contains|doesNot|should|then[A-Z]?|when|isThrownBy|extracting"
    r"|andExpect|andExpectAll|status|jsonPath|content|header|view|model|expectStatus|expectBody)"
)
COMPARISONS = frozenset({
    "assertEquals", "assertNotEquals", "assertSame", "assertNotSame",
    "assertArrayEquals", "assertIterableEquals",
})
UNARY = frozenset({"assertTrue", "assertFalse", "assertNotNull", "assertNull"})
BLOCKED = re.compile(r"^(Disabled\w*|Ignore|Assumptions|assume\w*|EnabledIf\w*|Timeout)$")
SAFE_CALLS = frozenset({
    "of", "asList", "valueOf", "size", "get", "length", "isEmpty", "contains", "equals",
    "toString", "add", "put", "getMessage", "format", "any", "eq", "mock", "times",
    # Spring MVC test DSL
    "perform", "post", "delete", "patch", "param", "andReturn", "contentType", "accept",
})
ALLOWED_IMPORTS = (
    "org.junit.", "org.assertj.", "org.mockito.", "org.hamcrest.", "org.springframework.",
    "java.util.", "java.math.", "java.time.",
)


def tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif text.startswith("//", i):
            i = text.find("\n", i)
            i = n if i < 0 else i
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                raise PatchError("Invalid Java syntax: unterminated comment")
            i = j + 2
        elif text.startswith('"""', i):
            j = text.find('"""', i + 3)
            if j < 0:
                raise PatchError("Invalid Java syntax: unterminated text block")
            tokens.append(("str", text[i:j + 3]))
            i = j + 3
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] != c:
                if text[j] == "\n":
                    raise PatchError("Invalid Java syntax: unterminated literal")
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                raise PatchError("Invalid Java syntax: unterminated literal")
            tokens.append(("str", text[i:j + 1]))
            i = j + 1
        elif c.isdigit():
            j = i
            while j < n and (text[j].isalnum() or text[j] in "._"):
                j += 1
            tokens.append(("num", text[i:j]))
            i = j
        elif c.isalpha() or c in "_$":
            j = i
            while j < n and (text[j].isalnum() or text[j] in "_$"):
                j += 1
            tokens.append(("id", text[i:j]))
            i = j
        elif text.startswith(("->", "::"), i):
            tokens.append(("op", text[i:i + 2]))
            i += 2
        else:
            tokens.append(("op", c))
            i += 1
    _balanced(tokens)
    return tokens


def _balanced(tokens: list[Token]) -> None:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    for kind, text in tokens:
        if kind != "op":
            continue
        if text in "([{":
            stack.append(text)
        elif text in pairs and (not stack or stack.pop() != pairs[text]):
            raise PatchError("Invalid Java syntax: unbalanced brackets")
    if stack:
        raise PatchError("Invalid Java syntax: unbalanced brackets")


def _statements(tokens: list[Token]) -> list[list[Token]]:
    out, current, depth = [], [], 0
    for token in tokens:
        current.append(token)
        if token == ("op", "("):
            depth += 1
        elif token == ("op", ")"):
            depth -= 1
        elif depth == 0 and token in {("op", ";"), ("op", "{"), ("op", "}")}:
            out.append(current)
            current = []
    if current:
        out.append(current)
    return out


def _match(tokens: list[Token], start: int) -> int:
    depth = 0
    for index in range(start, len(tokens)):
        if tokens[index] == ("op", "("):
            depth += 1
        elif tokens[index] == ("op", ")"):
            depth -= 1
            if depth == 0:
                return index
    raise PatchError("Invalid Java syntax: unbalanced brackets")


def _is_declaration(statement: list[Token]) -> bool:
    if not statement or statement[-1] != ("op", "{"):
        return False
    index = 0
    while index + 1 < len(statement) and statement[index] == ("op", "@"):
        index += 2
        if index < len(statement) and statement[index] == ("op", "("):
            index = _match(statement, index) + 1
    if index >= len(statement) or statement[index][1] in CONTROL:
        return False
    texts = {text for _, text in statement}
    if texts & {"=", "->", "new"}:
        return False
    for position, (kind, text) in enumerate(statement):
        if kind == "id" and text in {"class", "interface", "enum", "record"} and (
            position == 0 or statement[position - 1] != ("op", ".")
        ):
            return True
    return any(
        kind == "id" and text not in KEYWORDS and statement[position + 1] == ("op", "(")
        for position, (kind, text) in enumerate(statement[:-1])
    )


def _skeleton(tokens: list[Token], keep_ids: bool = False) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(tokens):
        kind, text = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        if kind in {"num", "str"}:
            out.append("L")
        elif kind == "id":
            after_at = i > 0 and tokens[i - 1] == ("op", "@")
            kept = keep_ids or after_at or text in KEYWORDS or bool(ASSERTISH.match(text))
            out.append(text if kept else "I")
            if nxt == ("op", "(") and not keep_ids:
                end = _match(tokens, i + 1)
                if text in CONTROL or ASSERTISH.match(text) or after_at:
                    out.append("(")
                    out.extend(_skeleton(tokens[i + 2:end]))
                    out.append(")")
                i = end  # ordinary call: arguments are not part of the skeleton
        else:
            out.append(text)
        i += 1
    return out


def _structure(tokens: list[Token]) -> list[tuple[str, ...]]:
    result = []
    for statement in _statements(tokens):
        if statement and statement[0] == ("id", "import"):
            continue
        result.append(tuple(_skeleton(statement, keep_ids=_is_declaration(statement))))
    return result


def _imports(tokens: list[Token]) -> set[str]:
    found = set()
    for statement in _statements(tokens):
        if statement and statement[0] == ("id", "import"):
            found.add("".join(text for _, text in statement[1:-1]))
    return found


def _calls(tokens: list[Token]) -> set[str]:
    return {
        text for index, (kind, text) in enumerate(tokens[:-1])
        if kind == "id" and text not in KEYWORDS and tokens[index + 1] == ("op", "(")
    }


def _arguments(tokens: list[Token], open_index: int) -> list[list[Token]]:
    end = _match(tokens, open_index)
    args, current, depth = [], [], 0
    for token in tokens[open_index + 1:end]:
        if token in {("op", "("), ("op", "["), ("op", "{")}:
            depth += 1
        elif token in {("op", ")"), ("op", "]"), ("op", "}")}:
            depth -= 1
        if token == ("op", ",") and depth == 0:
            args.append(current)
            current = []
        else:
            current.append(token)
    if current:
        args.append(current)
    return args


def _literal_only(arg: list[Token]) -> bool:
    return not any(kind == "id" and text not in {"true", "false", "null"} for kind, text in arg)


def _check_assertions(tokens: list[Token]) -> None:
    for index, (kind, text) in enumerate(tokens[:-1]):
        if kind != "id" or tokens[index + 1] != ("op", "("):
            continue
        if text == "fail":
            raise PatchError("An explicit fail() is outside the supported test changes")
        if text in COMPARISONS:
            args = _arguments(tokens, index + 1)[:2]
            if len(args) < 2 or all(_literal_only(arg) for arg in args) or args[0] == args[1]:
                raise PatchError("An assertion must check a result")
        elif text in UNARY:
            args = _arguments(tokens, index + 1)
            if not args or _literal_only(args[0]):
                raise PatchError("An assertion must check a result")


def source_symbols(workspace: Path) -> tuple[set[str], set[str]]:
    """Packages and public-ish names declared by the (non-test) Java sources."""
    packages: set[str] = set()
    symbols: set[str] = set()
    for path in workspace.rglob("*.java"):
        relative = path.relative_to(workspace).as_posix()
        if relative.startswith("src/test/"):
            continue
        tokens = tokenize(path.read_text(encoding="utf-8"))
        for statement in _statements(tokens):
            if len(statement) > 2 and statement[0] == ("id", "package"):
                packages.add("".join(text for _, text in statement[1:-1]))
        symbols |= _calls(tokens)
        symbols |= {
            tokens[i + 1][1] for i, (kind, text) in enumerate(tokens[:-1])
            if kind == "id" and text in {"class", "interface", "enum", "record"} and tokens[i + 1][0] == "id"
        }
    return packages, symbols


def check_edit(old: str, new: str, context: tuple[set[str], set[str]]) -> None:
    packages, symbols = context
    before, after = tokenize(old), tokenize(new)
    if _structure(before) != _structure(after):
        raise PatchError("The patch must preserve test methods, checks and statement structure")

    blocked = Counter(text for kind, text in after if kind == "id" and BLOCKED.match(text))
    if blocked - Counter(text for kind, text in before if kind == "id" and BLOCKED.match(text)):
        raise PatchError("Skipping, disabling or conditionally running tests is prohibited")

    for imported in _imports(after) - _imports(before):
        name = imported.removeprefix("static")
        if not (name.startswith(ALLOWED_IMPORTS) or any(name.startswith(f"{p}.") for p in packages)):
            raise PatchError("New imports must reference JUnit, Spring, java.util or a scenario package")

    known = _calls(before) | symbols | SAFE_CALLS
    for name in _calls(after) - _calls(before):
        if name not in known and not ASSERTISH.match(name):
            raise PatchError(f"New call is outside the supported test changes: {name}")
    _check_assertions(after)
