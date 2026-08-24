import networkx as nx


def build_from_extraction(extraction: dict, directed: bool = False) -> nx.Graph:
    G = nx.DiGraph() if directed else nx.Graph()
    for n in extraction["nodes"]:
        G.add_node(n["id"], **{k: v for k, v in n.items() if k != "id"})
    for e in extraction["edges"]:
        if e["source"] in G and e["target"] in G:
            G.add_edge(e["source"], e["target"], type=e["type"], confidence=e["confidence"])
    return G
