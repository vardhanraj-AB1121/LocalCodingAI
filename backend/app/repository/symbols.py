"""Tree-sitter source outline for Python, JS, TS and TSX."""
from .scanner import SourceFile


def extract_symbols(file: SourceFile) -> list[dict]:
    suffix = file.path.rsplit(".", 1)[-1].lower()
    try:
        from tree_sitter import Language, Parser
        if suffix == "py":
            import tree_sitter_python as grammar
            language = Language(grammar.language())
        elif suffix in {"js", "jsx"}:
            import tree_sitter_javascript as grammar
            language = Language(grammar.language())
        elif suffix in {"ts", "tsx"}:
            import tree_sitter_typescript as grammar
            language = Language(grammar.language_tsx() if suffix == "tsx" else grammar.language_typescript())
        else:
            return []
        source = file.content.encode("utf-8")
        root = Parser(language).parse(source).root_node
    except (ImportError, TypeError, ValueError):
        return []

    types = {"class_definition", "function_definition", "class_declaration",
             "function_declaration", "method_definition", "interface_declaration",
             "type_alias_declaration", "generator_function_declaration"}
    output = []
    pending = [root]
    while pending and len(output) < 250:
        node = pending.pop()
        if node.type in types:
            name_node = node.child_by_field_name("name")
            if name_node:
                name = source[name_node.start_byte:name_node.end_byte].decode("utf-8", errors="replace")
                output.append({"path": file.path, "name": name,
                               "type": node.type, "line": node.start_point.row + 1})
        pending.extend(reversed(node.named_children))
    return output
