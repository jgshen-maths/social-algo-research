#!/usr/bin/env python3
"""成果看板生成（WO-10A）：docs/scorecard.json + 契约 + 报告 → docs/index.html 与 docs/reports/WO-xx.html。

- 零外部依赖：样式与脚本全部内嵌，不引用任何 CDN、字体或外部图片；可直接双击打开，
  也可经 GitHub Pages（main 分支 / docs 目录）浏览。
- 首页顶部：总体完成度、五项核心指标、最新阶段核心可执行结论（只摘录已合并报告第 4 章策略原文）。
- 论断账本可按 WO / 证据等级 / 人群 / 状态 / 关键词筛选。人群关联规则：报告第 3 章人群表里
  写着该人群 ID 的那一行引用了该论断编号，或论断原文提到该 ID。
- 先运行 scripts/score_research.py 生成 docs/scorecard.json；缺少时本脚本会以 --no-sims 方式现算一份。

用法：python scripts/build_dashboard.py [--root DIR]
"""
from __future__ import annotations

import argparse
import ast
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    CLAIM_LINE_RE,
    EVIDENCE_LEVELS,
    REPO_ROOT,
    REQUIRED_SECTIONS,
    SEGMENT_TOKEN_RE,
    list_reports,
    load_yaml,
    parse_report,
    split_front_matter,
)
import score_research  # noqa: E402

LEVEL_NAMES = score_research.LEVEL_NAMES
STATUS_NAMES = {"active": "有效", "contested": "有争议", "superseded": "已被取代", "retracted": "已撤回"}
CLAIM_REF_RE = re.compile(r"C-WO\d{2}-\d{2,3}")
esc = html.escape


def pct(x) -> str:
    return "未测" if x is None else f"{x * 100:.1f}%"


# ---------------------------------------------------------------------------
# 极简 Markdown 渲染（只覆盖报告用到的子集；全部先转义）
# ---------------------------------------------------------------------------
def inline(text: str) -> str:
    s = esc(text, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\[(C-WO\d{2}-\d{2,3})\]", r'<span class="cid">\1</span>', s)
    s = re.sub(r"\[(S-\d{2,3})\]", r'<span class="sid">\1</span>', s)
    s = re.sub(r"\[(PAPER|PLATFORM_DOC|CASE|SPECULATION)\]", r'<span class="lv lv-\1">\1</span>', s)
    s = re.sub(r"\[@([A-Za-z0-9_.:\-]+)\]", r'<span class="cite">@\1</span>', s)
    return s


def _row_cells(line: str) -> list[str]:
    t = line.strip()
    if t.startswith("|"):
        t = t[1:]
    if t.endswith("|"):
        t = t[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", t)]


def render_markdown(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    list_stack: list[tuple[int, str]] = []  # (缩进, 标签)
    para: list[str] = []

    def flush_para():
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para.clear()

    def close_lists(to_indent: int = -1):
        while list_stack and list_stack[-1][0] > to_indent:
            _, tag = list_stack.pop()
            out.append(f"</li></{tag}>")

    sep_re = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            flush_para()
            close_lists()
            buf = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            out.append("<pre><code>" + esc("\n".join(buf), quote=False) + "</code></pre>")
            i += 1
            continue
        h = re.match(r"^(#{1,4})\s+(.*)$", line)
        if h:
            flush_para()
            close_lists()
            lvl = len(h.group(1))
            out.append(f"<h{lvl + 1}>{inline(h.group(2))}</h{lvl + 1}>")
            i += 1
            continue
        if line.strip().startswith("|") and i + 1 < len(lines) and sep_re.match(lines[i + 1]):
            flush_para()
            close_lists()
            head = _row_cells(line)
            out.append('<div class="tablewrap"><table><thead><tr>' + "".join(f"<th>{inline(c)}</th>" for c in head)
                       + "</tr></thead><tbody>")
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in _row_cells(lines[i])) + "</tr>")
                i += 1
            out.append("</tbody></table></div>")
            continue
        li = re.match(r"^(\s*)([-*+]|\d+\.)\s+(.*)$", line)
        if li:
            flush_para()
            indent = len(li.group(1).replace("\t", "  "))
            tag = "ol" if li.group(2)[0].isdigit() else "ul"
            body = li.group(3)
            if list_stack and indent > list_stack[-1][0]:
                out.append(f"<{tag}>")
                list_stack.append((indent, tag))
            else:
                close_lists(indent)
                if list_stack and list_stack[-1][0] == indent:
                    out.append("</li>")
                else:
                    out.append(f"<{tag}>")
                    list_stack.append((indent, tag))
            cm = CLAIM_LINE_RE.match(line)
            sm = re.match(r"^\s*(?:[-*+]|\d+\.)\s*\[(S-\d{2,3})\]", line)
            anchor = f' id="{cm.group(1)}"' if cm else (f' id="{sm.group(1)}"' if sm else "")
            out.append(f"<li{anchor}>" + inline(body))
            i += 1
            continue
        if not line.strip():
            flush_para()
            i += 1
            continue
        if list_stack and line.startswith(" "):
            out.append(" " + inline(line.strip()))
            i += 1
            continue
        close_lists()
        para.append(line.strip())
        i += 1
    flush_para()
    close_lists()
    return "\n".join(out)


# ---------------------------------------------------------------------------
# 数据整理
# ---------------------------------------------------------------------------
def segment_links(root: Path, seg_ids: set[str]) -> dict[str, set[str]]:
    """论断编号 -> 关联人群 ID（规则见模块说明）。"""
    links: dict[str, set[str]] = {}
    for path in list_reports(root):
        rep = parse_report(path)
        s3 = dict(rep.sections).get(REQUIRED_SECTIONS[2]) or []
        for _, text in s3:
            if not text.strip().startswith("|"):
                continue
            segs = set(SEGMENT_TOKEN_RE.findall(text)) & seg_ids
            for cid in CLAIM_REF_RE.findall(text):
                links.setdefault(cid, set()).update(segs)
        # 论断行及其缩进的子条目
        current = None
        for line in rep.body.splitlines():
            m = CLAIM_LINE_RE.match(line)
            if m and not line.startswith(" "):
                current = m.group(1)
            elif not line.startswith(" ") and line.strip():
                current = None
            if current:
                segs = set(SEGMENT_TOKEN_RE.findall(line)) & seg_ids
                if segs:
                    links.setdefault(current, set()).update(segs)
    return links


def sim_summaries(root: Path) -> list[dict]:
    out = []
    for p in sorted((root / "sims").glob("wo[0-9][0-9]_*.py")):
        try:
            doc = ast.get_docstring(ast.parse(p.read_text(encoding="utf-8"))) or ""
        except SyntaxError:
            doc = ""
        first = next((ln.strip() for ln in doc.splitlines() if ln.strip()), "")
        m = re.match(r"wo(\d{2})_", p.name)
        out.append({"wo": f"WO-{m.group(1)}", "file": f"sims/{p.name}", "summary": first,
                    "has_test": (p.parent / f"test_{p.name}").is_file()})
    return out


def collect(root: Path, sc: dict) -> dict:
    ledger = load_yaml(root / "contracts" / "CLAIM_LEDGER.yaml") or {}
    seg_data = load_yaml(root / "contracts" / "SEGMENT_ENUM.yaml") or {}
    segments = [s for s in (seg_data.get("segments") or []) if isinstance(s, dict)]
    seg_ids = {str(s.get("id")) for s in segments}
    links = segment_links(root, seg_ids)
    report_wos = {p.stem for p in list_reports(root)}
    claims = []
    for c in ledger.get("claims") or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id"))
        segs = set(links.get(cid, set())) | (set(SEGMENT_TOKEN_RE.findall(str(c.get("statement") or ""))) & seg_ids)
        wo = str(c.get("wo"))
        claims.append({
            "id": cid,
            "wo": wo,
            "evidence": str(c.get("evidence")),
            "status": str(c.get("status") or "active"),
            "statement": str(c.get("statement") or ""),
            "sources": [str(s) for s in (c.get("sources") or [])],
            "conflicts_with": [str(s) for s in (c.get("conflicts_with") or [])],
            "segments": sorted(segs),
            "href": f"reports/{wo}.html#{cid}" if wo in report_wos else "",
        })
    return {
        "claims": claims,
        "conflicts": [x for x in (ledger.get("conflicts") or []) if isinstance(x, dict)],
        "segments": segments,
        "seg_version": seg_data.get("version"),
        "seg_locked": seg_data.get("locked"),
        "sims": sim_summaries(root),
    }


# ---------------------------------------------------------------------------
# 页面
# ---------------------------------------------------------------------------
CSS = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#1f2328;--muted:#5b636b;--line:#dcdfe3;--accent:#2f5fa7;
--good:#1a7f37;--warn:#9a6700;--bad:#cf222e;--chip:#eef1f5}
@media (prefers-color-scheme:dark){:root{--bg:#15181c;--card:#1e2227;--ink:#e6e8ea;--muted:#a0a7ae;
--line:#353b42;--accent:#7aa7e8;--good:#4cc26a;--warn:#e0b341;--bad:#ff6b6b;--chip:#2a3036}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.6 -apple-system,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif}
main{max-width:1180px;margin:0 auto;padding:20px 16px 60px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:19px;margin:32px 0 10px;padding-top:8px;border-top:1px solid var(--line)}
h3{font-size:16px;margin:18px 0 6px}h4,h5{font-size:15px;margin:14px 0 4px}
a{color:var(--accent)}.muted{color:var(--muted)}.small{font-size:13px}
nav.top{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0 4px}nav.top a{background:var(--chip);padding:3px 10px;
border-radius:999px;text-decoration:none;font-size:13px}
.bar{height:14px;background:var(--chip);border-radius:7px;overflow:hidden;margin:6px 0}
.bar>span{display:block;height:100%;background:var(--accent)}
.stages{display:flex;flex-wrap:wrap;gap:8px;margin-top:6px}.stage{background:var(--chip);border-radius:6px;padding:2px 8px;font-size:13px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:14px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.card .k{font-size:13px;color:var(--muted)}.card .v{font-size:26px;font-weight:600;margin:2px 0}
.card .d{font-size:13px;color:var(--muted)}.red{color:var(--bad)!important}.ok{color:var(--good)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px}
.tablewrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;background:var(--card)}
th,td{border:1px solid var(--line);padding:5px 8px;text-align:left;vertical-align:top}th{background:var(--chip)}
.lv{display:inline-block;font-size:12px;padding:0 6px;border-radius:4px;background:var(--chip);white-space:nowrap}
.lv-SPECULATION{color:var(--warn)}.lv-PAPER{color:var(--good)}
.cid,.sid{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px;color:var(--accent)}
.cite{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;color:var(--muted)}
.filters{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0}
.filters select,.filters input{font:inherit;padding:4px 6px;border:1px solid var(--line);border-radius:6px;
background:var(--card);color:var(--ink)}.filters input{min-width:220px}
ol.actions li{margin-bottom:8px}details summary{cursor:pointer;color:var(--accent)}
code{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px;background:var(--chip);padding:0 3px;border-radius:3px}
pre{background:var(--chip);padding:10px;overflow-x:auto}
.report li{margin:3px 0}
"""

JS = r"""
(function () {
  var data = JSON.parse(document.getElementById("claims-data").textContent);
  var levelNames = data.levelNames, statusNames = data.statusNames;
  var claims = data.claims;
  var el = function (id) { return document.getElementById(id); };
  function fill(select, values, labels) {
    values.forEach(function (v) {
      var o = document.createElement("option");
      o.value = v;
      o.textContent = labels && labels[v] ? v + " " + labels[v] : v;
      select.appendChild(o);
    });
  }
  var wos = [], segs = [], seen = {};
  claims.forEach(function (c) {
    if (!seen["w" + c.wo]) { seen["w" + c.wo] = 1; wos.push(c.wo); }
    c.segments.forEach(function (s) { if (!seen["s" + s]) { seen["s" + s] = 1; segs.push(s); } });
  });
  segs.sort();
  fill(el("f-wo"), wos);
  fill(el("f-level"), data.levels, levelNames);
  fill(el("f-seg"), segs, data.segmentNames);
  fill(el("f-status"), Object.keys(statusNames), statusNames);
  function textOf(c) {
    return (c.id + " " + c.statement + " " + c.sources.join(" ") + " " + c.segments.join(" ")).toLowerCase();
  }
  function cell(tr, html) { var td = document.createElement("td"); td.innerHTML = html; tr.appendChild(td); return td; }
  function escapeHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function render() {
    var wo = el("f-wo").value, lv = el("f-level").value, sg = el("f-seg").value, st = el("f-status").value;
    var kw = el("f-kw").value.trim().toLowerCase();
    var words = kw ? kw.split(/\s+/) : [];
    var body = el("claims-body");
    body.innerHTML = "";
    var n = 0;
    claims.forEach(function (c) {
      if (wo && c.wo !== wo) return;
      if (lv && c.evidence !== lv) return;
      if (sg && c.segments.indexOf(sg) < 0) return;
      if (st && c.status !== st) return;
      if (words.length) {
        var t = textOf(c);
        for (var i = 0; i < words.length; i++) { if (t.indexOf(words[i]) < 0) return; }
      }
      n += 1;
      var tr = document.createElement("tr");
      var id = escapeHtml(c.id);
      cell(tr, c.href ? '<a href="' + escapeHtml(c.href) + '"><span class="cid">' + id + "</span></a>" : '<span class="cid">' + id + "</span>");
      cell(tr, '<span class="lv lv-' + escapeHtml(c.evidence) + '">' + escapeHtml(levelNames[c.evidence] || c.evidence) + "</span>");
      var stTxt = statusNames[c.status] || c.status;
      cell(tr, c.status === "active" ? escapeHtml(stTxt) : '<span class="red">' + escapeHtml(stTxt) + "</span>");
      var extra = "";
      if (c.conflicts_with.length) { extra += '<div class="small muted">冲突：' + escapeHtml(c.conflicts_with.join("、")) + "</div>"; }
      if (c.sources.length) { extra += '<div class="small cite">' + escapeHtml(c.sources.join(" · ")) + "</div>"; }
      cell(tr, escapeHtml(c.statement) + extra);
      cell(tr, c.segments.length ? escapeHtml(c.segments.join(" ")) : '<span class="muted">—</span>');
      body.appendChild(tr);
    });
    el("claims-count").textContent = "显示 " + n + " / " + claims.length + " 条";
  }
  ["f-wo", "f-level", "f-seg", "f-status"].forEach(function (id) { el(id).addEventListener("change", render); });
  el("f-kw").addEventListener("input", render);
  el("f-reset").addEventListener("click", function () {
    ["f-wo", "f-level", "f-seg", "f-status"].forEach(function (id) { el(id).value = ""; });
    el("f-kw").value = "";
    render();
  });
  render();
})();
"""


def json_for_script(obj) -> str:
    # 内嵌在 <script type="application/json"> 中：把 < > & 转义为 \u 形式，避免提前结束标签
    s = json.dumps(obj, ensure_ascii=False)
    return s.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def page(title: str, body: str, scripts: str = "") -> str:
    return ("<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            f"<title>{esc(title)}</title>\n<style>{CSS}</style>\n</head>\n<body>\n<main>\n{body}\n</main>\n"
            f"{scripts}</body>\n</html>\n")


def metric_cards(sc: dict) -> str:
    m = sc["metrics"]
    p, e, c, s, x = m["progress"], m["evidence"], m["citations"], m["strategy_sim"], m["conflicts"]
    on = c["online"]
    spec_cls = "v red" if e["speculation_flag"] else "v"
    cards = [
        ("1 · 进度", f"{p['done']}/{p['total']}", f"已合并工单占全部工单（含插单）{pct(p['ratio'])}；下一张 {p['next_todo'] or '无'}"),
        ("2 · 证据等级占比", f"推测 {pct(e['speculation_ratio'])}",
         f"{e['total_claims']} 条论断：论文 {pct(e['ratios']['PAPER'])} · 官方文档 {pct(e['ratios']['PLATFORM_DOC'])} · "
         f"案例 {pct(e['ratios']['CASE'])}；上限 30%，超过标红", spec_cls),
        ("3 · 引用合规率", f"离线 {pct(c['offline_compliance_rate'])}",
         f"{c['offline_compliant']}/{c['entries']} 条登记字段齐全；在线真实存在率 "
         f"{pct(on['existence_rate']) if on else '未测（看 Actions）'}。离线合规不等于文献真实存在"),
        ("4 · 策略仿真通过率", f"{pct(s['sim_pass_rate'])}",
         f"仿真测试 {s['sim_passed']}/{s['sim_tests']} 通过；{s['strategies']} 条策略中 {s['strategies_complete']} 条写了验证指标与失效条件。"
         "两者都是门禁强制项，100% 只说明格式与代码完整，不说明策略已在真实账号上被验证"),
        ("5 · 冲突裁决数", f"{x['resolved']} 已裁决",
         f"未裁决 {x['unresolved']}；账本共 {x['total']} 条裁决（X-001 起）", "v red" if x["unresolved"] else "v"),
    ]
    out = ['<div class="cards">']
    for item in cards:
        k, v, d = item[0], item[1], item[2]
        cls = item[3] if len(item) > 3 else "v"
        out.append(f'<div class="card"><div class="k">{esc(k)}</div><div class="{cls}">{esc(v)}</div>'
                   f'<div class="d">{esc(d)}</div></div>')
    out.append("</div>")
    return "\n".join(out)


# 结项速查文档（WO-16）：docs/ 下的 Markdown 原文 → 同名 HTML，首页顶部置顶入口
DOC_PAGES = (
    ("one_page_playbook", "一页纸运营手册"),
    ("executive_digest", "17 合 1 精简总报告"),
)
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([A-Za-z0-9_\-]+)\.md\)")


def pinned_docs(root: Path) -> str:
    docs = root / "docs"
    links = [(stem, name) for stem, name in DOC_PAGES if (docs / f"{stem}.md").is_file()]
    if not links:
        return ""
    stem, name = links[0]
    rest = "".join(f'　·　<a href="{s}.html">{esc(n)}</a>' for s, n in links[1:])
    return (f'<div class="panel" id="pinned"><strong>置顶 · <a href="{stem}.html">{esc(name)}</a></strong>'
            f'<span class="small muted">（5 条首批动作 + 3 条红线，一屏看完）</span>{rest}</div>')


def build_doc_page(path: Path, title: str) -> str:
    body = render_markdown(path.read_text(encoding="utf-8"))
    body = MD_LINK_RE.sub(r'<a href="\2.html">\1</a>', body)
    head = f'<p><a href="index.html">← 返回看板</a> · <a href="{esc(path.name)}">Markdown 原文</a></p>'
    return page(title, head + '<div class="report">' + body + "</div>")


def build_index(root: Path, sc: dict, d: dict) -> str:
    m = sc["metrics"]
    p = m["progress"]
    pinned = pinned_docs(root)
    parts = [*([pinned] if pinned else []),
        "<h1>社交平台算法研究 · 成果看板</h1>",
        f'<div class="muted small">由 scripts/build_dashboard.py 自动生成（评分日期 {esc(sc["generated_at"])}），'
        "数据来自 docs/scorecard.json、contracts/ 与 reports/；每轮工单 PR 重跑刷新。</div>",
        '<nav class="top"><a href="#actions">可执行结论</a><a href="#per-wo">评分明细</a><a href="#claims">论断账本</a>'
        '<a href="#conflicts">冲突裁决</a><a href="#segments">人群</a><a href="#sims">仿真</a><a href="#reports">报告</a></nav>',
        f'<h3>总体完成度 {esc(pct(p["ratio"]))}（{p["done"]}/{p["total"]} 张工单）</h3>',
        f'<div class="bar"><span style="width:{(p["ratio"] or 0) * 100:.1f}%"></span></div>',
        '<div class="stages">' + "".join(
            f'<span class="stage">{esc(s["stage"])}：{s["done"]}/{s["total"]}</span>' for s in p["by_stage"]) + "</div>",
        metric_cards(sc),
    ]
    # 可执行结论
    parts.append(f'<h2 id="actions">最新阶段核心可执行结论（{esc(sc["latest_stage"])}）</h2>')
    parts.append('<p class="small muted">逐字摘自已合并报告第 4 章的策略标题与"做法"，未改写；每条的验证指标与失效条件见报告原文。'
                 "这些是待你在自己账号上验证的做法，不是已被证明有效的结论。</p>")
    parts.append('<ol class="actions">')
    for a in sc["latest_actions"]:
        link = f"reports/{a['wo']}.html#{a['sid']}"
        parts.append(f'<li><a href="{esc(link)}">{esc(a["wo"])} {esc(a["sid"])}</a>　{esc(a["headline"])}'
                     + (f'<details><summary>做法</summary><div class="small">{esc(a["practice"])}</div></details>'
                        if a["practice"] else "") + "</li>")
    parts.append("</ol>")
    # 评分明细
    parts.append('<h2 id="per-wo">评分明细（按工单）</h2><div class="tablewrap"><table><thead><tr>'
                 "<th>工单</th><th>标题</th><th>论断</th><th>论文</th><th>官方文档</th><th>案例</th><th>推测</th>"
                 "<th>推测占比</th><th>策略</th><th>策略覆盖</th><th>仿真测试</th></tr></thead><tbody>")
    for w in sc["per_wo"]:
        lv = w["levels"]
        st = w["sim_tests"]
        sim = f"{st['passed']}/{st['total']}" if st else "—"
        cls = ' class="red"' if w["speculation_flag"] else ""
        parts.append(f'<tr><td><a href="reports/{esc(w["wo"])}.html">{esc(w["wo"])}</a></td><td>{esc(w["title"])}</td>'
                     f"<td>{w['claims']}</td><td>{lv['PAPER']}</td><td>{lv['PLATFORM_DOC']}</td><td>{lv['CASE']}</td>"
                     f"<td>{lv['SPECULATION']}</td><td{cls}>{esc(pct(w['speculation_ratio']))}</td>"
                     f"<td>{w['strategies']}</td><td>{esc(pct(w['strategy_coverage']))}</td><td>{esc(sim)}</td></tr>")
    parts.append("</tbody></table></div>")
    c = m["citations"]
    on = c["online"]
    online_txt = (f"在线验真（{esc(str(on['generated_at']))}）：VERIFIED {on['verified']}，DEAD_OR_MISMATCH {on['dead_or_mismatch']}，"
                  f"SKIPPED {on['skipped']}；真实存在率 {pct(on['existence_rate'])}，可判定覆盖率 {pct(on['decidable_coverage'])}。"
                  if on else "在线真实存在率：本次生成没有在线结果（沙盒出站受限）。GitHub Actions 的 online-citation-audit "
                             "工作流每次推送都会在公网核验全部登记引用，结果在该次运行的摘要与 artifact 里。")
    parts.append(f'<p class="small">引用：离线核对率 {pct(c["offline_compliance_rate"])}（{c["offline_compliant"]}/{c["entries"]} 条'
                 f"登记了 URL、标题、抓取日期与原文摘录）；报告引用键已登记 {c['keys_used_registered']}/{c['keys_used']}。"
                 f"{online_txt}离线核对率只说明登记完整，不说明文献真实存在。</p>")
    if sc.get("gates"):
        g = "；".join(f"{k} {'PASS' if v['pass'] else 'FAIL'}" for k, v in sc["gates"].items())
        parts.append(f'<p class="small muted">生成时的门禁快照：{esc(g)}（pytest 结果见仿真测试栏）。</p>')
    # 论断账本
    parts.append('<h2 id="claims">论断账本</h2>')
    parts.append('<p class="small muted">人群一栏的关联规则：报告第 3 章人群表中写着该人群 ID 的那一行引用了这条论断，或论断原文提到该 ID。'
                 "WO-01 至 WO-04 早于人群锁定，没有人群关联。</p>")
    parts.append('<div class="filters"><select id="f-wo"><option value="">全部工单</option></select>'
                 '<select id="f-level"><option value="">全部证据等级</option></select>'
                 '<select id="f-seg"><option value="">全部人群</option></select>'
                 '<select id="f-status"><option value="">全部状态</option></select>'
                 '<input id="f-kw" type="search" placeholder="关键词（空格分隔，需全部命中）">'
                 '<button id="f-reset" type="button">清除</button><span id="claims-count" class="small muted"></span></div>')
    parts.append('<noscript><p class="red">论断筛选需要启用 JavaScript；完整账本见 contracts/CLAIM_LEDGER.yaml。</p></noscript>')
    parts.append('<div class="tablewrap"><table><thead><tr><th>编号</th><th>证据等级</th><th>状态</th><th>论断</th><th>人群</th>'
                 '</tr></thead><tbody id="claims-body"></tbody></table></div>')
    # 冲突裁决
    parts.append('<h2 id="conflicts">冲突裁决</h2><div class="tablewrap"><table><thead><tr><th>编号</th><th>论断</th><th>裁决于</th>'
                 "<th>裁决理由</th><th>结论</th></tr></thead><tbody>")
    for x in d["conflicts"]:
        parts.append(f"<tr><td>{esc(str(x.get('id')))}</td><td>{esc('、'.join(map(str, x.get('claims') or [])))}</td>"
                     f"<td>{esc(str(x.get('decided_in')))}</td><td class=\"small\">{esc(str(x.get('ruling') or ''))}</td>"
                     f"<td class=\"small\">{esc(str(x.get('outcome') or ''))}</td></tr>")
    parts.append("</tbody></table></div>")
    # 人群
    parts.append(f'<h2 id="segments">人群细分（SEGMENT_ENUM version {esc(str(d["seg_version"]))}，'
                 f'{"已锁定" if d["seg_locked"] else "未锁定"}）</h2>')
    counts: dict[str, int] = {}
    for cl in d["claims"]:
        for s in cl["segments"]:
            counts[s] = counts.get(s, 0) + 1
    parts.append('<div class="tablewrap"><table><thead><tr><th>ID</th><th>名称</th><th>判定规则</th><th>关联论断数</th></tr></thead><tbody>')
    for s in d["segments"]:
        sid = str(s.get("id"))
        parts.append(f"<tr><td>{esc(sid)}</td><td>{esc(str(s.get('name') or ''))}</td>"
                     f"<td class=\"small\">{esc(str(s.get('definition') or ''))}</td><td>{counts.get(sid, 0)}</td></tr>")
    parts.append("</tbody></table></div>")
    parts.append('<p class="small muted">判定门槛是设计取值，尚未在真实数据上校准；单个 28 天窗的个人标签不稳定，详见 contracts/SEGMENT_ENUM.yaml。</p>')
    # 仿真
    ss = m["strategy_sim"]
    parts.append(f'<h2 id="sims">仿真结果摘要</h2><p class="small">sims/ 测试 {ss["sim_passed"]}/{ss["sim_tests"]} 通过'
                 f'（{pct(ss["sim_pass_rate"])}）。仿真全部是机制推演，参数是示意值，只说明形状与条件，不是平台真实数值。</p>')
    parts.append('<div class="tablewrap"><table><thead><tr><th>工单</th><th>仿真脚本</th><th>说明（脚本首行）</th><th>测试</th></tr></thead><tbody>')
    by_wo = ss["sim_by_wo"]
    for s in d["sims"]:
        b = by_wo.get(s["wo"])
        t = f"{b['passed']}/{b['total']}" if b else ("有测试，未运行" if s["has_test"] else "无测试")
        parts.append(f"<tr><td>{esc(s['wo'])}</td><td><code>{esc(s['file'])}</code></td><td>{esc(s['summary'])}</td>"
                     f"<td>{esc(t)}</td></tr>")
    parts.append("</tbody></table></div>")
    # 报告
    parts.append('<h2 id="reports">报告</h2><ul>')
    for w in sc["per_wo"]:
        parts.append(f'<li><a href="reports/{esc(w["wo"])}.html">{esc(w["wo"])} {esc(w["title"])}</a> '
                     f'<span class="small muted">{esc(w["date"])} · {w["claims"]} 条论断 · {w["strategies"]} 条策略</span></li>')
    parts.append("</ul>")

    payload = {
        "claims": d["claims"],
        "levels": list(EVIDENCE_LEVELS),
        "levelNames": LEVEL_NAMES,
        "statusNames": STATUS_NAMES,
        "segmentNames": {str(s.get("id")): str(s.get("name") or "") for s in d["segments"]},
    }
    scripts = (f'<script type="application/json" id="claims-data">{json_for_script(payload)}</script>\n'
               f"<script>{JS}</script>\n")
    return page("社交平台算法研究 · 成果看板", "\n".join(parts), scripts)


def build_report_page(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    meta, _, body, _ = split_front_matter(text)
    meta = meta or {}
    rows = "".join(f"<tr><th>{esc(str(k))}</th><td>{esc(', '.join(map(str, v)) if isinstance(v, list) else str(v))}</td></tr>"
                   for k, v in meta.items())
    title = f"{meta.get('wo_id', path.stem)} {meta.get('title', '')}".strip()
    head = (f'<p><a href="../index.html">← 返回看板</a></p><h1>{esc(title)}</h1>'
            f'<div class="tablewrap"><table class="small">{rows}</table></div>')
    return page(title, head + '<div class="report">' + render_markdown(body) + "</div>")


def build(root: Path) -> list[Path]:
    root = root.resolve()
    sc_path = root / "docs" / "scorecard.json"
    if sc_path.is_file():
        sc = json.loads(sc_path.read_text(encoding="utf-8"))
    else:
        sc = score_research.score(root)
        score_research.write_outputs(sc, root)
    d = collect(root, sc)
    docs = root / "docs"
    (docs / "reports").mkdir(parents=True, exist_ok=True)
    written = []
    idx = docs / "index.html"
    idx.write_text(build_index(root, sc, d), encoding="utf-8")
    written.append(idx)
    for path in list_reports(root):
        out = docs / "reports" / f"{path.stem}.html"
        out.write_text(build_report_page(path), encoding="utf-8")
        written.append(out)
    for stem, name in DOC_PAGES:
        src = docs / f"{stem}.md"
        if src.is_file():
            out = docs / f"{stem}.html"
            out.write_text(build_doc_page(src, name), encoding="utf-8")
            written.append(out)
    nojekyll = docs / ".nojekyll"
    if not nojekyll.exists():
        nojekyll.write_text("", encoding="utf-8")
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=REPO_ROOT)
    args = ap.parse_args(argv)
    written = build(args.root)
    root = args.root.resolve()
    print(f"[build_dashboard] 写出 {len(written)} 个页面：" + "、".join(str(p.relative_to(root)) for p in written[:3])
          + ("…" if len(written) > 3 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
