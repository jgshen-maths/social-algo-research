import verify_citations as vc

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def errs(repo, **kw):
    e, _ = vc.run(repo, **kw)
    return e


def assert_err(repo, needle, **kw):
    e = errs(repo, **kw)
    assert any(needle in x for x in e), f"期望报错含 {needle!r}，实际：{e}"


def test_default_mode_is_offline():
    assert vc.DEFAULT_MODE == "offline"


def test_good_reports_pass_offline(repo):
    assert errs(repo) == []


def test_real_repo_passes_with_no_reports():
    e, _ = vc.run(ROOT)
    assert e == []


def test_missing_excerpt_is_red(repo, replace):
    replace(repo / "sources/WO-06.yaml",
            'excerpt: "Tapping Not Interested reduces similar recommendations going forward."', "excerpt: \"\"")
    assert_err(repo, "缺少 原文关键句摘录 excerpt")


def test_excerpt_too_short(repo, replace):
    replace(repo / "sources/WO-06.yaml",
            '"Tapping Not Interested reduces similar recommendations going forward."', '"short"')
    assert_err(repo, "摘录过短")


def test_missing_url(repo, replace):
    replace(repo / "sources/WO-06.yaml", "    url: https://example.org/doc-b\n", "")
    assert_err(repo, "缺少 url")


def test_bad_url(repo, replace):
    replace(repo / "sources/WO-06.yaml", "https://example.org/doc-b", "example.org/doc-b")
    assert_err(repo, "不是合法 http/https 地址")


def test_missing_access_date(repo, replace):
    replace(repo / "sources/WO-06.yaml", "    accessed: 2026-12-01\n", "", 1)
    assert_err(repo, "缺少 accessed")


def test_future_access_date(repo, replace):
    replace(repo / "sources/WO-06.yaml", "accessed: 2026-12-01", "accessed: 2999-01-01", 1)
    assert_err(repo, "不合理")


def test_unregistered_citation(repo, replace):
    replace(repo / "reports/WO-06.md", "[@fix_case_c]", "[@ghost_source]", 1)
    assert_err(repo, "[@ghost_source] 未在 sources/WO-06.yaml 登记")


def test_missing_sources_file(repo):
    (repo / "sources/WO-06.yaml").unlink()
    assert_err(repo, "缺少引用登记文件")


def test_evidence_claim_without_citation(repo, replace):
    replace(repo / "reports/WO-06.md", "随视频时长递减 [@fix_paper_a]", "随视频时长递减")
    assert_err(repo, "没有挂任何 [@引用]")


def test_body_cite_not_listed_in_section5(repo, replace):
    replace(repo / "reports/WO-06.md", "- [@fix_case_c] 夹具案例 C\n", "")
    assert_err(repo, "未在第 5 章")


def test_online_mode_title_match_passes(repo):
    def fake(url):
        name = {"paper-a": "Fixture Paper A", "doc-b": "Fixture Doc B", "case-c": "Fixture Case C"}
        key = url.rsplit("/", 1)[1]
        return 200, f"<html><head><title>{name[key]} | Example</title></head></html>"

    assert errs(repo, mode="online", fetcher=fake) == []


def test_online_mode_non_200_fails(repo):
    assert_err(repo, "返回 HTTP 404", mode="online", fetcher=lambda url: (404, ""))


def test_online_mode_title_mismatch_fails(repo):
    page = "<html><title>Totally Unrelated Page About Cooking</title></html>"
    assert_err(repo, "标题与登记标题不匹配", mode="online", fetcher=lambda url: (200, page))
