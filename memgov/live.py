"""Panel web local en vivo (sin paquetes externos) para ver exámenes, sesiones y comparaciones A vs B."""
import argparse
import contextlib
import gzip
import json
import os
import queue
import sys
import threading
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import VERSION, compare, verdict
from .text import t, tr

DEFAULT_PORT = 8765
MAX_SERIES_POINTS = 600


class LiveHub:
    """Cola de eventos SSE en memoria para empujar lecturas en vivo al navegador sin tocar Wine ni la GPU."""

    def __init__(self):
        self._lock = threading.Lock()
        self._drained = threading.Condition(self._lock)
        self._clients = []
        self._history = []
        self._finished = False

    def subscribe(self):
        q = queue.Queue(maxsize=256)
        with self._lock:
            self._clients.append(q)
            snapshot = list(self._history)
        for item in snapshot:
            try:
                q.put_nowait(item)
            except queue.Full:
                break
        return q

    def unsubscribe(self, q):
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)
            if not self._clients:
                self._drained.notify_all()

    def publish(self, event, payload):
        item = (event, payload)
        with self._lock:
            if event == "done":
                self._finished = True
            self._history.append(item)
            if len(self._history) > 500:
                self._history = self._history[-500:]
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(item)
            except queue.Full:
                if event == "done":
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        q.put_nowait(item)
                    except queue.Full:
                        pass

    def finish(self, results_dir, rel_path=None):
        """Publica el evento `done` con el informe recién guardado y la lista actualizada."""
        payload = {}
        if rel_path:
            payload["path"] = rel_path
            bundle = load_report_bundle(results_dir, rel_path)
            if bundle is not None:
                payload["bundle"] = bundle
        payload["reports"] = list_reports(results_dir)
        self.publish("done", payload)

    def wait_drained(self, timeout=1.0):
        """Espera brevemente a que los clientes SSE reciban `done` y cierren la conexión."""
        deadline = time.monotonic() + timeout
        with self._drained:
            while self._clients:
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                self._drained.wait(timeout=left)
            return True


def _classify_report(data):
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("probes"), dict):
        return "exam"
    if "stutters" in data and "status" in data:
        return "observe"
    if "demo" in data and "metrics" in data:
        return "demo"
    return None


def _summarize_entry(rel_path, data, kind):
    raw_layer = data.get("layer")
    layer = raw_layer if isinstance(raw_layer, dict) else {}
    layer_id = layer.get("id") or (raw_layer if isinstance(raw_layer, str) else "") or data.get("layer_id") or ""
    layer_ver = layer.get("graphics_version") or data.get("graphics_version") or ""
    entry = {
        "path": rel_path,
        "kind": kind,
        "layer": layer_id,
        "version": layer_ver,
        "memgov": data.get("memgov", ""),
        "arch": data.get("arch", ""),
        "date": data.get("date", ""),
    }
    if kind == "exam":
        source = data.get("probes") if isinstance(data.get("probes"), dict) else data.get("answers", {})
        counts = {"passes": 0, "improvable": 0, "breaks": 0, "other": 0}
        for ans in source.values():
            v = ans.get("verdict") if isinstance(ans, dict) else ""
            if v in counts:
                counts[v] += 1
            else:
                counts["other"] += 1
        entry["summary"] = counts
    elif kind == "observe":
        mb = data.get("memory_breakdown") or {}
        entry["summary"] = {
            "game": data.get("game", ""),
            "status": data.get("status", ""),
            "peak_mb": data.get("peak_mb"),
            "own_mb": mb.get("own_mb"),
            "graphics_mb": mb.get("graphics_mb"),
            "stutters": len(data.get("stutters") or []),
            "duration_s": data.get("duration_s"),
        }
    elif kind == "demo":
        entry["summary"] = data.get("metrics", {})
    return entry


def list_reports(results_dir):
    """Recorre una carpeta de resultados y devuelve los informes JSON válidos, del más reciente al más antiguo."""
    if not results_dir or not os.path.isdir(results_dir):
        return []
    found = []
    root = os.path.abspath(results_dir)
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            if not name.endswith(".json") or name.endswith(".raw.json"):
                continue
            full = os.path.join(dirpath, name)
            try:
                mtime = os.path.getmtime(full)
                with open(full, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            kind = _classify_report(data)
            if not kind:
                continue
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            entry = _summarize_entry(rel, data, kind)
            entry["mtime"] = mtime
            found.append(entry)
    found.sort(key=lambda item: item["mtime"], reverse=True)
    return found


def _safe_resolve(results_dir, rel_path):
    root = os.path.abspath(results_dir)
    target = os.path.abspath(os.path.join(root, rel_path))
    if target != root and not target.startswith(root + os.sep):
        return None
    return target


def _downsample(items, limit=MAX_SERIES_POINTS):
    if len(items) <= limit:
        return items
    step = len(items) / limit
    return [items[int(i * step)] for i in range(limit)]


def _normalize_samples(samples):
    """Filas de `observe.save_raw` (listas) u objetos antiguos → puntos con `t_s`, `mb` y `wired_mb`."""
    usable = [s for s in samples if s is not None]
    if not usable:
        return []
    first = usable[0][0] if isinstance(usable[0], (list, tuple)) and len(usable[0]) >= 5 else None
    if first is None:
        first = usable[0].get("at_ms", 0) if isinstance(usable[0], dict) else 0
    points = []
    for s in usable:
        if isinstance(s, (list, tuple)):
            if len(s) < 5:
                continue
            points.append({"t_s": round((s[0] - first) / 1000.0, 3), "mb": s[4] or 0, "wired_mb": 0})
        elif isinstance(s, dict):
            points.append({"t_s": round((s.get("at_ms", first) - first) / 1000.0, 3), "mb": s.get("mb") or 0,
                           "wired_mb": s.get("wired_mb") or 0})
    return points


def load_report_bundle(results_dir, rel_path):
    """Carga un informe JSON y, si existe junto a él, su serie temporal .raw.json.gz."""
    target = _safe_resolve(results_dir, rel_path)
    if not target or not os.path.isfile(target):
        return None
    try:
        with open(target, encoding="utf-8") as f:
            report = json.load(f)
    except (OSError, ValueError):
        return None
    kind = _classify_report(report)
    if not kind:
        return None
    raw_series = None
    raw_name = report.get("raw_readings")
    if isinstance(raw_name, str) and raw_name:
        raw_path = os.path.join(os.path.dirname(target), os.path.basename(raw_name))
        if os.path.isfile(raw_path):
            try:
                with gzip.open(raw_path, "rt", encoding="utf-8") as gf:
                    raw = json.load(gf)
                if isinstance(raw, dict) and isinstance(raw.get("samples"), list):
                    points = _normalize_samples(raw["samples"])
                    raw_series = {
                        "count": len(raw["samples"]),
                        "duration_s": points[-1]["t_s"] if points else None,
                        "samples": _downsample(points),
                    }
            except (OSError, ValueError):
                raw_series = None
    return {"kind": kind, "path": rel_path, "report": report, "raw": raw_series}


def compare_pair(results_dir, path_a, path_b):
    """Compara dos informes del mismo tipo (A vs B) para la vista comparativa del panel."""
    a = load_report_bundle(results_dir, path_a)
    b = load_report_bundle(results_dir, path_b)
    if not a or not b:
        return {"error": "report not found"}
    if a["kind"] != b["kind"]:
        return {"error": "reports have different types"}
    if a["kind"] == "observe":
        try:
            res = compare.compare_builds([a["report"]], [b["report"]])
        except compare.NotComparable as e:
            return {"error": str(e)}
        return {"kind": "observe", "a": path_a, "b": path_b, "result": res}
    if a["kind"] == "exam":
        try:
            rows, notes = verdict.diff(a["report"], b["report"], allow_diff=True)
        except (ValueError, verdict.NotComparable) as e:
            return {"error": str(e)}
        code, worse, unclear = verdict.gate(rows)
        changes = [{"probe": p, "was": prev, "now": curr, "direction": "worse" if p in worse else "changed"}
                   for p, prev, curr in rows if prev != curr]
        return {"kind": "exam", "a": path_a, "b": path_b, "exit_code": code, "changes": changes, "notes": [str(n) for n in notes]}
    return {"error": "unsupported report type"}


HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>memgov live</title>
<style>
:root{--bg:#f8fafc;--card:#ffffff;--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;--blue:#2563eb;--green:#16a34a;--amber:#d97706;--red:#dc2626;--soft:#f1f5f9;}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--ink);line-height:1.45}
header{background:var(--card);border-bottom:1px solid var(--line);padding:16px 28px;display:flex;align-items:center;justify-content:space-between;gap:16px}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:17px;letter-spacing:-0.01em}
.dot{width:10px;height:10px;border-radius:50%;background:var(--green);display:inline-block}
.dot.idle{background:var(--muted)}
.sub{font-size:13px;color:var(--muted);font-weight:400}
.layout{max-width:1240px;margin:0 auto;padding:24px 28px;display:grid;grid-template-columns:290px 1fr;gap:24px}
@media(max-width:900px){.layout{grid-template-columns:1fr}}
.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px}
.sidebar h2{font-size:12px;text-transform:uppercase;letter-spacing:0.06em;color:var(--muted);margin:0 0 12px}
.list{display:flex;flex-direction:column;gap:8px;max-height:72vh;overflow:auto}
.item{border:1px solid var(--line);border-radius:9px;padding:10px 12px;cursor:pointer;background:var(--card);transition:border-color .15s,background .15s}
.item:hover{border-color:#cbd5e1;background:#fcfdff}
.item.active{border-color:var(--blue);background:#eff6ff}
.item-top{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:13px;font-weight:600}
.item-meta{font-size:12px;color:var(--muted);margin-top:3px;word-break:break-all}
.tag{font-size:11px;padding:2px 7px;border-radius:999px;background:var(--soft);color:var(--muted);font-weight:600}
.tag.exam{background:#eff6ff;color:var(--blue)}
.tag.observe{background:#f0fdf4;color:var(--green)}
.kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:20px}
@media(max-width:650px){.kpis{grid-template-columns:1fr}}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px}
.kpi-label{font-size:12px;color:var(--muted);margin-bottom:4px}
.kpi-val{font-size:26px;font-weight:700;letter-spacing:-0.02em}
.kpi-sub{font-size:12px;color:var(--muted);margin-top:4px}
.section-title{font-size:14px;font-weight:600;margin:0 0 12px;display:flex;justify-content:space-between;align-items:center}
.bar-wrap{height:14px;background:var(--soft);border-radius:999px;overflow:hidden;display:flex;margin:10px 0 8px}
.bar-seg{height:100%}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:12px;color:var(--muted)}
.legend span{display:inline-flex;align-items:center;gap:6px}
.swatch{width:10px;height:10px;border-radius:3px;display:inline-block}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line)}
th{font-size:11px;text-transform:uppercase;letter-spacing:0.05em;color:var(--muted);font-weight:600}
.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:600}
.pill.passes{background:#dcfce7;color:#166534}
.pill.improvable{background:#fef3c7;color:#92400e}
.pill.breaks{background:#fee2e2;color:#991b1b}
.pill.other{background:var(--soft);color:var(--muted)}
.chart-box{width:100%;height:220px}
.compare-bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:16px}
select,button{font:inherit;font-size:13px;padding:6px 10px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink)}
button{cursor:pointer;background:var(--blue);color:#fff;border-color:var(--blue);font-weight:600}
button.ghost{background:var(--card);color:var(--ink);border-color:var(--line)}
.empty{color:var(--muted);font-size:14px;padding:28px 0;text-align:center}
.stack{display:flex;flex-direction:column;gap:18px}
</style>
</head>
<body>
<header>
  <div class="brand"><span id="dot" class="dot idle"></span> memgov live <span class="sub" id="status-text">Ready</span></div>
  <div class="sub">v__VERSION__ · zero-overhead external viewer</div>
</header>
<div class="layout">
  <aside class="panel sidebar">
    <h2>Sessions &amp; Reports</h2>
    <div id="report-list" class="list"><div class="empty">Loading…</div></div>
  </aside>
  <main class="stack">
    <div class="panel">
      <div class="section-title"><span>A vs B Comparison</span></div>
      <div class="compare-bar">
        <select id="cmp-a"></select>
        <span class="sub">vs</span>
        <select id="cmp-b"></select>
        <button id="cmp-run">Compare</button>
        <button id="refresh-btn" class="ghost">Refresh</button>
      </div>
      <div id="cmp-out" class="sub">Pick two reports of the same kind to compare.</div>
    </div>
    <div id="live-banner" class="panel" style="display:none">
      <div class="section-title"><span>Live Stream</span><span id="live-meta" class="sub"></span></div>
      <div id="live-chart" class="chart-box"></div>
    </div>
    <div id="detail"><div class="panel empty">Select a report on the left to inspect its memory, graphics breakdown and verdicts.</div></div>
  </main>
</div>
<script>
const $ = s => document.querySelector(s);
let reports = [];
let activePath = null;
let livePoints = [];

function esc(s){return String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));}
function fmtMb(v){return v==null?"—":`${Math.round(v)} MB`;}

function svgLineChart(points, opts={}){
  if(!points || points.length < 2) return '<div class="empty">Not enough points to draw a chart.</div>';
  const W=800, H=210, padL=48, padR=16, padT=16, padB=26;
  const xs = points.map(p=>p.t), ys = points.map(p=>p.mb), ws = points.map(p=>p.wired||0);
  const maxX = Math.max(...xs, 1), minX = Math.min(...xs, 0);
  const maxY = Math.max(...ys, ...ws, 64) * 1.1;
  const sx = x => padL + ((x - minX) / Math.max(maxX - minX, 0.001)) * (W - padL - padR);
  const sy = y => H - padB - (y / maxY) * (H - padT - padB);
  const line = arr => arr.map((v,i)=>`${i?"L":"M"}${sx(xs[i]).toFixed(1)},${sy(v).toFixed(1)}`).join(" ");
  const stutters = (opts.stutters||[]).map(t=>`<line x1="${sx(t).toFixed(1)}" y1="${padT}" x2="${sx(t).toFixed(1)}" y2="${H-padB}" stroke="#dc2626" stroke-width="1.2" stroke-dasharray="3,3" opacity="0.7"/>`).join("");
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%">
    <line x1="${padL}" y1="${padT}" x2="${W-padR}" y2="${padT}" stroke="#e2e8f0"/>
    <line x1="${padL}" y1="${H-padB}" x2="${W-padR}" y2="${H-padB}" stroke="#cbd5e1"/>
    <text x="${padL-6}" y="${padT+4}" text-anchor="end" font-size="11" fill="#64748b">${Math.round(maxY)} MB</text>
    <text x="${padL-6}" y="${H-padB}" text-anchor="end" font-size="11" fill="#64748b">0</text>
    <text x="${W-padR}" y="${H-6}" text-anchor="end" font-size="11" fill="#64748b">${maxX.toFixed(1)} s</text>
    ${stutters}
    <path d="${line(ys)}" fill="none" stroke="#2563eb" stroke-width="2.2"/>
    ${ws.some(v=>v>0)?`<path d="${line(ws)}" fill="none" stroke="#d97706" stroke-width="1.8" stroke-dasharray="5,3"/>`:""}
  </svg>`;
}

function renderList(items, preferredPath=null){
  reports = Array.isArray(items) ? items : [];
  const list = $("#report-list");
  if(!reports.length){
    list.innerHTML = '<div class="empty">No saved reports found yet.</div>';
    $("#cmp-a").innerHTML = "";
    $("#cmp-b").innerHTML = "";
    return;
  }
  const chosen = preferredPath || activePath;
  list.innerHTML = reports.map(it=>`
    <div class="item ${it.path===chosen?"active":""}" data-path="${esc(it.path)}">
      <div class="item-top"><span>${esc(it.layer||it.path.split("/").pop())}</span><span class="tag ${esc(it.kind)}">${esc(it.kind)}</span></div>
      <div class="item-meta">${esc(it.path)}</div>
    </div>`).join("");
  list.querySelectorAll(".item").forEach(el=>el.onclick=()=>selectReport(el.dataset.path));
  const opts = reports.map(it=>`<option value="${esc(it.path)}">[${esc(it.kind)}] ${esc(it.path)}</option>`).join("");
  $("#cmp-a").innerHTML = opts;
  $("#cmp-b").innerHTML = opts;
  if(reports.length > 1) $("#cmp-b").selectedIndex = 1;
}

async function loadList(){
  try{
    const r = await fetch("/api/reports");
    const items = await r.json();
    renderList(items);
    if(!activePath && reports.length) selectReport(reports[0].path);
  }catch(_){
    $("#status-text").textContent = "Live session ended · run 'memgov live' to browse saved reports";
  }
}

async function selectReport(path){
  activePath = path;
  document.querySelectorAll(".item").forEach(el=>el.classList.toggle("active", el.dataset.path===path));
  try{
    const r = await fetch(`/api/report?path=${encodeURIComponent(path)}`);
    const bundle = await r.json();
    renderDetail(bundle);
  }catch(_){
    $("#status-text").textContent = "Live session ended · run 'memgov live' to browse saved reports";
  }
}

function renderDetail(bundle){
  const el = $("#detail");
  const rep = bundle.report;
  if(bundle.kind === "observe"){
    const mb = rep.memory_breakdown || {};
    const total = mb.total_mb || rep.peak_mb || 0;
    const gPct = total ? Math.round((mb.graphics_mb||0)/total*100) : 0;
    const oPct = total ? Math.round((mb.own_mb||0)/total*100) : 0;
    const rPct = Math.max(0, 100 - gPct - oPct);
    const series = bundle.raw && bundle.raw.samples ? bundle.raw.samples.map(s=>({t:s.t_s ?? ((s.at_ms||0)/1000), mb:s.mb||0, wired:s.wired_mb||0})) : [];
    const stutterTs = (rep.stutters||[]).map(s=>s.at_s||0);
    const duration = bundle.raw && bundle.raw.duration_s != null ? bundle.raw.duration_s : rep.duration_s;
    el.innerHTML = `
      <div class="kpis">
        <div class="kpi"><div class="kpi-label">Peak / Own RAM</div><div class="kpi-val">${fmtMb(mb.own_mb ?? rep.peak_mb)}</div><div class="kpi-sub">Peak total: ${fmtMb(rep.peak_mb)}</div></div>
        <div class="kpi"><div class="kpi-label">Graphics / Wired</div><div class="kpi-val">${fmtMb(mb.graphics_mb ?? rep.wired_peak_mb)}</div><div class="kpi-sub">Duration: ${duration != null ? Math.round(duration) + " s" : "—"}</div></div>
        <div class="kpi"><div class="kpi-label">Stutters</div><div class="kpi-val">${(rep.stutters||[]).length}</div><div class="kpi-sub">Status: ${esc(rep.status)}</div></div>
      </div>
      ${mb.total_mb ? `<div class="panel">
        <div class="section-title"><span>Memory Breakdown (footprint)</span><span class="sub">${fmtMb(mb.total_mb)} total</span></div>
        <div class="bar-wrap">
          <div class="bar-seg" style="width:${gPct}%;background:#2563eb"></div>
          <div class="bar-seg" style="width:${oPct}%;background:#d97706"></div>
          <div class="bar-seg" style="width:${rPct}%;background:#94a3b8"></div>
        </div>
        <div class="legend">
          <span><i class="swatch" style="background:#2563eb"></i>Graphics ${fmtMb(mb.graphics_mb)}</span>
          <span><i class="swatch" style="background:#d97706"></i>Own ${fmtMb(mb.own_mb)}</span>
          <span><i class="swatch" style="background:#94a3b8"></i>Other ${fmtMb(mb.other_mb)}</span>
        </div>
      </div>` : ""}
      <div class="panel">
        <div class="section-title"><span>RAM Timeline</span><span class="sub">${series.length ? series.length + " points" : "No raw series attached"}</span></div>
        <div class="chart-box">${svgLineChart(series, {stutters: stutterTs})}</div>
      </div>
      <div class="panel">
        <div class="section-title"><span>Stutters (${(rep.stutters||[]).length})</span></div>
        ${(rep.stutters||[]).length ? `<table><thead><tr><th>At (s)</th><th>Pause (ms)</th><th>Swap</th><th>Kind</th></tr></thead><tbody>
          ${rep.stutters.map(s=>`<tr><td>${s.at_s}</td><td>${s.ms}</td><td>${esc(s.swap||"")}</td><td>${esc(s.cause||"—")}</td></tr>`).join("")}
        </tbody></table>` : '<div class="empty">No stutters recorded.</div>'}
      </div>`;
  } else if(bundle.kind === "exam"){
    const answers = rep.probes || rep.answers || {};
    const keys = Object.keys(answers);
    const pass = keys.filter(k=>(answers[k]||{}).verdict==="passes").length;
    const imp = keys.filter(k=>(answers[k]||{}).verdict==="improvable").length;
    const brk = keys.filter(k=>(answers[k]||{}).verdict==="breaks").length;
    const layerObj = rep.layer && typeof rep.layer === "object" ? rep.layer : {};
    const layerId = layerObj.id || (typeof rep.layer === "string" ? rep.layer : "");
    const layerVer = rep.graphics_version || layerObj.graphics_version || "";
    el.innerHTML = `
      <div class="kpis">
        <div class="kpi"><div class="kpi-label">Passes</div><div class="kpi-val" style="color:var(--green)">${pass}</div><div class="kpi-sub">of ${keys.length} probes</div></div>
        <div class="kpi"><div class="kpi-label">Improvable</div><div class="kpi-val" style="color:var(--amber)">${imp}</div><div class="kpi-sub">legal, retains RAM</div></div>
        <div class="kpi"><div class="kpi-label">Breaks</div><div class="kpi-val" style="color:var(--red)">${brk}</div><div class="kpi-sub">${esc(rep.arch||"")} · memgov ${esc(rep.memgov||"")}</div></div>
      </div>
      <div class="panel">
        <div class="section-title"><span>Exam Verdicts</span><span class="sub">${esc(layerId)} ${esc(layerVer)}</span></div>
        <table><thead><tr><th>Probe</th><th>Verdict</th><th>Details</th></tr></thead><tbody>
          ${keys.map(k=>{
            const a = answers[k] || {};
            const cls = ["passes","improvable","breaks"].includes(a.verdict) ? a.verdict : "other";
            return `<tr><td><strong>${esc(k)}</strong></td><td><span class="pill ${cls}">${esc(a.verdict)}</span></td><td>${esc(a.reason||a.why||"")}</td></tr>`;
          }).join("")}
        </tbody></table>
      </div>`;
  } else {
    el.innerHTML = `<div class="panel"><pre>${esc(JSON.stringify(rep, null, 2))}</pre></div>`;
  }
}

$("#cmp-run").onclick = async () => {
  const a = $("#cmp-a").value, b = $("#cmp-b").value;
  if(!a || !b) return;
  try{
    const r = await fetch(`/api/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`);
    const d = await r.json();
    if(d.error){ $("#cmp-out").textContent = d.error; return; }
    if(d.kind === "observe"){
      const res = d.result;
      const valsA = res.signal === "own_mb" ? res.own_before_mb : res.before_mb;
      const valsB = res.signal === "own_mb" ? res.own_after_mb : res.after_mb;
      const aMb = (valsA||[])[0], bMb = (valsB||[])[0];
      const pct = res.change != null ? `${(res.change*100).toFixed(1)}%` : "";
      $("#cmp-out").innerHTML = `<strong>${esc(res.verdict)}</strong> · signal: <code>${esc(res.signal)}</code> · A: ${fmtMb(aMb)} → B: ${fmtMb(bMb)} (${pct})`;
    } else if(d.kind === "exam"){
      const rows = (d.changes||[]).map(c=>`<li><strong>${esc(c.probe)}</strong>: ${esc(c.was)} → ${esc(c.now)} (${esc(c.direction)})</li>`).join("");
      $("#cmp-out").innerHTML = rows ? `<ul>${rows}</ul>` : "No verdict changes between A and B.";
    }
  }catch(_){
    $("#cmp-out").textContent = "Live session ended · run 'memgov live' to browse saved reports";
  }
};
$("#refresh-btn").onclick = loadList;

function connectSSE(){
  let finished = false;
  const es = new EventSource("/api/events");
  es.onopen = () => { if(finished) return; $("#dot").classList.remove("idle"); $("#status-text").textContent = "Connected (SSE)"; };
  es.onerror = () => { if(finished) return; $("#dot").classList.add("idle"); $("#status-text").textContent = "Reconnecting…"; };
  es.addEventListener("sample", e => {
    const d = JSON.parse(e.data);
    livePoints.push({t: d.at_s ?? livePoints.length, mb: d.mb || 0, wired: d.wired_mb || 0});
    if(livePoints.length > 600) livePoints.shift();
    $("#live-banner").style.display = "block";
    $("#live-meta").textContent = `${Math.round(d.mb||0)} MB · ${d.label||""}`;
    $("#live-chart").innerHTML = svgLineChart(livePoints);
  });
  es.addEventListener("done", e => {
    finished = true;
    es.close();
    $("#dot").classList.remove("idle");
    $("#status-text").textContent = "Finished";
    const meta = $("#live-meta");
    if(meta && meta.textContent && !meta.textContent.includes("Finished")) meta.textContent += " · Finished";
    let d = {};
    try{ d = JSON.parse(e.data || "{}"); }catch(_){}
    if(Array.isArray(d.reports)){
      renderList(d.reports, d.path || null);
    }else{
      loadList();
    }
    if(d.bundle){
      activePath = d.path || d.bundle.path || activePath;
      document.querySelectorAll(".item").forEach(el=>el.classList.toggle("active", el.dataset.path===activePath));
      renderDetail(d.bundle);
    }else if(d.path){
      selectReport(d.path);
    }
  });
}

loadList();
connectSSE();
</script>
</body>
</html>
"""


def make_handler(results_dir, hub):
    html_bytes = HTML_PAGE.replace("__VERSION__", VERSION).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send_json(self, obj, status=HTTPStatus.OK):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            params = urllib.parse.parse_qs(parsed.query)
            if path in ("/", "/index.html"):
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return
            if path == "/api/reports":
                self._send_json(list_reports(results_dir))
                return
            if path == "/api/report":
                rel = (params.get("path") or [""])[0]
                bundle = load_report_bundle(results_dir, rel)
                if not bundle:
                    self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._send_json(bundle)
                return
            if path == "/api/compare":
                a = (params.get("a") or [""])[0]
                b = (params.get("b") or [""])[0]
                self._send_json(compare_pair(results_dir, a, b))
                return
            if path == "/api/events":
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                q = hub.subscribe()
                try:
                    self.wfile.write(b": connected\n\n")
                    self.wfile.flush()
                    while True:
                        try:
                            ev, payload = q.get(timeout=15)
                            chunk = f"event: {ev}\ndata: {json.dumps(payload)}\n\n".encode("utf-8")
                        except queue.Empty:
                            ev, chunk = None, b": ping\n\n"
                        self.wfile.write(chunk)
                        self.wfile.flush()
                        if ev == "done":
                            break
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    hub.unsubscribe(q)
                    self.close_connection = True
                return
            self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    return Handler


class _SilentThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


def start_server(results_dir="results", host="127.0.0.1", port=DEFAULT_PORT, hub=None):
    hub = hub or LiveHub()
    server = _SilentThreadingHTTPServer((host, port), make_handler(results_dir, hub))
    return server, hub


@contextlib.contextmanager
def live_session(enabled, results_dir="results", port=DEFAULT_PORT):
    """Arranca el panel web en un hilo de fondo mientras corre exam/observe; si el puerto está ocupado, elige uno libre."""
    if not enabled:
        yield None
        return
    try:
        server, hub = start_server(results_dir, port=port)
    except OSError:
        server, hub = start_server(results_dir, port=0)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    print(tr("memgov live listening on {url} (Ctrl+C to stop)", url=url), flush=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield hub
    finally:
        if not hub._finished:
            hub.publish("done", {})
        hub.wait_drained(timeout=1.0)
        server.shutdown()
        server.server_close()


def main(argv=None):
    p = argparse.ArgumentParser(prog="memgov.live", description=tr("Opens a local live web dashboard to inspect exams, sessions and A vs B comparisons."))
    p.add_argument("--results", default="results", help=tr("folder with saved reports (default: results)"))
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help=tr("local port to listen on (default: 8765)"))
    p.add_argument("--open", action="store_true", help=tr("open the dashboard in the default browser"))
    a = p.parse_args(argv)
    if not 0 <= a.port <= 65535:
        p.error(tr("port must be between 0 and 65535"))
    server, _ = start_server(a.results, port=a.port)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    print(tr("memgov live listening on {url} (Ctrl+C to stop)", url=url), flush=True)
    if a.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
