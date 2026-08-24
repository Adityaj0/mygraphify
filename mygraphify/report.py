def generate(
    G,
    communities: dict[int, list[str]],
    cohesion: dict[int, float],
    labels: dict[int, str],
    gods: list[dict],
    surprises: list[dict],
    detection: dict,
    root: str,
    suggested_questions: list[str],
) -> str:
    lines = []
    lines.append(f"# Graph Report: {root}\n")
    lines.append("## Corpus\n")
    lines.append(f"- Files: {detection['total_files']}")
    lines.append(f"- Words (docs): {detection['total_words']}")
    lines.append(f"- Nodes: {G.number_of_nodes()}")
    lines.append(f"- Edges: {G.number_of_edges()}")
    lines.append(f"- Communities: {len(communities)}\n")

    lines.append("## Communities\n")
    for cid, members in sorted(communities.items(), key=lambda kv: -len(kv[1])):
        label = labels.get(cid, f"Community {cid}")
        lines.append(f"### {label} ({len(members)} nodes, cohesion {cohesion.get(cid, 0)})")
        names = [G.nodes[m].get("name", m) for m in members[:15]]
        lines.append(", ".join(names) + ("..." if len(members) > 15 else ""))
        lines.append("")

    lines.append("## God Nodes\n")
    for g in gods:
        lines.append(f"- `{g['name']}` ({g['source_file']}) — degree {g['degree']}, centrality {g['centrality']}")
    lines.append("")

    lines.append("## Surprising Connections\n")
    if surprises:
        for s in surprises:
            lines.append(
                f"- `{s['source']['name']}` (community {s['source']['community']}) "
                f"↔ `{s['target']['name']}` (community {s['target']['community']})"
            )
    else:
        lines.append("- None found — communities are cleanly separated.")
    lines.append("")

    lines.append("## Suggested Questions\n")
    for q in suggested_questions:
        lines.append(f"- {q}")
    lines.append("")

    lines.append("## Honesty Notes\n")
    lines.append(
        "- All edges are `CALLS` edges inferred by matching callee names to node names "
        "within this corpus (tree-sitter has no cross-file symbol resolution) — tagged "
        "`confidence: INFERRED`, not a guarantee of a true call."
    )
    lines.append("- No LLM was used. Structural (AST) extraction only.")

    return "\n".join(lines)
