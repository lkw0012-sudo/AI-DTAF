"""reporting / cpt responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any
from dtafai.models.capabilities import CAPS, CATEGORY_STYLE, PRIORITY_LABEL

def generate_cpt_html(priorities: Dict[str, str]) -> str:
    def tile_html(row: int, col: int, cap_id: str, name: str) -> str:
        cat = cap_id.split(".")[0]
        st = CATEGORY_STYLE.get(cat, {"bg": "#fff", "border": "#ccc", "text": "#222"})
        p = priorities.get(cap_id)  # "E"/"H"/"F"/None
        badge = PRIORITY_LABEL.get(p, "—")
        badge_class = {"E": "pE", "H": "pH", "F": "pF"}.get(p, "pN")

        return f"""
        <div class="tile {badge_class}" style="grid-row:{row};grid-column:{col};background:{st['bg']};border-color:{st['border']};color:{st['text']}">
          <div class="badge">{badge}</div>
          <div class="capid">{cap_id}</div>
          <div class="name">{name}</div>
        </div>
        """

    tiles = "\n".join(tile_html(*c) for c in CAPS)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Digital Twin Capabilities Periodic Table v1.2</title>
<style>
  body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;margin:0;padding:24px;background:#fafafa;color:#111}}
  .wrap{{max-width:1100px;margin:0 auto}}
  h1{{margin:0 0 6px;font-size:24px}}
  .sub{{margin:0 0 18px;color:#444}}
  .grid{{display:grid;grid-template-columns:repeat(8,1fr);grid-template-rows:repeat(8,minmax(80px,auto));gap:10px}}
  .tile{{border:2px solid;border-radius:10px;padding:10px;position:relative;box-shadow:0 1px 0 rgba(0,0,0,.04);transition:transform .12s ease,box-shadow .12s ease}}
  .tile:hover{{transform:translateY(-2px);box-shadow:0 6px 18px rgba(0,0,0,.08)}}
  .badge{{position:absolute;top:8px;left:8px;font-size:10px;font-weight:800;letter-spacing:.4px;padding:3px 6px;border-radius:6px;background:rgba(255,255,255,.78)}}
  .capid{{font-size:12px;font-weight:900;margin-top:18px}}
  .name{{font-size:12px;line-height:1.2;margin-top:6px;opacity:.95}}

  .pE{{outline:3px solid rgba(46,204,113,.18)}}
  .pH{{outline:3px solid rgba(243,156,18,.18)}}
  .pF{{outline:3px solid rgba(149,165,166,.20)}}
  .pE .badge{{border-left:6px solid #2ecc71}}
  .pH .badge{{border-left:6px solid #f39c12}}
  .pF .badge{{border-left:6px solid #95a5a6}}
  .pN .badge{{border-left:6px solid #bbb}}

  .legend{{margin-top:18px;display:grid;grid-template-columns:repeat(3,1fr);gap:10px}}
  .leg{{border:1px solid #ddd;border-radius:10px;padding:10px;background:#fff}}
  .sw{{display:inline-block;width:14px;height:14px;border-radius:4px;margin-right:8px;vertical-align:middle;border:2px solid transparent}}
  @media (max-width:780px){{ .grid{{grid-template-columns:repeat(4,1fr)}} }}
</style>
</head>
<body>
<div class="wrap">
  <h1>Digital Twin Capabilities Periodic Table v1.2</h1>
  <div class="sub">Complete Framework of 60+ Core Capabilities</div>

  <div class="grid">
    {tiles}
  </div>

  <div class="legend">
    <div class="leg"><span class="sw" style="background:{CATEGORY_STYLE['DS']['bg']};border-color:{CATEGORY_STYLE['DS']['border']}"></span><b>DS</b>: Enables data access, ingestion and data management across the platform from the edge to the cloud</div>
    <div class="leg"><span class="sw" style="background:{CATEGORY_STYLE['IR']['bg']};border-color:{CATEGORY_STYLE['IR']['border']}"></span><b>IR</b>: Enables data access to existing internal and external enterprise systems and applications</div>
    <div class="leg"><span class="sw" style="background:{CATEGORY_STYLE['IC']['bg']};border-color:{CATEGORY_STYLE['IC']['border']}"></span><b>IC</b>: Provides an environment for the development and deployment of industrial digital twin solutions</div>
    <div class="leg"><span class="sw" style="background:{CATEGORY_STYLE['UX']['bg']};border-color:{CATEGORY_STYLE['UX']['border']}"></span><b>UX</b>: Provides the user with the ability to interact with digital twins and visualize its data</div>
    <div class="leg"><span class="sw" style="background:{CATEGORY_STYLE['MG']['bg']};border-color:{CATEGORY_STYLE['MG']['border']}"></span><b>MG</b>: System and ecosystem management capabilities</div>
    <div class="leg"><span class="sw" style="background:{CATEGORY_STYLE['TW']['bg']};border-color:{CATEGORY_STYLE['TW']['border']}"></span><b>TW</b>: Security, privacy, safety, reliability and resilience capabilities</div>
  </div>
</div>
</body>
</html>"""
