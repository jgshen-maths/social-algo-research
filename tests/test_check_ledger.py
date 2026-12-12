import check_ledger

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def errs(repo):
    e, _ = check_ledger.run(repo)
    return e


def assert_err(repo, needle):
    e = errs(repo)
    assert any(needle in x for x in e), f"期望报错含 {needle!r}，实际：{e}"


def test_good_reports_pass(repo):
    assert errs(repo) == []


def test_real_repo_contracts_valid():
    e, _ = check_ledger.run(ROOT)
    assert e == []


def test_unlocked_segment_id_in_report(repo, replace):
    replace(repo / "reports/WO-06.md", "| SEG-B | 对评论区互动敏感 |", "| SEG-UNKNOWN | 对评论区互动敏感 |")
    assert_err(repo, "未在 SEGMENT_ENUM.yaml 锁定的人群 ID SEG-UNKNOWN")


def test_unlocked_segment_in_meta(repo, replace):
    replace(repo / "reports/WO-06.md", "segments: [SEG-A, SEG-B]", "segments: [SEG-A, SEG-Z]")
    assert_err(repo, "SEG-Z")


def test_enum_not_locked_after_wo05(repo, replace):
    replace(repo / "contracts/SEGMENT_ENUM.yaml", "locked: true", "locked: false")
    assert_err(repo, "尚未锁定")


def test_locked_enum_needs_six(repo, replace):
    replace(repo / "contracts/SEGMENT_ENUM.yaml", "  - {id: SEG-F, name: 夹具人群F, definition: 测试口径F}\n", "")
    assert_err(repo, "应为 6")


def test_section3_must_reference_segment(repo, replace):
    p = repo / "reports/WO-06.md"
    replace(p, "| SEG-A | 对长视频完播率低 |", "| 甲 | 对长视频完播率低 |")
    replace(p, "| SEG-B | 对评论区互动敏感 |", "| 乙 | 对评论区互动敏感 |")
    replace(p, "夹具论断四：SEG-A 的负反馈阈值低于 SEG-B", "夹具论断四：甲的负反馈阈值低于乙")
    replace(p, "夹具论断五：SEG-B", "夹具论断五：乙")
    assert_err(repo, "至少要引用 1 个已锁定人群 ID")


def test_conflict_without_ruling(repo, replace):
    p = repo / "contracts/CLAIM_LEDGER.yaml"
    text = p.read_text(encoding="utf-8")
    p.write_text(text.split("conflicts:\n  - id: X-001")[0] + "conflicts: []\n", encoding="utf-8")
    assert_err(repo, "必须在 CLAIM_LEDGER.yaml conflicts 写入显式裁决条目")


def test_conflict_ruling_empty(repo, replace):
    replace(repo / "contracts/CLAIM_LEDGER.yaml",
            "ruling: 夹具裁决：新样本覆盖 2026 年版本，旧论断限定为 2022 年前适用", "ruling: \"\"")
    assert_err(repo, "缺少 ruling")


def test_report_conflict_with_unknown_claim(repo, replace):
    replace(repo / "reports/WO-06.md", "{conflicts: C-WO02-01}", "{conflicts: C-WO03-09}")
    assert_err(repo, "声明冲突的 C-WO03-09 不在账本中")


def test_claim_not_in_ledger(repo, replace):
    replace(repo / "contracts/CLAIM_LEDGER.yaml",
            "  - {id: C-WO06-05, wo: WO-06, statement: 夹具推测, evidence: SPECULATION, status: active}\n", "")
    assert_err(repo, "C-WO06-05 未增量登记")


def test_evidence_mismatch_with_ledger(repo, replace):
    replace(repo / "contracts/CLAIM_LEDGER.yaml",
            "{id: C-WO06-03, wo: WO-06, statement: 夹具论断, evidence: CASE",
            "{id: C-WO06-03, wo: WO-06, statement: 夹具论断, evidence: PAPER")
    assert_err(repo, "账本中为 PAPER")


def test_duplicate_ledger_id(repo, replace):
    p = repo / "contracts/CLAIM_LEDGER.yaml"
    replace(p, "conflicts:\n", "")
    text = p.read_text(encoding="utf-8").replace("claims:\n",
        "claims:\n  - {id: C-WO06-01, wo: WO-06, statement: 重复, evidence: PAPER, status: active}\n", 1)
    p.write_text(text.replace("  - id: X-001", "conflicts:\n  - id: X-001"), encoding="utf-8")
    assert_err(repo, "重复")
