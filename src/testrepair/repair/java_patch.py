"""Reconstruct the sole Java literal edit justified by a recorded test result."""

from testrepair.analysis.java_source import JavaDocument, call_target, enclosed, equality_elements, java_literal, line, literal_return, scalar, walk


def literal_java_repair(target, source) -> str | None:
    data = source.text.encode("utf-8")
    document = JavaDocument(data)
    row = target.excerpt.line
    symbol = target.call.symbol
    if target.patch_type == "source_patch":
        owner, _, name = symbol.rpartition(".")
        candidates = [
            node for member in document.members()
            if member.kind == "method" and (member.owner, member.name) == (owner, name)
            and (node := literal_return(member)) is not None and line(node) == row
        ]
        previous = target.call.actual
    else:
        owner, _, name = target.node_id.partition("#")
        candidates = [
            expected for member in document.members()
            if member.kind == "method" and (member.owner, member.name) == (owner, name) and enclosed(member.node, row)
            for node in walk(member.node)
            if enclosed(node, row) and (elements := equality_elements(document, node))
            and (binding := call_target(document, elements[1])) and ".".join(binding[:2]) == symbol
            for expected in [elements[0]]
        ]
        previous = target.call.expected
    if len(candidates) != 1:
        return None
    node = candidates[0]
    try:
        observed = scalar(document.text(node))
        if (type(observed), observed) != (type(previous), previous) or type(target.new_value) is not type(previous):
            return None
        replacement = java_literal(target.new_value).encode("utf-8")
    except ValueError:
        return None
    return (data[:node.start_byte] + replacement + data[node.end_byte:]).decode("utf-8")
