"""
Structural (AST) extraction for code files via tree-sitter. No LLM, no API
key — this is graphify's "structural extraction" path, the only one a
pure-code corpus needs.

Two-pass design:
  1. Parse every file, collect one node per function/class/method.
  2. Resolve each call site's callee name to node ids *within the same
     corpus* by exact name match. This is a heuristic, not true symbol
     resolution (tree-sitter alone can't cross reference imports), so
     every resulting edge is tagged confidence="INFERRED" rather than
     "EXTRACTED" — matching graphify's honesty convention of never
     claiming more certainty than the method actually has.
"""

from pathlib import Path

import tree_sitter as ts
import tree_sitter_javascript as tsjavascript
import tree_sitter_python as tspython
import tree_sitter_typescript as tstypescript

_LANGUAGES = {
    ".py": ts.Language(tspython.language()),
    ".js": ts.Language(tsjavascript.language()),
    ".jsx": ts.Language(tsjavascript.language()),
    ".mjs": ts.Language(tsjavascript.language()),
    ".ts": ts.Language(tstypescript.language_typescript()),
    ".tsx": ts.Language(tstypescript.language_typescript()),
}

_UNIT_KINDS = {
    ".py": ("function_definition", "class_definition"),
    ".js": ("function_declaration", "class_declaration", "method_definition"),
    ".jsx": ("function_declaration", "class_declaration", "method_definition"),
    ".mjs": ("function_declaration", "class_declaration", "method_definition"),
    ".ts": ("function_declaration", "class_declaration", "method_definition", "interface_declaration"),
    ".tsx": ("function_declaration", "class_declaration", "method_definition", "interface_declaration"),
}

_CALL_KINDS = ("call", "call_expression")


def _node_id(rel_path: str, kind: str, name: str, start_line: int) -> str:
    return f"{rel_path}::{kind}::{name}::{start_line}"


def _call_target_name(node, source: bytes) -> str | None:
    kind = node.type
    if kind == "identifier":
        return node.text.decode("utf-8", errors="ignore")
    if kind in ("attribute", "member_expression"):
        prop = node.child_by_field_name("attribute") or node.child_by_field_name("property")
        if prop:
            return prop.text.decode("utf-8", errors="ignore")
    return None


def _collect_calls(node, source: bytes) -> list[str]:
    """Iterative (stack-based) walk of a unit's subtree collecting callee
    names. Deliberately not recursive: some generated files (e.g. aws-cdk-lib's
    *.generated.ts) have ASTs with hundreds of thousands of nodes, and Python
    function-call recursion over that is both slow and memory-heavy."""
    out: list[str] = []
    stack = [node]
    while stack:
        current = stack.pop()
        if current.type in _CALL_KINDS:
            callee = current.child_by_field_name("function") or (
                current.children[0] if current.children else None
            )
            if callee is not None:
                name = _call_target_name(callee, source)
                if name:
                    out.append(name)
        stack.extend(current.children)
    return out


def _first_line(node, source: bytes) -> str:
    """First line of a node's text without materializing the whole node
    (avoids decoding a 50k-line generated class just to get its header)."""
    start_byte = node.start_byte
    newline_pos = source.find(b"\n", start_byte)
    end = newline_pos if newline_pos != -1 else node.end_byte
    return source[start_byte:end].decode("utf-8", errors="ignore")


def _walk_units(root_node, source: bytes, unit_kinds: tuple[str, ...], rel_path: str, out: list[dict]) -> None:
    """Iterative (stack-based) walk collecting one node per matched unit kind."""
    stack = [root_node]
    while stack:
        node = stack.pop()
        if node.type in unit_kinds:
            name_node = node.child_by_field_name("name")
            name = name_node.text.decode("utf-8", errors="ignore") if name_node else "<anonymous>"
            start_line = node.start_point[0] + 1
            end_line = node.end_point[0] + 1
            calls = _collect_calls(node, source)

            out.append(
                {
                    "id": _node_id(rel_path, node.type, name, start_line),
                    "type": node.type,
                    "name": name,
                    "source_file": rel_path,
                    "start_line": start_line,
                    "end_line": end_line,
                    "signature": _first_line(node, source),
                    "confidence": "EXTRACTED",
                    "_calls": sorted(set(calls)),
                }
            )
        stack.extend(node.children)


# A callee name matching more than this many candidate nodes in the corpus
# is almost certainly a generic identifier (get, add, push, of, ...) rather
# than a real, resolvable call target — on aws-cdk this produced "god nodes"
# like `lit`/`stringify`/`join` with degree >2000, which is noise, not
# signal. Skipping over-common names keeps the call graph meaningful.
MAX_CALL_FANOUT = 20


def extract(files: list[str], root: str, progress_every: int = 500) -> dict:
    """Parses each file, returns {"nodes": [...], "edges": [...]}."""
    root_path = Path(root).resolve()
    all_nodes: list[dict] = []

    for i, file_path_str in enumerate(files):
        if progress_every and i and i % progress_every == 0:
            print(f"  ...{i}/{len(files)} files parsed", flush=True)
        file_path = Path(file_path_str)
        suffix = file_path.suffix.lower()
        language = _LANGUAGES.get(suffix)
        if language is None:
            continue

        try:
            source = file_path.read_bytes()
        except OSError:
            continue

        parser = ts.Parser(language)
        tree = parser.parse(source)
        rel_path = str(file_path.resolve().relative_to(root_path))

        file_nodes: list[dict] = []
        _walk_units(tree.root_node, source, _UNIT_KINDS[suffix], rel_path, file_nodes)
        all_nodes.extend(file_nodes)

    # Second pass: resolve call names -> node ids within the whole corpus.
    name_to_ids: dict[str, list[str]] = {}
    for n in all_nodes:
        name_to_ids.setdefault(n["name"], []).append(n["id"])

    skipped_common_names = 0
    edges: list[dict] = []
    for n in all_nodes:
        for callee_name in n.pop("_calls"):
            targets = name_to_ids.get(callee_name, [])
            if len(targets) > MAX_CALL_FANOUT:
                skipped_common_names += 1
                continue
            for target_id in targets:
                if target_id == n["id"]:
                    continue
                edges.append(
                    {
                        "source": n["id"],
                        "target": target_id,
                        "type": "CALLS",
                        "confidence": "INFERRED",
                    }
                )

    if skipped_common_names:
        print(
            f"  skipped {skipped_common_names} call sites resolving to overly common names "
            f"(>{MAX_CALL_FANOUT} candidates) — treated as noise, not real call edges",
            flush=True,
        )

    return {"nodes": all_nodes, "edges": edges}
