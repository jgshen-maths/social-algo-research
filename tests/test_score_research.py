"""score_research.py 单测（WO-10A）：口径正确，且与 lint / check_ledger 门禁一致（方案 H1）。"""
import json
from pathlib import Path

import check_ledger
import lint_report
import score_research as sr
from _common import list_reports, parse_report

ROOT = Path(__file__).resolve().parent.parent

ROADMAP = """# ROADMAP

## 阶段 1：夹具

- [DONE] WO-02 夹具工单二 · 需仿真

## 阶段 2：夹具

- [DONE] WO-06 夹具工单六
- [DOING] WO-06A 夹具插单
- [TODO] WO-07 夹具工单七
"""

JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="4">
<testcase classname="sims.test_wo02_fixture" name="test_a" file="sims/test_wo02_fixture.py"/>
<testcase classname="sims.test_wo02_fixture" name="test_b"><failure message="x"/></testcase>
<testcase classname="sims.test_wo06_x" name="test_c"><skipped/></testcase>
<testcase classname="sims.test_wo06_x" name="test_d"/>
</testsuite></testsuites>
"""


def _repo(repo: Path) -> Path:
    (repo / ".duet").mkdir(exist_ok=True)
    (repo / ".duet" / "ROADMAP.md").write_text(ROADMAP, encoding="utf-8")
    return repo


def test_fixture_scores(repo):
    sc = sr.score(_repo(repo), sims=sr.parse_junit(JUNIT))
    m = sc["metrics"]
    assert m["progress"]["done"] == 2 and m["progress"]["total"] == 4
    assert m["progress"]["doing"] == ["WO-06A"] and m["progress"]["next_todo"] == "WO-07"
    e = m["evidence"]
    assert e["total_claims"] == 10
    assert e["counts"] == {"PAPER": 4, "PLATFORM_DOC": 2, "CASE": 2, "SPECULATION": 2}
    assert e["speculation_ratio"] == 0.2 and not e["speculation_flag"] and e["flagged_reports"] == []
    assert e["status_counts"] == {"active": 9, "contested": 1}
    assert e["ledger_only"] == [] and e["report_only"] == []
    c = m["citations"]
    assert c["entries"] == 6 and c["offline_compliance_rate"] == 1.0 and c["online"] is None
    s = m["strategy_sim"]
    assert s["sim_tests"] == 4 and s["sim_passed"] == 2 and s["sim_pass_rate"] == 0.5
    assert s["strategy_coverage"] == 1.0
    x = m["conflicts"]
    assert x["total"] == 1 and x["resolved"] == 1 and x["unresolved"] == 0


def test_speculation_over_limit_is_flagged(repo, replace):
    replace(repo / "reports/WO-06.md", "[C-WO06-03][CASE]", "[C-WO06-03][SPECULATION]")
    sc = sr.score(_repo(repo))
    w = {r["wo"]: r for r in sc["per_wo"]}["WO-06"]
    assert w["speculation_ratio"] == 0.4 and w["speculation_flag"]
    assert sc["metrics"]["evidence"]["flagged_reports"] == ["WO-06"]
    # 与 lint 门禁同一判定：lint 也报超过上限
    errs, _ = lint_report.run(repo)
    assert any("SPECULATION 占比" in e for e in errs)


def test_unruled_conflict_counts_as_unresolved(repo, replace):
    replace(repo / "contracts/CLAIM_LEDGER.yaml", "    ruling: 夹具裁决：新样本覆盖 2026 年版本，旧论断限定为 2022 年前适用\n", "")
    sc = sr.score(_repo(repo))
    x = sc["metrics"]["conflicts"]
    assert x["resolved"] == 0 and x["unresolved"] >= 1
    assert ["C-WO02-01", "C-WO06-04"] in x["unresolved_pairs"]
    errs, _ = check_ledger.run(repo)
    assert errs  # 门禁同样不通过


def test_bad_source_entry_lowers_offline_rate(repo, replace):
    replace(repo / "sources/WO-06.yaml", "    url: https://example.org/doc-b\n", "")
    c = sr.score(_repo(repo))["metrics"]["citations"]
    assert c["offline_compliant"] == c["entries"] - 1
    assert any("缺少 url" in p for p in c["problems"])


def test_online_summary_is_read(repo):
    online = {"generated_at": "2026-12-19T00:00:00Z",
              "summary": {"total": 6, "verified": 4, "dead_or_mismatch": 1, "skipped": 1,
                          "existence_rate": 0.8, "decidable_coverage": 0.8333}}
    c = sr.score(_repo(repo), online=online)["metrics"]["citations"]
    assert c["online"]["existence_rate"] == 0.8


def test_latest_actions_are_verbatim(repo):
    sc = sr.score(_repo(repo))
    assert sc["latest_stage"] == "stage-2"
    text = (repo / "reports/WO-06.md").read_text(encoding="utf-8")
    assert sc["latest_actions"] and all(a["wo"] == "WO-06" for a in sc["latest_actions"])
    for a in sc["latest_actions"]:
        assert a["headline"] in text


def test_write_outputs(repo):
    sc = sr.score(_repo(repo), gates=sr.run_gates_snapshot(repo))
    jp, mp = sr.write_outputs(sc, repo)
    assert json.loads(jp.read_text(encoding="utf-8"))["metrics"]["progress"]["done"] == 2
    md = mp.read_text(encoding="utf-8")
    for label in ("1. 进度", "2. 证据等级占比", "3. 引用合规率", "4. 策略仿真通过率", "5. 冲突裁决数"):
        assert label in md
    assert all(v["pass"] for v in sc["gates"].values())


def test_parse_junit_groups_by_wo():
    r = sr.parse_junit(JUNIT)
    assert r["by_wo"]["WO-02"] == {"total": 2, "passed": 1, "failed": 1, "skipped": 0}
    assert r["by_wo"]["WO-06"] == {"total": 2, "passed": 1, "failed": 0, "skipped": 1}


def test_real_repo_consistent_with_gates():
    """H1：真实仓库上，评分口径与 lint / check_ledger 门禁一致。"""
    sc = sr.score(ROOT)
    per = {w["wo"]: w for w in sc["per_wo"]}
    reports = list_reports(ROOT)
    assert set(per) == {p.stem for p in reports}
    for p in reports:
        rep = parse_report(p)
        n = len(rep.claims)
        spec = sum(c.level == "SPECULATION" for c in rep.claims)
        w = per[p.stem]
        assert w["claims"] == n
        assert w["levels"]["SPECULATION"] == spec
        assert w["speculation_flag"] == (spec / n > lint_report.MAX_SPECULATION_RATIO + 1e-9)
    e = sc["metrics"]["evidence"]
    assert e["ledger_only"] == [] and e["report_only"] == []
    assert e["total_claims"] == sum(w["claims"] for w in sc["per_wo"])
    lint_errs, _ = lint_report.run(ROOT)
    assert (e["flagged_reports"] == []) == (not any("SPECULATION 占比" in x for x in lint_errs))
    ledger_errs, _ = check_ledger.run(ROOT)
    assert (sc["metrics"]["conflicts"]["unresolved"] == 0) == (not ledger_errs)
    assert sc["metrics"]["citations"]["offline_compliance_rate"] == 1.0


def test_committed_scorecard_matches_repo():
    """提交的 docs/scorecard.json 与当前仓库内容一致（防止改了报告忘记重跑评分）。"""
    path = ROOT / "docs" / "scorecard.json"
    assert path.is_file(), "缺少 docs/scorecard.json，请运行 python scripts/score_research.py"
    committed = json.loads(path.read_text(encoding="utf-8"))
    fresh = sr.score(ROOT)
    for key in ("progress", "evidence", "citations", "conflicts"):
        a = dict(committed["metrics"][key])
        b = dict(fresh["metrics"][key])
        for k in ("online", "problems"):
            a.pop(k, None)
            b.pop(k, None)
        assert a == b, f"docs/scorecard.json 的 {key} 已过期，请重跑 scripts/score_research.py"
    assert [w["claims"] for w in committed["per_wo"]] == [w["claims"] for w in fresh["per_wo"]]
