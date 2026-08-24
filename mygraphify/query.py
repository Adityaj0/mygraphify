from collections import deque
from pathlib import Path

import networkx as nx


def _find_by_name(G: nx.Graph, name: str) -> list[str]:
    return [n for n, data in G.nodes(data=True) if data.get("name") == name]


def _read_snippet(root: str, node_data: dict) -> str:
    """Reads the actual source lines for a node, so query/explain/path return
    real code an agent can reason over — not just metadata about where it
    lives. Falls back to empty string if the file moved or lines are stale."""
    source_file = node_data.get("source_file")
    start_line = node_data.get("start_line")
    end_line = node_data.get("end_line")
    if not source_file or start_line is None or end_line is None:
        return ""
    try:
        lines = (Path(root) / source_file).read_text(errors="ignore").splitlines()
        return "\n".join(lines[start_line - 1 : end_line])
    except OSError:
        return ""


def explain(G: nx.Graph, communities: dict[int, list[str]], name: str, root: str) -> dict | None:
    matches = _find_by_name(G, name)
    if not matches:
        return None
    node_id = matches[0]
    node_to_community = {n: cid for cid, members in communities.items() for n in members}
    undirected = G.to_undirected() if G.is_directed() else G

    return {
        "id": node_id,
        "name": name,
        "source_file": G.nodes[node_id].get("source_file"),
        "community": node_to_community.get(node_id),
        "degree": undirected.degree[node_id],
        "source": _read_snippet(root, G.nodes[node_id]),
        "related": [
            {"id": n, "name": G.nodes[n].get("name"), "source_file": G.nodes[n].get("source_file")}
            for n in undirected.neighbors(node_id)
        ],
    }


def path(G: nx.Graph, source_name: str, target_name: str, root: str) -> list[dict] | None:
    source_matches = _find_by_name(G, source_name)
    target_matches = _find_by_name(G, target_name)
    if not source_matches or not target_matches:
        return None
    undirected = G.to_undirected() if G.is_directed() else G
    try:
        node_ids = nx.shortest_path(undirected, source_matches[0], target_matches[0])
    except nx.NetworkXNoPath:
        return None
    return [
        {
            "id": n,
            "name": G.nodes[n].get("name"),
            "source_file": G.nodes[n].get("source_file"),
            "source": _read_snippet(root, G.nodes[n]),
        }
        for n in node_ids
    ]


def query(G: nx.Graph, question: str, root: str, mode: str = "bfs", budget: int = 2000) -> dict:
    """
    Answers a free-text question by matching its words against node names,
    then traversing outward (BFS = broad context, DFS = a specific trace)
    from the best-matching seed nodes, honoring a rough token budget.
    """
    words = {w.lower() for w in question.replace("?", "").split() if len(w) > 2}
    scored = []
    for n, data in G.nodes(data=True):
        name = (data.get("name") or "").lower()
        if any(w in name or name in w for w in words):
            scored.append(n)

    if not scored:
        return {"seeds": [], "context": [], "note": "no matching nodes found for this question"}

    undirected = G.to_undirected() if G.is_directed() else G
    visited: set[str] = set()
    context: list[dict] = []
    budget_used = 0

    def make_entry(node_id: str) -> dict:
        data = G.nodes[node_id]
        return {
            "id": node_id,
            "name": data.get("name"),
            "source_file": data.get("source_file"),
            "source": _read_snippet(root, data),
        }

    if mode == "dfs":
        stack = list(scored[:3])
        while stack and budget_used < budget:
            node_id = stack.pop()
            if node_id in visited:
                continue
            visited.add(node_id)
            entry = make_entry(node_id)
            context.append(entry)
            budget_used += len(entry["source"]) // 4  # rough token estimate: ~4 chars/token
            stack.extend(undirected.neighbors(node_id))
    else:
        q = deque(scored[:3])
        while q and budget_used < budget:
            node_id = q.popleft()
            if node_id in visited:
                continue
            visited.add(node_id)
            entry = make_entry(node_id)
            context.append(entry)
            budget_used += len(entry["source"]) // 4
            q.extend(undirected.neighbors(node_id))

    return {"seeds": scored[:3], "context": context}
