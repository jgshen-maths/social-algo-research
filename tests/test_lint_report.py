import lint_report

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def errs(repo):
    e, _ = lint_report.run(repo)
    return e


def assert_err(repo, needle):
    e = errs(repo)
    assert any(needle in x for x in e), f"期望报错含 {needle!r}，实际：{e}"


def test_good_reports_pass(repo):
    assert errs(repo) == []


def test_real_repo_passes_with_no_reports():
    e, w = lint_report.run(ROOT)
    assert e == []


def test_missing_section(repo, replace):
    replace(repo / "reports/WO-06.md", "## 2. TikTok 与 Instagram 差异对比表", "### 平台差异")
    assert_err(repo, "二级章节必须依次为")


def test_renamed_section(repo, replace):
    replace(repo / "reports/WO-06.md", "## 1. 核心机制与模型拆解", "## 1. 机制")
    assert_err(repo, "缺少 ['核心机制与模型拆解']")


def test_missing_table(repo, replace):
    replace(repo / "reports/WO-06.md", "| --- | --- | --- |\n", "")
    assert_err(repo, "必须包含 Markdown 表格")


def test_missing_evidence_level(repo, replace):
    replace(repo / "reports/WO-06.md", "[C-WO06-01][PAPER]", "[C-WO06-01]")
    assert_err(repo, "缺少证据等级")


def test_illegal_evidence_level(repo, replace):
    replace(repo / "reports/WO-06.md", "[C-WO06-01][PAPER]", "[C-WO06-01][BLOG]")
    assert_err(repo, "非法")


def test_orphan_evidence_tag(repo, replace):
    replace(repo / "reports/WO-06.md", "本文件是门禁自检", "[CASE] 本文件是门禁自检")
    assert_err(repo, "没有论断编号")


def test_speculation_over_30_percent(repo, replace):
    p = repo / "reports/WO-06.md"
    replace(p, "[C-WO06-03][CASE]", "[C-WO06-03][SPECULATION]")
    assert_err(repo, "SPECULATION 占比 2/5=40%")


def test_too_few_claims(repo, replace):
    replace(repo / "reports/WO-06.md", "- [C-WO06-05][SPECULATION] 夹具论断五：SEG-B 的排斥雷区可能与话题标签重合\n", "")
    assert_err(repo, "至少需要 5 条")


def test_no_failure_condition(repo, replace):
    replace(repo / "reports/WO-06.md", "  - 失效条件：若样本量不足 2000 次曝光或平台改版完播权重，则本策略不成立\n", "")
    assert_err(repo, "缺少反向失效条件")


def test_no_verification_metric(repo, replace):
    replace(repo / "reports/WO-06.md", "验证指标：", "观察：")
    assert_err(repo, "缺少可验证指标")


def test_no_strategy(repo, replace):
    replace(repo / "reports/WO-06.md", "- [S-01] ", "- ")
    assert_err(repo, "至少需要 1 条编号策略")


def test_banned_phrase(repo, replace):
    replace(repo / "reports/WO-06.md", "夹具论断三：", "夹具论断三：这就是流量密码，")
    assert_err(repo, "命中空话词库「流量密码」")


def test_banned_phrase_in_title(repo, replace):
    replace(repo / "reports/WO-06.md", "title: 分众注意力", "title: 坚持日更与分众注意力")
    assert_err(repo, "命中空话词库「坚持日更」")


def test_missing_front_matter(repo):
    p = repo / "reports/WO-06.md"
    text = p.read_text(encoding="utf-8")
    p.write_text(text.split("---\n", 2)[2], encoding="utf-8")
    assert_err(repo, "缺少 YAML 元数据")


def test_missing_meta_field(repo, replace):
    replace(repo / "reports/WO-06.md", "date: 2026-12-13\n", "")
    assert_err(repo, "元数据缺少字段 date")


def test_wrong_stage(repo, replace):
    replace(repo / "reports/WO-06.md", "stage: stage-2", "stage: stage-1")
    assert_err(repo, "应为 stage-2")


def test_platforms_must_cover_both(repo, replace):
    replace(repo / "reports/WO-06.md", "platforms: [TikTok, Instagram]", "platforms: [TikTok]")
    assert_err(repo, "同时包含 TikTok 与 Instagram")


def test_sim_required_for_wo02(repo, replace):
    replace(repo / "reports/WO-02.md", "sims: [sims/wo02_fixture.py]", "sims: []")
    assert_err(repo, "WO-02 涉及机制推演")


def test_sim_needs_test_file(repo):
    (repo / "sims/test_wo02_fixture.py").unlink()
    assert_err(repo, "缺少 pytest 测试")


def test_sim_file_must_exist(repo):
    (repo / "sims/wo02_fixture.py").unlink()
    assert_err(repo, "不存在")
