#!/usr/bin/env python3
"""研究量化评分（WO-10A）：扫描仓库，输出 docs/scorecard.json 与 SCORECARD.md。

不是门禁：只读仓库、只写 docs/scorecard.json 与 SCORECARD.md，不改变任何门禁判定。
解析报告用 _common.parse_report（与 lint_report.py 同一套），引用离线核对用
verify_citations.entry_errors（与门禁 (b) 同一套规则），冲突裁决的判定与 check_ledger.py 一致。

五项指标：
  1. 进度：ROADMAP 中 [DONE] 工单数 / 全部工单数（含插单）；
  2. 证据等级占比：账本全部论断按等级计数；每份报告 SPECULATION 占比，超过 30% 标红；
  3. 引用合规率：离线核对率（字段合规条目 / 登记条目）、报告引用键已登记率；
     在线真实存在率只在提供 --online-json（verify_citations.py --online 的输出）时才有数；
  4. 策略仿真通过率：每张 WO 的策略数、策略覆盖（带验证指标与失效条件）、sims/ 测试通过率；
  5. 冲突裁决数：已裁决 / 未裁决。

用法：
  python scripts/score_research.py                     # 跑 sims/ 测试并写出两份结果
  python scripts/score_research.py --no-sims           # 不跑测试（仿真栏显示未运行）
  python scripts/score_research.py --online-json build/online_citation_audit.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    CITE_RE,
    CLAIM_ID_RE,
    EVIDENCE_LEVELS,
    REPO_ROOT,
    REQUIRED_SECTIONS,
    SEGMENT_TOKEN_RE,
    STRATEGY_LINE_RE,
    list_reports,
    load_yaml,
    parse_report,
)
import verify_citations  # noqa: E402

MAX_SPECULATION_RATIO = 0.30  # 与 SCOPE_CONTRACT.evidence_policy、lint_report.py 一致
ROADMAP_LINE_RE = re.compile(r"^-\s*\[(TODO|DOING|DONE|BLOCKED)\]\s+(WO-\d{2}[A-Z]?)\s+(.*)$")
ROADMAP_STAGE_RE = re.compile(r"^##\s+(.*)$")
SIM_TEST_RE = re.compile(r"test_wo(\d{2})_")
LEVEL_NAMES = {
    "PAPER": "论文",
    "PLATFORM_DOC": "平台官方文档",
    "CASE": "案例与报道",
    "SPECULATION": "推测",
}


def _ratio(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def _pct(x: float | None) -> str:
    return "未测" if x is None else f"{x * 100:.1f}%"


# ---------------------------------------------------------------------------
# 读取
# ---------------------------------------------------------------------------
def parse_roadmap(root: Path) -> list[dict]:
    path = root / ".duet" / "ROADMAP.md"
    if not path.is_file():
        return []
    out: list[dict] = []
    stage = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        h = ROADMAP_STAGE_RE.match(line)
        if h:
            stage = h.group(1).strip()
            continue
        m = ROADMAP_LINE_RE.match(line.strip())
        if m:
            out.append({"wo": m.group(2), "status": m.group(1), "title": m.group(3).strip(), "stage_heading": stage})
    return out


def parse_strategies(rep) -> list[dict]:
    """与 lint_report.py 第 4 步同样的分块方式：[S-nn] 行起，到下一条 [S-nn] 为止。"""
    s4 = dict(rep.sections).get(REQUIRED_SECTIONS[3]) or []
    blocks: list[dict] = []
    for _, text in s4:
        m = STRATEGY_LINE_RE.match(text)
        if m:
            head = text[m.end():].strip()
            blocks.append({"sid": m.group(1), "headline": head, "lines": [text]})
        elif blocks:
            blocks[-1]["lines"].append(text)
    out = []
    for b in blocks:
        joined = "\n".join(b["lines"])
        fields = {}
        for label in ("做法", "验证指标", "失效条件"):
            mm = re.search(rf"^\s*[-*+]\s*{label}\s*[:：]\s*(.+)$", joined, re.M)
            fields[label] = mm.group(1).strip() if mm else ""
        out.append({
            "sid": b["sid"],
            "headline": b["headline"],
            "practice": fields["做法"],
            "has_metric": bool(re.search(r"验证指标\s*[:：]\s*\S", joined)),
            "has_failure": bool(re.search(r"失效条件\s*[:：]\s*\S", joined)),
            "claim_refs": sorted(set(CLAIM_ID_RE.findall(joined)) | set(re.findall(r"C-WO\d{2}-\d{2,3}", joined))),
        })
    return out


def run_sim_tests(root: Path) -> dict:
    """运行 sims/ 下的 pytest，按 test_woXX_ 文件归属到工单。"""
    with tempfile.TemporaryDirectory() as td:
        xml_path = Path(td) / "sims.xml"
        cmd = [sys.executable, "-m", "pytest", "sims", "-q", "-o", "addopts=", "-p", "no:cacheprovider",
               f"--junitxml={xml_path}"]
        proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
        if not xml_path.is_file():
            return {"ran": False, "error": (proc.stdout + proc.stderr)[-2000:], "by_wo": {}}
        return parse_junit(xml_path.read_text(encoding="utf-8"))


def parse_junit(text: str) -> dict:
    tree = ET.fromstring(text)
    by_wo: dict[str, dict] = {}
    for tc in tree.iter("testcase"):
        where = f"{tc.get('classname', '')} {tc.get('file', '')}"
        m = SIM_TEST_RE.search(where)
        wo = f"WO-{m.group(1)}" if m else "其他"
        b = by_wo.setdefault(wo, {"total": 0, "passed": 0, "failed": 0, "skipped": 0})
        b["total"] += 1
        if tc.find("failure") is not None or tc.find("error") is not None:
            b["failed"] += 1
        elif tc.find("skipped") is not None:
            b["skipped"] += 1
        else:
            b["passed"] += 1
    return {"ran": True, "error": "", "by_wo": dict(sorted(by_wo.items()))}


def run_gates_snapshot(root: Path) -> dict:
    """调用三项确定性门禁的 run()，只记录是否通过与错误数（pytest 门禁见仿真栏与 CI）。"""
    import check_ledger
    import lint_report

    out = {}
    for name, fn in (("lint_report", lambda: lint_report.run(root)),
                     ("verify_citations", lambda: verify_citations.run(root)),
                     ("check_ledger", lambda: check_ledger.run(root))):
        try:
            errs, warns = fn()
            out[name] = {"pass": not errs, "errors": len(errs), "warnings": len(warns)}
        except Exception as exc:  # noqa: BLE001
            out[name] = {"pass": False, "errors": 1, "warnings": 0, "exception": str(exc)}
    return out


# ---------------------------------------------------------------------------
# 计算
# ---------------------------------------------------------------------------
def score(root: Path, sims: dict | None = None, online: dict | None = None, gates: dict | None = None) -> dict:
    root = root.resolve()
    roadmap = parse_roadmap(root)
    ledger = load_yaml(root / "contracts" / "CLAIM_LEDGER.yaml") or {}
    claims = [c for c in (ledger.get("claims") or []) if isinstance(c, dict)]
    conflicts = [x for x in (ledger.get("conflicts") or []) if isinstance(x, dict)]
    ledger_ids = {str(c.get("id")) for c in claims}

    # --- 1. 进度
    done = [r for r in roadmap if r["status"] == "DONE"]
    progress = {
        "done": len(done),
        "total": len(roadmap),
        "ratio": _ratio(len(done), len(roadmap)),
        "doing": [r["wo"] for r in roadmap if r["status"] == "DOING"],
        "blocked": [r["wo"] for r in roadmap if r["status"] == "BLOCKED"],
        "next_todo": next((r["wo"] for r in roadmap if r["status"] == "TODO"), None),
        "by_stage": [],
    }
    stages: dict[str, list[dict]] = {}
    for r in roadmap:
        stages.setdefault(r["stage_heading"], []).append(r)
    for name, rs in stages.items():
        progress["by_stage"].append({"stage": name, "done": sum(r["status"] == "DONE" for r in rs), "total": len(rs)})

    # --- 报告逐份
    per_wo: list[dict] = []
    report_claim_ids: set[str] = set()
    used_keys: dict[str, set[str]] = {}
    report_conflict_pairs: set[tuple[str, str]] = set()
    sims = sims or {"ran": False, "error": "未运行（--no-sims）", "by_wo": {}}
    for path in list_reports(root):
        rep = parse_report(path)
        if rep.wo_num is None:
            continue
        wo = f"WO-{rep.wo_num:02d}"
        lv = {k: 0 for k in EVIDENCE_LEVELS}
        for c in rep.claims:
            if c.level in lv:
                lv[c.level] += 1
            report_claim_ids.add(c.cid)
            for o in c.conflicts:
                report_conflict_pairs.add(tuple(sorted((c.cid, o))))
        n = len(rep.claims)
        strategies = parse_strategies(rep)
        keys: set[str] = set()
        for _, lines in rep.sections:
            for _, text in lines:
                keys.update(CITE_RE.findall(text))
        used_keys[wo] = keys
        st = sims["by_wo"].get(wo)
        meta = rep.meta or {}
        per_wo.append({
            "wo": wo,
            "title": str(meta.get("title") or ""),
            "stage": str(meta.get("stage") or ""),
            "date": str(meta.get("date") or ""),
            "claims": n,
            "levels": lv,
            "speculation_ratio": _ratio(lv["SPECULATION"], n),
            "speculation_flag": bool(n) and lv["SPECULATION"] / n > MAX_SPECULATION_RATIO + 1e-9,
            "strategies": len(strategies),
            "strategies_complete": sum(s["has_metric"] and s["has_failure"] for s in strategies),
            "strategies_with_claim_refs": sum(bool(s["claim_refs"]) for s in strategies),
            "strategy_coverage": _ratio(sum(s["has_metric"] and s["has_failure"] for s in strategies), len(strategies)),
            "sims_declared": [str(s) for s in (meta.get("sims") or [])] if isinstance(meta.get("sims"), list) else [],
            "sim_tests": st,
            "sim_pass_rate": _ratio(st["passed"], st["total"]) if st else None,
            "citations_used": len(keys),
        })

    # --- 2. 证据等级占比
    lv_all = {k: 0 for k in EVIDENCE_LEVELS}
    status_all: dict[str, int] = {}
    for c in claims:
        if c.get("evidence") in lv_all:
            lv_all[c["evidence"]] += 1
        s = str(c.get("status") or "active")
        status_all[s] = status_all.get(s, 0) + 1
    evidence = {
        "total_claims": len(claims),
        "counts": lv_all,
        "ratios": {k: _ratio(v, len(claims)) for k, v in lv_all.items()},
        "speculation_ratio": _ratio(lv_all["SPECULATION"], len(claims)),
        "speculation_limit": MAX_SPECULATION_RATIO,
        "speculation_flag": bool(claims) and lv_all["SPECULATION"] / len(claims) > MAX_SPECULATION_RATIO + 1e-9,
        "flagged_reports": [w["wo"] for w in per_wo if w["speculation_flag"]],
        "status_counts": dict(sorted(status_all.items())),
        "report_claims_total": len(report_claim_ids),
        "ledger_only": sorted(ledger_ids - report_claim_ids),
        "report_only": sorted(report_claim_ids - ledger_ids),
    }

    # --- 3. 引用合规率
    total_entries = 0
    compliant = 0
    registered: dict[str, set[str]] = {}
    problems: list[str] = []
    for spath in sorted((root / "sources").glob("WO-*.yaml")):
        wo = spath.stem
        try:
            items = (load_yaml(spath) or {}).get("sources") or []
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{spath.name} 无法解析：{exc}")
            continue
        registered[wo] = set()
        seen: set[str] = set()
        for i, it in enumerate(items):
            total_entries += 1
            if not isinstance(it, dict):
                problems.append(f"{spath.name} 第 {i + 1} 条不是映射")
                continue
            key = str(it.get("key") or f"#{i + 1}")
            e = verify_citations.entry_errors(it, key, f"sources/{spath.name}")
            if key in seen:
                e.append(f"sources/{spath.name}: 引用键 {key} 重复")
            seen.add(key)
            registered[wo].add(key)
            if e:
                problems += e
            else:
                compliant += 1
    used_total = sum(len(v) for v in used_keys.values())
    used_ok = sum(len(v & registered.get(wo, set())) for wo, v in used_keys.items())
    online_block = None
    if online:
        s = online.get("summary") or {}
        online_block = {
            "generated_at": online.get("generated_at"),
            "total": s.get("total"),
            "verified": s.get("verified"),
            "dead_or_mismatch": s.get("dead_or_mismatch"),
            "skipped": s.get("skipped"),
            "existence_rate": s.get("existence_rate"),
            "decidable_coverage": s.get("decidable_coverage"),
        }
    citations = {
        "entries": total_entries,
        "offline_compliant": compliant,
        "offline_compliance_rate": _ratio(compliant, total_entries),
        "keys_used": used_total,
        "keys_used_registered": used_ok,
        "keys_registered_rate": _ratio(used_ok, used_total),
        "problems": problems[:50],
        "online": online_block,
        "note": "离线核对率只说明登记字段（URL、标题、抓取日期、原文摘录）齐全合规，不等于文献真实存在；"
                "真实存在率由 GitHub Actions 的在线验真给出。",
    }

    # --- 4. 策略与仿真
    sim_total = sum(b["total"] for b in sims["by_wo"].values())
    sim_passed = sum(b["passed"] for b in sims["by_wo"].values())
    s_total = sum(w["strategies"] for w in per_wo)
    s_complete = sum(w["strategies_complete"] for w in per_wo)
    strategy_sim = {
        "strategies": s_total,
        "strategies_complete": s_complete,
        "strategy_coverage": _ratio(s_complete, s_total),
        "strategies_with_claim_refs": sum(w["strategies_with_claim_refs"] for w in per_wo),
        "sims_ran": sims["ran"],
        "sim_error": sims.get("error", ""),
        "sim_tests": sim_total,
        "sim_passed": sim_passed,
        "sim_pass_rate": _ratio(sim_passed, sim_total) if sims["ran"] else None,
        "sim_by_wo": sims["by_wo"],
        "reports_with_sims": [w["wo"] for w in per_wo if w["sims_declared"]],
    }

    # --- 5. 冲突裁决
    ruled_pairs: set[tuple[str, str]] = set()
    rulings = []
    for x in conflicts:
        members = [str(m) for m in (x.get("claims") or [])]
        resolved = bool(str(x.get("ruling") or "").strip()) and bool(str(x.get("outcome") or "").strip()) \
            and bool(re.match(r"^WO-\d{2}$", str(x.get("decided_in") or "")))
        if resolved:
            for a in members:
                for b in members:
                    if a < b:
                        ruled_pairs.add((a, b))
        rulings.append({"id": str(x.get("id") or ""), "claims": members, "decided_in": str(x.get("decided_in") or ""),
                        "resolved": resolved})
    declared_pairs = set(report_conflict_pairs)
    for c in claims:
        for o in c.get("conflicts_with") or []:
            declared_pairs.add(tuple(sorted((str(c.get("id")), str(o)))))
    unresolved_pairs = sorted(p for p in declared_pairs if p not in ruled_pairs)
    conflicts_block = {
        "total": len(conflicts),
        "resolved": sum(r["resolved"] for r in rulings),
        "unresolved_entries": sum(not r["resolved"] for r in rulings),
        "declared_pairs": len(declared_pairs),
        "unresolved_pairs": [list(p) for p in unresolved_pairs],
        "unresolved": sum(not r["resolved"] for r in rulings) + len(unresolved_pairs),
        "rulings": rulings,
    }

    # --- 最新阶段的可执行结论（只摘录已合并报告第 4 章原文）
    done_wos = {r["wo"] for r in done}
    done_reports = [w for w in per_wo if w["wo"] in done_wos]
    latest_stage = max((w["stage"] for w in done_reports), default="")
    actions = []
    for w in done_reports:
        if w["stage"] != latest_stage:
            continue
        rep = parse_report(root / "reports" / f"{w['wo']}.md")
        for s in parse_strategies(rep):
            actions.append({"wo": w["wo"], "sid": s["sid"], "headline": s["headline"], "practice": s["practice"]})

    return {
        "schema": 1,
        "generated_at": dt.date.today().isoformat(),
        "repo_head_note": "评分基于生成时工作区的文件；看板与评分随每轮 PR 重跑刷新。",
        "metrics": {
            "progress": progress,
            "evidence": evidence,
            "citations": citations,
            "strategy_sim": strategy_sim,
            "conflicts": conflicts_block,
        },
        "per_wo": per_wo,
        "latest_stage": latest_stage,
        "latest_actions": actions,
        "gates": gates or {},
        "roadmap": roadmap,
    }


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------
def scorecard_markdown(sc: dict) -> str:
    m = sc["metrics"]
    p, e, c, s, x = m["progress"], m["evidence"], m["citations"], m["strategy_sim"], m["conflicts"]
    on = c["online"]
    lines = [
        "# SCORECARD：研究量化评分卡",
        "",
        f"由 `scripts/score_research.py` 自动生成（{sc['generated_at']}），请勿手改；机器可读版本见 `docs/scorecard.json`，"
        "可视化看板见 `docs/index.html`。",
        "",
        "## 五项核心指标",
        "",
        "| 指标 | 数值 | 口径 |",
        "| --- | --- | --- |",
        f"| 1. 进度 | {p['done']}/{p['total']}（{_pct(p['ratio'])}） | ROADMAP 中 [DONE] 工单 / 全部工单（含插单）；下一张 {p['next_todo'] or '无'} |",
        f"| 2. 证据等级占比 | 推测类 {_pct(e['speculation_ratio'])}{'（超过 30%）' if e['speculation_flag'] else ''} | "
        f"账本 {e['total_claims']} 条论断：" + "，".join(f"{LEVEL_NAMES[k]} {e['counts'][k]}（{_pct(e['ratios'][k])}）" for k in EVIDENCE_LEVELS) + " |",
        f"| 3. 引用合规率 | 离线核对率 {_pct(c['offline_compliance_rate'])}；在线真实存在率 "
        f"{_pct(on['existence_rate']) if on else '未测'} | {c['offline_compliant']}/{c['entries']} 条登记字段合规；"
        f"报告引用键已登记 {c['keys_used_registered']}/{c['keys_used']}；离线核对率不等于真实存在率 |",
        f"| 4. 策略仿真通过率 | 仿真测试 {_pct(s['sim_pass_rate'])}（{s['sim_passed']}/{s['sim_tests']}）；策略覆盖 "
        f"{_pct(s['strategy_coverage'])} | {s['strategies']} 条策略中 {s['strategies_complete']} 条写了验证指标与失效条件；"
        "两项都是门禁强制项，100% 只说明格式与代码完整，不说明策略已在真实账号上验证，仿真参数均为示意值 |",
        f"| 5. 冲突裁决数 | 已裁决 {x['resolved']}，未裁决 {x['unresolved']} | 账本 conflicts 条目与声明的冲突对 |",
        "",
    ]
    if on:
        lines += [f"在线验真（{on['generated_at']}）：共 {on['total']} 条，VERIFIED {on['verified']}，"
                  f"DEAD_OR_MISMATCH {on['dead_or_mismatch']}，SKIPPED {on['skipped']}，可判定覆盖率 "
                  f"{_pct(on['decidable_coverage'])}。", ""]
    else:
        lines += ["在线真实存在率在本机没有测（沙盒出站被代理拒绝）；请看 GitHub Actions `online-citation-audit` "
                  "工作流的运行摘要与 artifact。", ""]
    lines += [
        "## 按工单",
        "",
        "| 工单 | 论断 | 论文 | 官方文档 | 案例 | 推测 | 推测占比 | 策略 | 策略覆盖 | 仿真测试 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for w in sc["per_wo"]:
        lv = w["levels"]
        st = w["sim_tests"]
        sim = f"{st['passed']}/{st['total']}" if st else "无"
        flag = "（超过 30%）" if w["speculation_flag"] else ""
        lines.append(f"| {w['wo']} | {w['claims']} | {lv['PAPER']} | {lv['PLATFORM_DOC']} | {lv['CASE']} | "
                     f"{lv['SPECULATION']} | {_pct(w['speculation_ratio'])}{flag} | {w['strategies']} | "
                     f"{_pct(w['strategy_coverage'])} | {sim} |")
    lines += ["", "## 冲突裁决", "", "| 编号 | 论断 | 裁决于 | 状态 |", "| --- | --- | --- | --- |"]
    for r in x["rulings"]:
        lines.append(f"| {r['id']} | {'、'.join(r['claims'])} | {r['decided_in']} | {'已裁决' if r['resolved'] else '未裁决'} |")
    if x["unresolved_pairs"]:
        lines += ["", "声明了冲突但没有裁决条目：" + "；".join("、".join(pq) for pq in x["unresolved_pairs"])]
    lines += ["", f"## 最新阶段（{sc['latest_stage']}）的可执行策略（摘自已合并报告第 4 章原文）", ""]
    for a in sc["latest_actions"]:
        lines.append(f"- {a['wo']} {a['sid']}：{a['headline']}")
    if sc.get("gates"):
        lines += ["", "## 生成时的门禁快照", ""]
        for k, v in sc["gates"].items():
            lines.append(f"- {k}：{'PASS' if v['pass'] else 'FAIL'}（错误 {v['errors']}，警告 {v['warnings']}）")
    lines.append("")
    return "\n".join(lines)


def write_outputs(sc: dict, root: Path) -> tuple[Path, Path]:
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    jp = docs / "scorecard.json"
    jp.write_text(json.dumps(sc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    mp = root / "SCORECARD.md"
    mp.write_text(scorecard_markdown(sc), encoding="utf-8")
    return jp, mp


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=REPO_ROOT)
    ap.add_argument("--no-sims", action="store_true", help="不运行 sims/ 测试")
    ap.add_argument("--no-gates", action="store_true", help="不记录门禁快照")
    ap.add_argument("--online-json", type=Path, default=None, help="verify_citations.py --online 的 JSON 输出")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    sims = None if args.no_sims else run_sim_tests(root)
    online = None
    if args.online_json and args.online_json.is_file():
        online = json.loads(args.online_json.read_text(encoding="utf-8"))
    gates = None if args.no_gates else run_gates_snapshot(root)
    sc = score(root, sims=sims, online=online, gates=gates)
    jp, mp = write_outputs(sc, root)
    m = sc["metrics"]
    print(f"[score_research] 进度 {m['progress']['done']}/{m['progress']['total']}，"
          f"论断 {m['evidence']['total_claims']}（推测 {_pct(m['evidence']['speculation_ratio'])}），"
          f"离线核对率 {_pct(m['citations']['offline_compliance_rate'])}，"
          f"仿真通过率 {_pct(m['strategy_sim']['sim_pass_rate'])}，"
          f"冲突已裁决 {m['conflicts']['resolved']} / 未裁决 {m['conflicts']['unresolved']}")
    print(f"[score_research] 写出 {jp.relative_to(root)} 与 {mp.relative_to(root)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
