"""verify_citations.py --online（在线验真报告模式，WO-10A）单测：网络全部用桩，不依赖外网。"""
import json
import socket
import urllib.error

import pytest
import verify_citations as vc

ARXIV_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><id>http://arxiv.org/abs/2209.07663v2</id>
    <title>Monolith: Real Time Recommendation System With
      Collisionless Embedding Table</title></entry>
  <entry><id>http://arxiv.org/abs/2403.12410v1</id><title>Something Completely Different</title></entry>
</feed>"""

SOURCES = """sources:
  - key: arx_ok
    type: PAPER
    url: https://arxiv.org/abs/2209.07663
    title: "Monolith: Real Time Recommendation System With Collisionless Embedding Table"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
  - key: arx_missing
    type: PAPER
    url: https://arxiv.org/pdf/2201.12271v3
    title: "A Paper That Does Not Exist"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
  - key: arx_mismatch
    type: PAPER
    url: https://ar5iv.labs.arxiv.org/html/2403.12410
    title: "Registered Title About Recommendation Audits"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
  - key: doi_ok
    type: PAPER
    url: https://www.aeaweb.org/doi/10.1257/aer.20200295
    title: "The Welfare Effects of Social Media"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
  - key: doi_dead
    type: PAPER
    url: https://pubsonline.informs.org/doi/10.1287/fake.0000
    title: "Fake"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
  - key: head_ok
    type: PLATFORM_DOC
    url: https://example.org/ok
    title: "Ok"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
  - key: head_404
    type: CASE
    url: https://example.org/gone
    title: "Gone"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
  - key: head_403
    type: CASE
    url: https://example.org/blocked
    title: "Blocked"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
  - key: head_dns
    type: CASE
    url: https://no-such-host.invalid/x
    title: "Dns"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
  - key: head_home
    type: CASE
    url: https://example.org/moved
    title: "Moved"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
  - key: head_timeout
    type: CASE
    url: https://example.org/slow
    title: "Slow"
    accessed: 2026-12-01
    excerpt: "a placeholder excerpt long enough for the offline rule"
"""


def make_http(arxiv_status=200):
    calls = []

    def http(method, url, timeout=20.0):
        calls.append((method, url))
        if url.startswith(vc.ARXIV_API):
            if arxiv_status is None:
                raise vc.OnlineError("network", "超时")
            return arxiv_status, ARXIV_FEED
        if url.startswith(vc.CROSSREF_API):
            if "aer.20200295" in url:
                return 200, json.dumps({"message": {"title": ["The Welfare Effects of Social Media"]}})
            return 404, ""
        if url.endswith("/ok") or url.startswith("https://example.org/paper-a") \
                or url.startswith("https://example.org/doc-b") or url.startswith("https://example.org/case-c"):
            return 200, ""
        if url.endswith("/gone"):
            return 404, ""
        if url.endswith("/moved"):
            return 200, "", "https://www.example.org/"
        if url.endswith("/blocked"):
            return 403, ""
        if "no-such-host" in url:
            raise vc.OnlineError("dns", "域名解析失败")
        if url.endswith("/slow"):
            raise vc.OnlineError("network", "超时")
        raise AssertionError(f"意外请求 {url}")

    http.calls = calls
    return http


@pytest.fixture
def online_repo(repo):
    (repo / "sources" / "WO-99.yaml").write_text(SOURCES, encoding="utf-8")
    return repo


def by_key(report):
    return {r["key"]: r for r in report["results"]}


def test_classification(online_repo):
    rep = vc.online_audit(online_repo, http=make_http(), workers=2)
    r = by_key(rep)
    assert r["arx_ok"]["status"] == vc.VERIFIED and r["arx_ok"]["title_checked"]
    assert r["arx_missing"]["status"] == vc.DEAD
    assert r["arx_mismatch"]["status"] == vc.DEAD and "标题" in r["arx_mismatch"]["reason"]
    assert r["doi_ok"]["status"] == vc.VERIFIED and r["doi_ok"]["method"] == "crossref"
    assert r["doi_dead"]["status"] == vc.DEAD
    assert r["head_ok"]["status"] == vc.VERIFIED and r["head_ok"]["title_checked"] is False
    assert r["head_404"]["status"] == vc.DEAD
    assert r["head_403"]["status"] == vc.SKIPPED  # 站点拒绝机器访问 ≠ 文献不存在
    assert r["head_dns"]["status"] == vc.DEAD
    assert r["head_timeout"]["status"] == vc.SKIPPED
    assert r["head_home"]["status"] == vc.DEAD and "首页" in r["head_home"]["reason"]


def test_existence_rate_and_coverage(online_repo):
    rep = vc.online_audit(online_repo, http=make_http(), workers=2)
    s = rep["summary"]["by_wo"]["WO-99"]
    assert (s["verified"], s["dead_or_mismatch"], s["skipped"]) == (3, 6, 2)
    assert s["existence_rate"] == round(3 / 9, 4)
    assert s["decidable_coverage"] == round(9 / 11, 4)
    total = rep["summary"]
    assert total["total"] == total["verified"] + total["dead_or_mismatch"] + total["skipped"]


def test_arxiv_is_batched_and_403_falls_back_to_get(online_repo):
    http = make_http()
    vc.online_audit(online_repo, http=http, workers=1)
    arxiv_calls = [u for _, u in http.calls if u.startswith(vc.ARXIV_API)]
    assert len(arxiv_calls) == 1
    blocked = [m for m, u in http.calls if u.endswith("/blocked")]
    assert blocked == ["HEAD", "GET"]


def test_arxiv_outage_is_skipped_not_dead(online_repo):
    rep = vc.online_audit(online_repo, http=make_http(arxiv_status=None), workers=2)
    r = by_key(rep)
    for k in ("arx_ok", "arx_missing", "arx_mismatch"):
        assert r[k]["status"] == vc.SKIPPED


def test_id_extraction():
    assert vc.arxiv_id("https://arxiv.org/abs/2209.07663v2") == "2209.07663"
    assert vc.arxiv_id("https://www.arxiv.org/pdf/0803.2189") == "0803.2189"
    assert vc.arxiv_id("https://ar5iv.labs.arxiv.org/html/2403.12410") == "2403.12410"
    assert vc.arxiv_id("https://example.org/abs/2209.07663") is None
    assert vc.doi_of({"url": "https://link.springer.com/article/10.1007/s11747-024-01052-7"}) == "10.1007/s11747-024-01052-7"
    assert vc.doi_of({"url": "https://example.org/x", "doi": "10.1145/3184558.3186904"}) == "10.1145/3184558.3186904"
    assert vc.doi_of({"url": "https://example.org/x"}) is None


def test_http_request_maps_dns_failure(monkeypatch):
    def boom(req, timeout):
        raise urllib.error.URLError(socket.gaierror(-2, "Name or service not known"))
    monkeypatch.setattr(vc.urllib.request, "urlopen", boom)
    with pytest.raises(vc.OnlineError) as ei:
        vc.http_request("HEAD", "https://no-such-host.invalid/")
    assert ei.value.kind == "dns"


def test_markdown_and_step_summary(online_repo, tmp_path, monkeypatch):
    step = tmp_path / "step.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(step))
    rep = vc.online_audit(online_repo, http=make_http(), workers=2)
    md = vc.write_online_outputs(rep, tmp_path / "o.json", tmp_path / "o.md")
    for word in ("VERIFIED", "DEAD_OR_MISMATCH", "SKIPPED", "真实存在率", "可判定覆盖率", "head_404"):
        assert word in md
    assert step.read_text(encoding="utf-8").strip() == md.strip()
    assert json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))["summary"]["total"] == rep["summary"]["total"]


def test_online_flag_never_changes_exit_code(online_repo, monkeypatch, tmp_path, replace):
    """--online 只写报告：离线通过时在线全死也返回 0；离线不通过时仍返回 1（不放水）。"""
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(vc, "http_request", lambda m, u, timeout=20.0: (404, ""))
    args = ["--root", str(online_repo), "--online", "--online-json", str(tmp_path / "a.json")]
    assert vc.main(args) == 0
    rep = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert rep["summary"]["verified"] == 0
    replace(online_repo / "sources/WO-06.yaml", "    url: https://example.org/doc-b\n", "")
    assert vc.main(args) == 1


def test_offline_default_unchanged():
    assert vc.DEFAULT_MODE == "offline"
