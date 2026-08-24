import argparse
import json
import sys
from pathlib import Path

from mygraphify.analyze import god_nodes, suggest_questions, surprising_connections
from mygraphify.benchmark import run_benchmark
from mygraphify.build import build_from_extraction
from mygraphify.cluster import cluster, score_all
from mygraphify.detect import MAX_CODE_FILE_BYTES, detect
from mygraphify.export import to_html, to_json
from mygraphify.extract import extract
from mygraphify.query import explain as explain_node
from mygraphify.query import path as path_between
from mygraphify.query import query as query_graph
from mygraphify.report import generate

OUT_DIR = "mygraphify-out"


def cmd_build(args: argparse.Namespace) -> None:
    root = Path(args.path).resolve()
    out_dir = root / OUT_DIR
    out_dir.mkdir(exist_ok=True)

    print(f"Scanning {root}...")
    detection = detect(root)
    print(
        f"Corpus: {detection['total_files']} files "
        f"({len(detection['files']['code'])} code, {len(detection['files']['document'])} docs), "
        f"~{detection['total_words']} words"
    )
    if detection["skipped_large"]:
        print(
            f"Skipped {len(detection['skipped_large'])} oversized files "
            f"(>{MAX_CODE_FILE_BYTES // 1000}KB) — likely generated/vendored code"
        )

    if detection["total_files"] == 0:
        print("No supported files found.")
        sys.exit(1)

    print("Extracting (tree-sitter AST, no LLM)...")
    extraction = extract(detection["files"]["code"], str(root))
    print(f"Extracted: {len(extraction['nodes'])} nodes, {len(extraction['edges'])} edges")

    if len(extraction["nodes"]) == 0:
        print("ERROR: extraction produced no nodes.")
        sys.exit(1)

    G = build_from_extraction(extraction, directed=args.directed)

    print("Clustering (Louvain)...")
    communities = cluster(G)
    cohesion = score_all(G, communities)
    labels = {cid: f"Community {cid}" for cid in communities}

    gods = god_nodes(G, top_n=args.top_n)
    surprises = surprising_connections(G, communities)
    questions = suggest_questions(G, communities, labels)

    wrote = to_json(G, communities, str(out_dir / "graph.json"))
    if not wrote:
        print("ERROR: refused to shrink graph.json (existing graph has more nodes). Use --force to override.")
        if not args.force:
            sys.exit(1)

    report = generate(G, communities, cohesion, labels, gods, surprises, detection, str(root), questions)
    (out_dir / "GRAPH_REPORT.md").write_text(report)

    if not args.no_viz:
        to_html(G, communities, str(out_dir / "graph.html"))

    print(f"\nGraph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges, {len(communities)} communities")
    print(f"Outputs in {out_dir}/")
    print("  graph.json, GRAPH_REPORT.md" + ("" if args.no_viz else ", graph.html"))

    print("\n## God Nodes")
    for g in gods[:5]:
        print(f"  - {g['name']} ({g['source_file']}) — degree {g['degree']}")

    print("\n## Surprising Connections")
    if surprises:
        for s in surprises[:5]:
            print(f"  - {s['source']['name']} <-> {s['target']['name']}")
    else:
        print("  - none found")

    print("\n## Suggested Questions")
    for q in questions:
        print(f"  - {q}")


def _load_graph(path: str):
    out_dir = Path(path).resolve() / OUT_DIR
    graph_json_path = out_dir / "graph.json"
    if not graph_json_path.exists():
        print(f"No graph found at {graph_json_path}. Run a build first.")
        sys.exit(1)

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


def cmd_query(args: argparse.Namespace) -> None:
    G, _ = _load_graph(args.path)
    result = query_graph(G, args.question, root=args.path, mode="dfs" if args.dfs else "bfs", budget=args.budget)
    print(json.dumps(result, indent=2))


def cmd_path(args: argparse.Namespace) -> None:
    G, _ = _load_graph(args.path)
    result = path_between(G, args.source, args.target, root=args.path)
    if result is None:
        print(f"No path found between '{args.source}' and '{args.target}'")
        sys.exit(1)
    print(" -> ".join(n["name"] for n in result))


def cmd_explain(args: argparse.Namespace) -> None:
    G, communities = _load_graph(args.path)
    result = explain_node(G, communities, args.name, root=args.path)
    if result is None:
        print(f"No node named '{args.name}' found")
        sys.exit(1)
    print(json.dumps(result, indent=2))


def cmd_benchmark(args: argparse.Namespace) -> None:
    G, _ = _load_graph(args.path)
    questions = args.questions or [
        f"how does {G.nodes[n].get('name')} work" for n in list(G.nodes)[: args.auto_n]
    ]
    result = run_benchmark(G, args.path, questions)

    print(f"{'question':<45} {'naive tok':>10} {'graph tok':>10} {'reduction':>10}")
    total_naive, total_graph = 0, 0
    for row in result["rows"]:
        print(
            f"{row['question'][:44]:<45} {row['naive_tokens']:>10} "
            f"{row['graph_tokens']:>10} {row['reduction_pct']:>9}%"
        )
        total_naive += row["naive_tokens"]
        total_graph += row["graph_tokens"]

    overall = round((1 - total_graph / total_naive) * 100, 1) if total_naive else 0.0
    print(f"\nOverall token reduction across {len(result['rows'])} questions: {overall}%")
    print("(approximate token counts: chars/4, not a real tokenizer — relative comparison only)")


def main() -> None:
    parser = argparse.ArgumentParser(prog="mygraphify")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_parser = subparsers.add_parser("build", help="build a graph from a directory")
    build_parser.add_argument("path")
    build_parser.add_argument("--directed", action="store_true")
    build_parser.add_argument("--no-viz", action="store_true")
    build_parser.add_argument("--force", action="store_true")
    build_parser.add_argument("--top-n", type=int, default=10, dest="top_n")
    build_parser.set_defaults(func=cmd_build)

    query_parser = subparsers.add_parser("query", help="ask a question against an existing graph")
    query_parser.add_argument("path")
    query_parser.add_argument("question")
    query_parser.add_argument("--dfs", action="store_true")
    query_parser.add_argument("--budget", type=int, default=2000)
    query_parser.set_defaults(func=cmd_query)

    path_parser = subparsers.add_parser("path", help="shortest path between two named nodes")
    path_parser.add_argument("path")
    path_parser.add_argument("source")
    path_parser.add_argument("target")
    path_parser.set_defaults(func=cmd_path)

    explain_parser = subparsers.add_parser("explain", help="explain a single node")
    explain_parser.add_argument("path")
    explain_parser.add_argument("name")
    explain_parser.set_defaults(func=cmd_explain)

    benchmark_parser = subparsers.add_parser("benchmark", help="token-cost comparison: naive file dump vs graph query")
    benchmark_parser.add_argument("path")
    benchmark_parser.add_argument("questions", nargs="*", help="questions to benchmark; auto-generated if omitted")
    benchmark_parser.add_argument("--auto-n", type=int, default=5, dest="auto_n")
    benchmark_parser.set_defaults(func=cmd_benchmark)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
