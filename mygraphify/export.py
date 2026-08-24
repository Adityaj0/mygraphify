import json
from pathlib import Path

import networkx as nx


def to_json(G: nx.Graph, communities: dict[int, list[str]], out_path: str) -> bool:
    """Writes graph.json. Refuses to shrink an existing graph.json (guards
    against an accidental partial run clobbering a good prior build)."""
    node_to_community = {n: cid for cid, members in communities.items() for n in members}

    existing_count = 0
    out = Path(out_path)
    if out.exists():
        try:
            existing_count = len(json.loads(out.read_text())["nodes"])
        except (OSError, KeyError, json.JSONDecodeError):
            existing_count = 0

    if G.number_of_nodes() < existing_count:
        return False

    data = {
        "nodes": [
            {"id": n, "community": node_to_community.get(n), **G.nodes[n]}
            for n in G.nodes
        ],
        "edges": [
            {"source": u, "target": v, **G.edges[u, v]}
            for u, v in G.edges
        ],
    }
    out.write_text(json.dumps(data, indent=2))
    return True


_HTML_TEMPLATE = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Graph Visualization</title>
<style>
  body {{ margin: 0; background: #0f1115; color: #e6e8ee; font-family: sans-serif; overflow: hidden; }}
  #info {{ position: absolute; top: 12px; left: 12px; font-size: 13px; background: rgba(20,22,30,0.85);
           padding: 8px 12px; border-radius: 6px; max-width: 320px; }}
  canvas {{ display: block; }}
</style>
</head>
<body>
<div id="info">Nodes: {node_count} · Edges: {edge_count} · Communities: {community_count}<br>Drag to pan, scroll to zoom, click a node to see details.</div>
<canvas id="canvas"></canvas>
<script>
const graphData = {graph_json};

const canvas = document.getElementById('canvas');
const ctx = canvas.getContext('2d');
function resize() {{ canvas.width = window.innerWidth; canvas.height = window.innerHeight; }}
resize();
window.addEventListener('resize', resize);

const nodes = graphData.nodes.map((n, i) => ({{
  ...n,
  x: Math.cos(i * 2.4) * 300 + canvas.width / 2 + (Math.random() - 0.5) * 100,
  y: Math.sin(i * 2.4) * 300 + canvas.height / 2 + (Math.random() - 0.5) * 100,
  vx: 0, vy: 0,
}}));
const nodeIndex = new Map(nodes.map((n, i) => [n.id, i]));
const edges = graphData.edges
  .map(e => ({{ source: nodeIndex.get(e.source), target: nodeIndex.get(e.target) }}))
  .filter(e => e.source !== undefined && e.target !== undefined);

const communityColors = ['#6ea8fe', '#fe8a6e', '#8afe6e', '#fe6ecc', '#c0a4ff', '#ffd166', '#4ecdc4', '#f76c6c'];

function step() {{
  // simple spring + repulsion simulation
  for (let i = 0; i < nodes.length; i++) {{
    for (let j = i + 1; j < nodes.length; j++) {{
      const a = nodes[i], b = nodes[j];
      let dx = a.x - b.x, dy = a.y - b.y;
      let distSq = dx * dx + dy * dy || 0.01;
      let force = 1200 / distSq;
      let dist = Math.sqrt(distSq);
      dx /= dist; dy /= dist;
      a.vx += dx * force; a.vy += dy * force;
      b.vx -= dx * force; b.vy -= dy * force;
    }}
  }}
  for (const e of edges) {{
    const a = nodes[e.source], b = nodes[e.target];
    let dx = b.x - a.x, dy = b.y - a.y;
    a.vx += dx * 0.01; a.vy += dy * 0.01;
    b.vx -= dx * 0.01; b.vy -= dy * 0.01;
  }}
  for (const n of nodes) {{
    n.vx *= 0.85; n.vy *= 0.85;
    n.x += n.vx; n.y += n.vy;
  }}
}}

let offsetX = 0, offsetY = 0, scale = 1;
let dragging = false, lastX = 0, lastY = 0;
canvas.addEventListener('mousedown', e => {{ dragging = true; lastX = e.clientX; lastY = e.clientY; }});
window.addEventListener('mouseup', () => dragging = false);
window.addEventListener('mousemove', e => {{
  if (dragging) {{ offsetX += e.clientX - lastX; offsetY += e.clientY - lastY; lastX = e.clientX; lastY = e.clientY; }}
}});
canvas.addEventListener('wheel', e => {{ scale *= e.deltaY < 0 ? 1.1 : 0.9; e.preventDefault(); }}, {{ passive: false }});

canvas.addEventListener('click', e => {{
  const mx = (e.clientX - offsetX) / scale, my = (e.clientY - offsetY) / scale;
  let closest = null, closestDist = 20 / scale;
  for (const n of nodes) {{
    const d = Math.hypot(n.x - mx, n.y - my);
    if (d < closestDist) {{ closest = n; closestDist = d; }}
  }}
  const info = document.getElementById('info');
  if (closest) {{
    info.innerHTML = `<strong>${{closest.name}}</strong><br>${{closest.source_file}}<br>community ${{closest.community}}`;
  }}
}});

function draw() {{
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.fillStyle = '#0f1115';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.translate(offsetX, offsetY);
  ctx.scale(scale, scale);

  ctx.strokeStyle = 'rgba(150,160,180,0.25)';
  ctx.lineWidth = 1 / scale;
  for (const e of edges) {{
    const a = nodes[e.source], b = nodes[e.target];
    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
  }}

  for (const n of nodes) {{
    ctx.fillStyle = communityColors[(n.community ?? 0) % communityColors.length];
    ctx.beginPath();
    ctx.arc(n.x, n.y, 5, 0, Math.PI * 2);
    ctx.fill();
  }}
}}

function loop() {{
  step();
  draw();
  requestAnimationFrame(loop);
}}
loop();
</script>
</body>
</html>
"""


def to_html(G: nx.Graph, communities: dict[int, list[str]], out_path: str) -> None:
    node_to_community = {n: cid for cid, members in communities.items() for n in members}
    data = {
        "nodes": [
            {
                "id": n,
                "name": G.nodes[n].get("name"),
                "source_file": G.nodes[n].get("source_file"),
                "community": node_to_community.get(n),
            }
            for n in G.nodes
        ],
        "edges": [{"source": u, "target": v} for u, v in G.edges],
    }
    html = _HTML_TEMPLATE.format(
        node_count=G.number_of_nodes(),
        edge_count=G.number_of_edges(),
        community_count=len(communities),
        graph_json=json.dumps(data),
    )
    Path(out_path).write_text(html)
