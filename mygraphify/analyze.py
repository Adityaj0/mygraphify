import networkx as nx


def god_nodes(G: nx.Graph, top_n: int = 10) -> list[dict]:
    """Highest degree-centrality nodes: the widest blast radius in the graph."""
    if G.number_of_nodes() == 0:
        return []
    undirected = G.to_undirected() if G.is_directed() else G
    centrality = nx.degree_centrality(undirected)
    ranked = sorted(centrality.items(), key=lambda kv: kv[1], reverse=True)[:top_n]
    return [
        {
            "id": node_id,
            "name": G.nodes[node_id].get("name"),
            "source_file": G.nodes[node_id].get("source_file"),
            "degree": undirected.degree[node_id],
            "centrality": round(score, 4),
        }
        for node_id, score in ranked
    ]


def surprising_connections(G: nx.Graph, communities: dict[int, list[str]], top_n: int = 10) -> list[dict]:
    """Edges that cross community boundaries: bridges between otherwise
    separate clusters, often the most interesting structural finding —
    a utility module quietly used by two unrelated feature areas, etc."""
    undirected = G.to_undirected() if G.is_directed() else G
    node_to_community = {n: cid for cid, members in communities.items() for n in members}

    crossing = []
    seen_pairs = set()
    for u, v in undirected.edges():
        cu, cv = node_to_community.get(u), node_to_community.get(v)
        if cu is None or cv is None or cu == cv:
            continue
        pair = tuple(sorted((u, v)))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        crossing.append(
            {
                "source": {"id": u, "name": G.nodes[u].get("name"), "community": cu},
                "target": {"id": v, "name": G.nodes[v].get("name"), "community": cv},
            }
        )
    return crossing[:top_n]


def suggest_questions(G: nx.Graph, communities: dict[int, list[str]], labels: dict[int, str]) -> list[str]:
    """Heuristic question suggestions: pick the two largest communities and
    the top god node, phrase them as natural questions a user might ask."""
    if not communities:
        return []

    ranked_communities = sorted(communities.items(), key=lambda kv: len(kv[1]), reverse=True)
    questions = []

    if len(ranked_communities) >= 2:
        (cid_a, _), (cid_b, _) = ranked_communities[0], ranked_communities[1]
        label_a = labels.get(cid_a, f"Community {cid_a}")
        label_b = labels.get(cid_b, f"Community {cid_b}")
        questions.append(f"How does {label_a} interact with {label_b}?")

    gods = god_nodes(G, top_n=1)
    if gods:
        questions.append(f"What would break if `{gods[0]['name']}` changed its behavior?")

    if ranked_communities:
        top_label = labels.get(ranked_communities[0][0], f"Community {ranked_communities[0][0]}")
        questions.append(f"What is the core responsibility of {top_label}?")

    return questions
