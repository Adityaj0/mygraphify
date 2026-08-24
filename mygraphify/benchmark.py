"""
Metrics: token-cost comparison (naive full-file context vs. graph-query
context) and latency timing for build/query.

Token counts use tiktoken's cl100k_base encoding — a real BPE tokenizer,
not a chars/4 approximation. This isn't billing a real LLM call (no API
key involved), just using the same tokenizer family modern LLMs use so
the numbers are exact rather than estimated.
"""

import time
from pathlib import Path

import networkx as nx
import tiktoken

from mygraphify.detect import detect
from mygraphify.query import query as query_graph

_encoding = tiktoken.get_encoding("cl100k_base")

# Common English words that would make every naive keyword match trivially
# match nearly the whole corpus (a real developer grepping wouldn't search
# for "how" or "does") — filtering these makes the naive baseline realistic
# instead of inflated by stopwords.
_STOPWORDS = {
    "how", "does", "what", "the", "work", "are", "and", "for", "with",
    "this", "that", "have", "from", "system", "handled",
}


def _count_tokens(text: str) -> int:
    return len(_encoding.encode(text, disallowed_special=()))


def _load_corpus(root: str) -> list[tuple[str, str, int]]:
    """Walks the corpus ONCE and caches (relative_path, lowercased_text,
    token_count) for every indexed-language file — token count is computed
    here, a single pass over the whole corpus, so per-question scoring
    below never re-encodes or re-concatenates large text again.

    Re-walking + re-reading the whole repo per question (an earlier version
    of this function) caused a 5GB+ blowup and 16+ minute runtime on
    aws-cdk; even after caching the walk, repeatedly joining matched files
    into one giant string and re-encoding it per question *still* grew
    unbounded (killed again at 6GB) — summing precomputed per-file token
    counts avoids ever holding a multi-hundred-MB string at once.

    Uses detect() — the same file list the real `build` command indexes —
    rather than its own raw rglob. An earlier version walked independently
    and skipped detect()'s oversized-file cap, silently pulling in the
    huge generated files build() excludes (some run tens of MB), which
    inflated naive token counts into the hundreds of millions per question.
    """
    detection = detect(Path(root))
    corpus: list[tuple[str, str, int]] = []
    for file_path in detection["files"]["code"]:
        try:
            text = Path(file_path).read_text(errors="ignore")
        except OSError:
            continue
        rel_path = str(Path(file_path).relative_to(Path(root).resolve()))
        corpus.append((rel_path, text.lower(), _count_tokens(text)))
    return corpus


def naive_context_tokens(corpus: list[tuple[str, str, int]], question: str) -> dict:
    """
    Worst-case naive baseline: an agent with no graph grep's the corpus for
    the question's keywords, then reads each matching file *in full* as
    context (the common pattern before retrieval — "just read the files
    that mention X"). Sums precomputed per-file token counts rather than
    concatenating and re-encoding matched files' text.
    """
    words = [
        w.lower()
        for w in question.replace("?", "").split()
        if len(w) > 2 and w.lower() not in _STOPWORDS
    ]
    matched_files = []
    total_tokens = 0

    for rel_path, text_lower, token_count in corpus:
        if any(w in text_lower for w in words):
            matched_files.append(rel_path)
            total_tokens += token_count

    return {
        "strategy": "naive_full_file_dump",
        "matched_files": matched_files,
        "tokens": total_tokens,
    }


def graph_context_tokens(G: nx.Graph, root: str, question: str) -> dict:
    """The graph-query baseline: BFS from name-matched seeds, real source
    snippets only for the matched nodes and their direct neighbors."""
    result = query_graph(G, question, root=root, mode="bfs", budget=100_000)
    combined_source = "\n".join(entry.get("source", "") for entry in result["context"])
    return {
        "strategy": "graph_query",
        "matched_nodes": [c["name"] for c in result["context"]],
        "tokens": _count_tokens(combined_source),
    }


def run_benchmark(G: nx.Graph, root: str, questions: list[str]) -> dict:
    corpus = _load_corpus(root)
    rows = []
    for question in questions:
        naive = naive_context_tokens(corpus, question)
        graph = graph_context_tokens(G, root, question)
        naive_tokens = naive["tokens"] or 1  # avoid div-by-zero
        reduction_pct = round((1 - graph["tokens"] / naive_tokens) * 100, 1)
        rows.append(
            {
                "question": question,
                "naive_tokens": naive["tokens"],
                "naive_files": len(naive["matched_files"]),
                "graph_tokens": graph["tokens"],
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
