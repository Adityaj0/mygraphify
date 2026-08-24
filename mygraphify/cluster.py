import networkx as nx
from networkx.algorithms.community import louvain_communities


def cluster(G: nx.Graph) -> dict[int, list[str]]:
    """Louvain community detection. Works on the undirected view since
    modularity is defined for undirected graphs."""
    if G.number_of_nodes() == 0:
        return {}
    undirected = G.to_undirected() if G.is_directed() else G
    communities = louvain_communities(undirected, seed=42)
    return {i: sorted(members) for i, members in enumerate(communities)}


def score_all(G: nx.Graph, communities: dict[int, list[str]]) -> dict[int, float]:
    """Cohesion score per community: internal edge density (0-1). Higher
    means the community's members mostly call each other rather than
    reaching outward."""
    undirected = G.to_undirected() if G.is_directed() else G
    scores = {}
    for cid, members in communities.items():
        member_set = set(members)
        if len(member_set) < 2:
            scores[cid] = 1.0
            continue
        internal = sum(1 for u, v in undirected.edges(member_set) if v in member_set)
        possible = len(member_set) * (len(member_set) - 1) / 2
        scores[cid] = round(internal / possible, 3) if possible else 0.0
    return scores
