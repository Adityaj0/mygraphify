"""
Metrics: token-cost comparison (naive full-file context vs. graph-query
context) and latency timing for build/query.

Token counts here are an approximation (chars / 4), the standard rule-of-
thumb ratio for English/code text — not a real tokenizer call. That's
intentional: this benchmark runs with no LLM and no API key, purely to
measure the retrieval strategy's context size, not to bill anything.
"""

import time
from pathlib import Path

import networkx as nx

from mygraphify.query import query as query_graph

CHARS_PER_TOKEN = 4  # rough approximation, not a real tokenizer


def _approx_tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN


def naive_context_tokens(root: str, question: str) -> dict:
    """
    Worst-case naive baseline: an agent with no graph grep's the corpus for
    the question's keywords, then reads each matching file *in full* as
    context (the common pattern before retrieval — "just read the files
    that mention X").
    """
    words = [w.lower() for w in question.replace("?", "").split() if len(w) > 2]
    root_path = Path(root)
    matched_files = []
    total_chars = 0

    for path in root_path.rglob("*.py"):
        if "mygraphify-out" in path.parts or ".venv" in path.parts:
            continue
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        if any(w in text.lower() for w in words):
            matched_files.append(str(path.relative_to(root_path)))
            total_chars += len(text)

    return {
        "strategy": "naive_full_file_dump",
        "matched_files": matched_files,
        "approx_tokens": _approx_tokens("x" * total_chars),
    }


def graph_context_tokens(G: nx.Graph, root: str, question: str) -> dict:
    """The graph-query baseline: BFS from name-matched seeds, real source
    snippets only for the matched nodes and their direct neighbors."""
    result = query_graph(G, question, root=root, mode="bfs", budget=100_000)
    total_chars = sum(len(entry.get("source", "")) for entry in result["context"])
    return {
        "strategy": "graph_query",
        "matched_nodes": [c["name"] for c in result["context"]],
        "approx_tokens": _approx_tokens("x" * total_chars),
    }


def run_benchmark(G: nx.Graph, root: str, questions: list[str]) -> dict:
    rows = []
    for question in questions:
        naive = naive_context_tokens(root, question)
        graph = graph_context_tokens(G, root, question)
        naive_tokens = naive["approx_tokens"] or 1  # avoid div-by-zero
        reduction_pct = round((1 - graph["approx_tokens"] / naive_tokens) * 100, 1)
        rows.append(
            {
                "question": question,
                "naive_tokens": naive["approx_tokens"],
                "naive_files": len(naive["matched_files"]),
                "graph_tokens": graph["approx_tokens"],
                "graph_nodes": len(graph["matched_nodes"]),
                "reduction_pct": reduction_pct,
            }
        )
    return {"rows": rows}


def time_build(build_fn) -> float:
    """Times a zero-arg callable (e.g. a full `mygraphify build` run) in seconds."""
    start = time.perf_counter()
    build_fn()
    return time.perf_counter() - start
