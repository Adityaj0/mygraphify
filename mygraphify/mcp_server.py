"""
MCP server exposing mygraphify's graph over the Model Context Protocol, so
any MCP-compatible AI assistant (Claude Code, Claude Desktop, etc.) can
call `mygraphify_query`/`explain`/`path` directly instead of grepping
files or reading whole files into its own context — this is what makes
"the AI assistant traverses the graph" true automatically, rather than
requiring the assistant to be told to shell out to the CLI.

Run with: mygraphify-mcp
Then point your MCP client's config at this command (stdio transport).
"""

import json
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from mygraphify.analyze import god_nodes as compute_god_nodes
from mygraphify.analyze import suggest_questions, surprising_connections
from mygraphify.cluster import cluster
from mygraphify.query import explain as explain_node
from mygraphify.query import path as path_between
from mygraphify.query import query as query_graph

server = MCPServer(
    name="mygraphify",
    instructions=(
        "Tools for navigating a codebase via a prebuilt call graph instead of "
        "reading files directly. Call mygraphify_build once per repo (or after "
        "significant changes), then prefer mygraphify_query / mygraphify_explain / "
        "mygraphify_path over grep or reading whole files — they return only the "
        "relevant code, dramatically smaller than dumping files into context."
    ),
)


def _load_graph(repo_path: str):
    out_dir = Path(repo_path).resolve() / "mygraphify-out"
    graph_json_path = out_dir / "graph.json"
    if not graph_json_path.exists():
        raise FileNotFoundError(
            f"No graph found at {graph_json_path}. Call mygraphify_build first."
        )

    data = json.loads(graph_json_path.read_text())
    import networkx as nx

    G = nx.Graph()
    communities: dict[int, list[str]] = {}
    for n in data["nodes"]:
        node_id = n["id"]
        G.add_node(node_id, **{k: v for k, v in n.items() if k not in ("id", "community")})
        cid = n.get("community")
        if cid is not None:
            communities.setdefault(cid, []).append(node_id)
    for e in data["edges"]:
        G.add_edge(e["source"], e["target"])
    return G, communities


@server.tool()
def mygraphify_build(repo_path: str, force: bool = False) -> str:
    """
    Builds (or rebuilds) the code graph for a repository: parses all Python/
    JS/TS files with tree-sitter, extracts a call graph, and runs community
    detection. Call this once per repo before using query/explain/path, and
    again after major code changes. Writes to <repo_path>/mygraphify-out/.
    """
    from mygraphify.build import build_from_extraction
    from mygraphify.detect import detect
    from mygraphify.export import to_json
    from mygraphify.extract import extract

    root = Path(repo_path).resolve()
    out_dir = root / "mygraphify-out"
    out_dir.mkdir(exist_ok=True)

    detection = detect(root)
    if detection["total_files"] == 0:
        return "No supported files found."

    extraction = extract(detection["files"]["code"], str(root))
    if len(extraction["nodes"]) == 0:
        return "ERROR: extraction produced no nodes."

    G = build_from_extraction(extraction, directed=False)
    communities = cluster(G)
    wrote = to_json(G, communities, str(out_dir / "graph.json"))
    if not wrote and not force:
        return "ERROR: refused to shrink graph.json (existing graph has more nodes). Pass force=true to override."

    return (
        f"Built graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges, "
        f"{len(communities)} communities. Output: {out_dir}/graph.json"
    )


@server.tool()
def mygraphify_query(repo_path: str, question: str, dfs: bool = False, budget: int = 20000) -> str:
    """
    Answers a free-text question about the codebase by traversing the
    prebuilt call graph from name-matched seed nodes — returns only the
    relevant functions/classes (with real source snippets), not whole
    files. Use this INSTEAD of grep or reading files when a graph already
    exists (call mygraphify_build first if not).
    """
    G, _ = _load_graph(repo_path)
    result = query_graph(G, question, root=repo_path, mode="dfs" if dfs else "bfs", budget=budget)
    return json.dumps(result, indent=2)


@server.tool()
def mygraphify_explain(repo_path: str, name: str) -> str:
    """
    Explains a single function/class: its source code, which community
    (functional cluster) it belongs to, its degree (how connected it is),
    and its direct callers/callees. Use this instead of opening the file
    and reading surrounding context manually.
    """
    G, communities = _load_graph(repo_path)
    result = explain_node(G, communities, name, root=repo_path)
    if result is None:
        return f"No code unit named '{name}' found in the graph."
    return json.dumps(result, indent=2)


@server.tool()
def mygraphify_path(repo_path: str, source: str, target: str) -> str:
    """
    Finds the shortest call-graph path between two named functions/classes
    — e.g. "how does A eventually call B" — without reading every file in
    between manually.
    """
    G, _ = _load_graph(repo_path)
    result = path_between(G, source, target, root=repo_path)
    if result is None:
        return f"No path found between '{source}' and '{target}'."
    return json.dumps(result, indent=2)


@server.tool()
def mygraphify_god_nodes(repo_path: str, top_n: int = 10) -> str:
    """
    Lists the most-connected code units by degree centrality — the highest
    blast-radius functions, useful for understanding what to be careful
    changing, or where the architectural core of the codebase is.
    """
    G, _ = _load_graph(repo_path)
    return json.dumps(compute_god_nodes(G, top_n=top_n), indent=2)


@server.tool()
def mygraphify_overview(repo_path: str) -> str:
    """
    High-level orientation for a codebase: communities (functional
    clusters), god nodes, and surprising cross-community connections.
    Good first call when starting to explore an unfamiliar repo.
    """
    G, communities = _load_graph(repo_path)
    labels = {cid: f"Community {cid}" for cid in communities}
    overview = {
        "node_count": G.number_of_nodes(),
        "edge_count": G.number_of_edges(),
        "communities": {
            labels[cid]: [G.nodes[n].get("name") for n in members][:10] for cid, members in communities.items()
        },
        "god_nodes": compute_god_nodes(G, top_n=10),
        "surprising_connections": surprising_connections(G, communities, top_n=5),
        "suggested_questions": suggest_questions(G, communities, labels),
    }
    return json.dumps(overview, indent=2)


def main() -> None:
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
