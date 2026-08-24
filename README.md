# mygraphify

Turn any codebase into a queryable knowledge graph — no LLM, no API key, no cloud dependency.

`mygraphify` walks a directory, parses code with [tree-sitter](https://tree-sitter.github.io/tree-sitter/) (Python, JavaScript, TypeScript), builds a call graph, runs community detection (Louvain), and surfaces "god nodes" (the most-connected, highest-blast-radius code). You can then query it, trace paths between two functions, or ask it to explain any single piece of code — all from the graph, without re-reading the whole repo.

Tested on [aws/aws-cdk](https://github.com/aws/aws-cdk) (8,900+ files): full build in **13.7s**, and querying the graph for context instead of dumping whole files cut token usage by **~79%** on real questions.

## Install

```bash
pip install mygraphify
```

## Usage

```bash
# Build a graph for a directory (writes to <path>/mygraphify-out/)
mygraphify build .
mygraphify build /path/to/repo --directed --top-n 20

# Ask a question — BFS/DFS traversal from name-matched seed nodes
mygraphify query . "how does authentication work"
mygraphify query . "how does authentication work" --dfs --budget 5000

# Shortest path between two named functions/classes
mygraphify path . login_handler send_email

# Explain a single node: its community, degree, and direct callers/callees
mygraphify explain . login_handler

# Token-cost comparison: naive full-file context vs. graph-query context
mygraphify benchmark . "how does auth work" "what does the parser do"
```

Each `build` writes three files to `<path>/mygraphify-out/`:

- `graph.json` — the full graph (nodes, edges, community assignment)
- `GRAPH_REPORT.md` — god nodes, communities, surprising cross-community connections, suggested questions
- `graph.html` — a self-contained interactive force-directed visualization (open it in a browser, no server needed)

## Use it from an AI assistant automatically (MCP)

Installing `mygraphify` also installs an MCP server (`mygraphify-mcp`), so any
MCP-compatible AI assistant — Claude Code, Claude Desktop, etc. — can call
`mygraphify_query` / `mygraphify_explain` / `mygraphify_path` directly instead
of grepping or reading whole files into its own context. This is what makes
"the assistant traverses the graph instead of grepping" happen automatically,
rather than requiring you to tell it to shell out to the CLI each time.

Add to your MCP client config (e.g. Claude Code's `.mcp.json`, or Claude
Desktop's `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "mygraphify": {
      "command": "mygraphify-mcp"
    }
  }
}
```

Exposed tools: `mygraphify_build`, `mygraphify_query`, `mygraphify_explain`,
`mygraphify_path`, `mygraphify_god_nodes`, `mygraphify_overview`. The
assistant calls `mygraphify_build` once per repo, then prefers the others
over reading files directly.

## How it works

1. **Detect** — walks the directory, skips `node_modules`/`.git`/generated files, and skips any single code file over 500KB (almost always generated/vendored code, not hand-written logic).
2. **Extract** — parses each file with tree-sitter, emits one node per function/class/method with its signature and source location.
3. **Resolve calls** — matches each call site's callee name against node names in the corpus. Names matching more than 20 candidate nodes are treated as too generic to be meaningful (a name-collision safeguard — without it, common names like `get`/`add` produce combinatorial false "god nodes").
4. **Build + cluster** — assembles a NetworkX graph, runs Louvain community detection, computes degree centrality for god nodes.
5. **Query/path/explain** — traverses the persisted graph for targeted context instead of re-scanning source.

Everything above is deterministic structural analysis (AST + graph algorithms) — there is no LLM call anywhere in the pipeline, so it costs nothing to run and needs no API key.

## Honesty notes

- Call edges are inferred by **name matching**, not true symbol resolution — tree-sitter alone can't resolve imports across files. Every edge is tagged `confidence: "INFERRED"` for this reason.
- Community detection and centrality are standard graph algorithms (Louvain modularity, degree centrality) — not novel research, just applied structurally to code.

## Supported languages

Python, JavaScript, TypeScript. Adding a language means adding a tree-sitter grammar dependency and its unit/call node-kind mappings in `mygraphify/extract.py`.

## License

MIT
