"""Read Java declarations and JUnit expressions with the Tree-sitter Java grammar."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tree_sitter import Language, Node, Tree

_TYPES = {"class_declaration", "interface_declaration", "enum_declaration", "record_declaration", "annotation_type_declaration"}
_METHODS = {"method_declaration", "constructor_declaration", "compact_constructor_declaration"}
JUNIT_ANNOTATIONS = frozenset({
    "Test", "ParameterizedTest", "RepeatedTest", "BeforeEach", "AfterEach", "BeforeAll", "AfterAll", "Nested", "DisplayName",
})
JUNIT_ASSERTIONS = frozenset({
    "assertEquals", "assertNotEquals", "assertTrue", "assertFalse", "assertNull", "assertNotNull",
    "assertThrows", "assertDoesNotThrow", "assertAll",
})
_ASSERTIONS_OWNER = "org.junit.jupiter.api.Assertions"
_JAVA_UNICODE = re.compile(r"\\u+[a-fA-F0-9]{4}")
_INTEGER = re.compile(r"-?(?:0|[1-9][0-9]*)")


@lru_cache(maxsize=1)
def _language() -> Language:
    from tree_sitter import Language
    import tree_sitter_java

    return Language(tree_sitter_java.language())


def java_tree(data: bytes) -> Tree:
    from tree_sitter import Parser

    tree = Parser(_language()).parse(data)
    if tree.root_node.has_error:
        raise ValueError("Invalid Java syntax.")
    return tree


def walk(node: Node):
    pending = [node]
    while pending:
        current = pending.pop()
        yield current
        pending.extend(reversed(current.named_children))


def text(data: bytes, node: Node | None) -> str:
    return data[node.start_byte:node.end_byte].decode("utf-8") if node is not None else ""


def line(node: Node) -> int:
    return node.start_point.row + 1


def enclosed(node: Node, row: int) -> bool:
    return line(node) <= row <= node.end_point.row + 1


@dataclass(frozen=True)
class JavaMember:
    owner: str
    name: str
    kind: str
    signature: str
    annotations: tuple[str, ...]
    node: Node

    @property
    def line(self) -> int:
        return line(self.node)


class JavaDocument:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.root = java_tree(data).root_node
        self.package = next((self.text(node.named_children[0]) for node in self.root.named_children
                             if node.type == "package_declaration" and node.named_children), "")
        self.imports = tuple(
            self.text(node).removeprefix("import").removesuffix(";").strip()
            for node in self.root.named_children if node.type == "import_declaration"
        )

    def text(self, node: Node | None) -> str:
        return text(self.data, node)

    def _owner(self, node: Node | None) -> str:
        names = []
        while node is not None:
            if node.type in _TYPES:
                names.append(self.text(node.child_by_field_name("name")))
            node = node.parent
        return ".".join(filter(None, (self.package, "$".join(reversed(names)))))

    def members(self):
        for node in walk(self.root):
            if node.type not in _TYPES | _METHODS:
                continue
            name = self.text(node.child_by_field_name("name"))
            if not name:
                continue
            modifiers = next((item for item in node.named_children if item.type == "modifiers"), None)
            annotations = tuple(
                self.text(item.child_by_field_name("name")).rsplit(".", 1)[-1]
                for item in modifiers.named_children if item.type in {"annotation", "marker_annotation"}
            ) if modifiers else ()
            parameters = self.text(node.child_by_field_name("parameters"))
            kind = "type" if node.type in _TYPES else "constructor" if "constructor" in node.type else "method"
            yield JavaMember(self._owner(node if kind == "type" else node.parent), name, kind, name + parameters, annotations, node)

    def assertion_api(self, invocation: Node) -> str | None:
        if invocation.type != "method_invocation":
            return None
        name = self.text(invocation.child_by_field_name("name"))
        receiver = self.text(invocation.child_by_field_name("object"))
        if name in JUNIT_ASSERTIONS:
            if receiver == _ASSERTIONS_OWNER or (
                receiver == "Assertions" and _ASSERTIONS_OWNER in self.imports and not self.value_named("Assertions")
            ):
                return "junit5"
            if not receiver and any(i in self.imports for i in (f"static {_ASSERTIONS_OWNER}.{name}", f"static {_ASSERTIONS_OWNER}.*")):
                if not any(member.kind == "method" and member.name == name for member in self.members()):
                    return "junit5"
        if name in {"assertThat", "assertThatThrownBy"} and any("org.assertj." in item for item in self.imports):
            return "assertj"
        if name in {"verify", "when", "verifyNoInteractions", "verifyNoMoreInteractions"} and any(
            "org.mockito." in item for item in self.imports
        ):
            return "mockito"
        return None

    def value_named(self, name: str) -> bool:
        return any(self.text(node.child_by_field_name("name")) == name for node in walk(self.root)
                   if node.type in {"variable_declarator", "formal_parameter", "spread_parameter", "catch_formal_parameter"})

    def resolve_type(self, name: str) -> str | None:
        if not re.fullmatch(r"[A-Za-z_$][\w$.]*", name):
            return None
        if "." in name:
            return name
        imports = [item for item in self.imports if not item.startswith("static ") and item.rsplit(".", 1)[-1] == name]
        if len(imports) > 1:
            return None
        return imports[0] if imports else ".".join(filter(None, (self.package, name)))


def scalar(value: str) -> str | bool | int:
    if value in {"true", "false"}:
        return value == "true"
    if _INTEGER.fullmatch(value) and len(value) <= 11:
        number = int(value)
        if -(2**31) <= number < 2**31:
            return number
    if value.startswith('"') and not _JAVA_UNICODE.search(value):
        item = json.loads(value)
        if isinstance(item, str) and 0 < len(item) <= 160 and all(ord(char) >= 32 for char in item):
            return item
    raise ValueError("The Java expression is outside the supported literal values.")


def java_literal(value: str | bool | int) -> str:
    token = json.dumps(value, ensure_ascii=False)
    if type(scalar(token)) is not type(value):
        raise ValueError("Unsupported Java value.")
    return token


def equality_elements(document: JavaDocument, invocation: Node) -> tuple[Node, Node] | None:
    if document.text(invocation.child_by_field_name("name")) != "assertEquals" or document.assertion_api(invocation) != "junit5":
        return None
    args = invocation.child_by_field_name("arguments")
    if args is None or len(args.named_children) != 2:
        return None
    expected, actual = args.named_children
    if actual.type != "method_invocation":
        return None
    return expected, actual


def call_target(document: JavaDocument, call: Node) -> tuple[str, str, bool] | None:
    args = call.child_by_field_name("arguments")
    receiver = call.child_by_field_name("object")
    if args is None or args.named_children or receiver is None:
        return None
    instance = receiver.type == "object_creation_expression"
    if instance:
        constructor_args = receiver.child_by_field_name("arguments")
        if constructor_args is None or constructor_args.named_children or receiver.named_children[-1].type == "class_body":
            return None
        kind = document.text(receiver.child_by_field_name("type"))
    elif receiver.type in {"identifier", "field_access"}:
        kind = document.text(receiver)
        if not kind.rsplit(".", 1)[-1][:1].isupper() or document.value_named(kind.split(".", 1)[0]):
            return None
    else:
        return None
    owner = document.resolve_type(kind)
    if owner and "." not in kind and any(item.kind == "type" and item.name == kind and item.owner != owner
                                        for item in document.members()):
        return None
    name = document.text(call.child_by_field_name("name"))
    return (owner, name, not instance) if owner and name else None


def literal_return(member: JavaMember) -> Node | None:
    params = member.node.child_by_field_name("parameters")
    body = member.node.child_by_field_name("body")
    if params is None or params.named_children or body is None:
        return None
    statements = [node for node in body.named_children if node.type not in {"line_comment", "block_comment"}]
    if len(statements) == 1 and statements[0].type == "return_statement" and len(statements[0].named_children) == 1:
        return statements[0].named_children[0]
    return None
