"""build_dashboard.py 单测（WO-10A）：看板可干净生成、零外部资源、内嵌脚本语法正确且能跑（方案 H3）。"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import build_dashboard as bd
import score_research as sr

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

EXTERNAL_RE = re.compile(
    r"""(?:<script[^>]+src=|<link[^>]+href=|<img[^>]+src=|<iframe[^>]+src=|@import|url\(\s*['"]?)\s*['"]?(?:https?:)?//""",
    re.I,
)

DOM_STUB = r"""
const fs = require("fs");
const html = fs.readFileSync(process.argv[2], "utf8");
function mk(id) {
  const o = { id: id, value: "", textContent: "", children: [], listeners: {}, _html: "",
    appendChild(c) { this.children.push(c); return c; },
    addEventListener(t, f) { this.listeners[t] = f; } };
  Object.defineProperty(o, "innerHTML", { get() { return this._html; },
    set(v) { this._html = v; if (v === "") this.children = []; } });
  return o;
}
const nodes = {};
const m = html.match(/<script type="application\/json" id="claims-data">([\s\S]*?)<\/script>/);
global.document = {
  getElementById(id) {
    if (!nodes[id]) { nodes[id] = mk(id); if (id === "claims-data") nodes[id].textContent = m[1]; }
    return nodes[id];
  },
  createElement(tag) { return mk(tag); },
};
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x => x[1]);
scripts.forEach(s => eval(s));
const total = JSON.parse(m[1]).claims.length;
if (nodes["claims-body"].children.length !== total) throw new Error("初始渲染行数不对");
nodes["f-level"].value = "SPECULATION"; nodes["f-level"].listeners.change();
const spec = nodes["claims-body"].children.length;
nodes["f-kw"].value = "zzzz-no-such-word"; nodes["f-kw"].listeners.input();
if (nodes["claims-body"].children.length !== 0) throw new Error("关键词筛选无效");
nodes["f-reset"].listeners.click();
if (nodes["claims-body"].children.length !== total) throw new Error("清除筛选无效");
console.log(JSON.stringify({ total: total, spec: spec }));
"""


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    dst = tmp_path_factory.mktemp("dash") / "repo"
    for name in ("contracts", "reports", "sims", "sources", ".duet", "scripts"):
        shutil.copytree(ROOT / name, dst / name, ignore=shutil.ignore_patterns("__pycache__"))
    sc = sr.score(dst, sims=sr.parse_junit('<testsuite><testcase classname="sims.test_wo02_x" name="t"/></testsuite>'))
    sr.write_outputs(sc, dst)
    bd.build(dst)
    return dst


def test_pages_written(built):
    assert (built / "docs" / "index.html").is_file()
    assert (built / "docs" / ".nojekyll").is_file()
    for p in (built / "reports").glob("WO-*.md"):
        assert (built / "docs" / "reports" / f"{p.stem}.html").is_file()


def test_no_external_resources(built):
    for page in [built / "docs" / "index.html", *(built / "docs" / "reports").glob("*.html")]:
        text = page.read_text(encoding="utf-8")
        assert not EXTERNAL_RE.search(text), f"{page.name} 引用了外部资源"


def test_embedded_json_parses_and_has_all_claims(built):
    text = (built / "docs" / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<script type="application/json" id="claims-data">(.*?)</script>', text, re.S)
    data = json.loads(m.group(1))
    import yaml
    ledger = yaml.safe_load((built / "contracts" / "CLAIM_LEDGER.yaml").read_text(encoding="utf-8"))
    assert [c["id"] for c in data["claims"]] == [c["id"] for c in ledger["claims"]]
    seg_ids = {s["id"] for s in yaml.safe_load((built / "contracts" / "SEGMENT_ENUM.yaml").read_text(encoding="utf-8"))["segments"]}
    for c in data["claims"]:
        assert set(c["segments"]) <= seg_ids
        if c["wo"] in ("WO-01", "WO-02", "WO-03", "WO-04"):
            assert c["segments"] == [] or all(s in seg_ids for s in c["segments"])


def test_claim_links_point_to_existing_anchors(built):
    text = (built / "docs" / "index.html").read_text(encoding="utf-8")
    data = json.loads(re.search(r'id="claims-data">(.*?)</script>', text, re.S).group(1))
    pages = {}
    for c in data["claims"]:
        if not c["href"]:
            continue
        f, anchor = c["href"].split("#")
        pages.setdefault(f, (built / "docs" / f).read_text(encoding="utf-8"))
        assert f'id="{anchor}"' in pages[f], c["href"]


def test_actions_are_quoted_from_reports(built):
    sc = json.loads((built / "docs" / "scorecard.json").read_text(encoding="utf-8"))
    assert sc["latest_actions"]
    for a in sc["latest_actions"]:
        src = (built / "reports" / f"{a['wo']}.md").read_text(encoding="utf-8")
        assert a["headline"] in src
        assert not a["practice"] or a["practice"] in src


def test_markdown_escapes_html():
    out = bd.render_markdown("- 文本 <script>alert(1)</script> **粗**\n\n| a | b |\n| --- | --- |\n| <b> | x |\n")
    assert "<script>" not in out and "&lt;script&gt;" in out and "<strong>粗</strong>" in out
    assert "<table>" in out and "&lt;b&gt;" in out


@pytest.mark.skipif(NODE is None, reason="没有 node，跳过 JS 检查（CI 的 ubuntu-latest 自带 node）")
def test_inline_js_syntax_and_runtime(built, tmp_path):
    text = (built / "docs" / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r"<script>(.*?)</script>", text, re.S)
    assert scripts
    for i, s in enumerate(scripts):
        f = tmp_path / f"s{i}.js"
        f.write_text(s, encoding="utf-8")
        r = subprocess.run([NODE, "--check", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    stub = tmp_path / "stub.js"
    stub.write_text(DOM_STUB, encoding="utf-8")
    r = subprocess.run([NODE, str(stub), str(built / "docs" / "index.html")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    res = json.loads(r.stdout.strip().splitlines()[-1])
    assert res["total"] > 0 and 0 < res["spec"] < res["total"]


def test_committed_dashboard_is_fresh():
    """提交的 docs/index.html 与当前仓库重新生成的结果一致（看板随每轮 PR 刷新）。"""
    committed = ROOT / "docs" / "index.html"
    assert committed.is_file(), "缺少 docs/index.html，请运行 python scripts/build_dashboard.py"
    sc = json.loads((ROOT / "docs" / "scorecard.json").read_text(encoding="utf-8"))
    fresh = bd.build_index(ROOT, sc, bd.collect(ROOT, sc))
    assert committed.read_text(encoding="utf-8") == fresh, "docs/index.html 已过期，请重跑 scripts/build_dashboard.py"


def test_committed_doc_pages_are_fresh():
    """WO-16：结项速查文档的 HTML 与 Markdown 原文同步，首页顶部有手册的置顶入口。"""
    for stem, name in bd.DOC_PAGES:
        src = ROOT / "docs" / f"{stem}.md"
        assert src.is_file(), f"缺少 docs/{stem}.md"
        out = ROOT / "docs" / f"{stem}.html"
        assert out.read_text(encoding="utf-8") == bd.build_doc_page(src, name), \
            f"docs/{stem}.html 已过期，请重跑 scripts/build_dashboard.py"
        assert not EXTERNAL_RE.search(out.read_text(encoding="utf-8"))
    index = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    assert index.index('id="pinned"') < index.index("<h1>")
    assert 'href="one_page_playbook.html"' in index
