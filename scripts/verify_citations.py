#!/usr/bin/env python3
"""门禁 (b)：引用可溯源检查。

默认模式 = offline（离线强校验）。依据：WO-00 在沙盒实测
`curl -I https://arxiv.org` 与 `curl -I https://doi.org` 均被出站代理拒绝
（HTTP 403 Forbidden, CONNECT tunnel failed），见 .duet/STATE.md。

offline（默认）：
  - 每份 reports/WO-xx.md 必须有 sources/WO-xx.yaml；
  - 报告中每个 [@key] 必须在 sources 中有条目，且条目含 url(http/https)、title、
    accessed（抓取日期 YYYY-MM-DD，不晚于今天）、excerpt（原文关键句摘录，>= 15 字符）；
    无摘录直接报红；
  - 证据等级为 PAPER / PLATFORM_DOC / CASE 的论断至少挂 1 条引用；
  - 第 5 章「可溯源文献与出处」必须列出正文用到的全部引用键。
online（--mode online 或环境变量 CITATION_MODE=online，仅在可出站环境使用）：
  - 在 offline 全部规则之上，逐条请求 URL，要求最终 HTTP 200 且页面 <title> 与登记标题匹配。
--online（WO-10A 新增，在线验真报告模式，非阻断）：
  - 先完整执行上面选定模式的检查，退出码只由这一步决定（在线结果不放宽、也不收紧门禁）；
  - 再对 sources/WO-*.yaml 的全部登记条目做公网核验：arXiv 链接走 arXiv API，含 DOI 的走
    CrossRef API，其余发 HTTP HEAD；每条给出 VERIFIED / DEAD_OR_MISMATCH / SKIPPED；
  - 真实存在率 = VERIFIED / (VERIFIED + DEAD_OR_MISMATCH)，另报可判定覆盖率；
  - 结果写入 --online-json 与 --summary（存在 GITHUB_STEP_SUMMARY 时同时追加写入）。
  只在 GitHub Actions 等可出站环境使用；沙盒出站被代理 403 时大部分条目会是 SKIPPED。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import difflib
import html
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    CITE_RE,
    REPO_ROOT,
    REQUIRED_SECTIONS,
    emit,
    list_reports,
    load_yaml,
    parse_date,
    parse_report,
)

DEFAULT_MODE = "offline"  # 由 WO-00 外网实测结果决定，见 .duet/STATE.md
MIN_EXCERPT_LEN = 15
TITLE_MATCH_RATIO = 0.6
REQUIRED_FIELDS = ("key", "url", "title", "accessed", "excerpt")
URL_RE = re.compile(r"^https?://[^\s/$.?#].[^\s]*$")


def fetch(url: str, timeout: float = 20.0) -> tuple[int, str]:
    """返回 (HTTP 状态码, 页面文本前 200KB)。可在测试中替换。"""
    req = urllib.request.Request(url, headers={"User-Agent": "research-citation-checker/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(200_000)
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.status, raw.decode(charset, errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""


def _norm(s: str) -> str:
    s = html.unescape(s).lower()
    return re.sub(r"[\W_]+", " ", s).strip()


def titles_match(expected: str, candidate: str) -> bool:
    e, n = _norm(expected), _norm(candidate)
    if not n or not e:
        return False
    return e in n or n in e or difflib.SequenceMatcher(None, e, n).ratio() >= TITLE_MATCH_RATIO


def title_matches(expected: str, page: str) -> bool:
    m = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    candidates = [m.group(1)] if m else []
    m2 = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:title|citation_title)["\'][^>]+content=["\']([^"\']+)', page, re.I)
    if m2:
        candidates.append(m2.group(1))
    return any(titles_match(expected, c) for c in candidates)


def load_sources(path: Path, errs: list[str], p: str) -> dict[str, dict]:
    try:
        data = load_yaml(path) or {}
    except Exception as exc:  # noqa: BLE001
        errs.append(f"{p}: 无法解析 YAML：{exc}")
        return {}
    items = data.get("sources") if isinstance(data, dict) else None
    if not isinstance(items, list):
        errs.append(f"{p}: 顶层必须有 sources: 列表")
        return {}
    out: dict[str, dict] = {}
    today = dt.date.today()
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            errs.append(f"{p}: 第 {i + 1} 条不是映射")
            continue
        key = str(it.get("key") or f"#{i + 1}")
        errs += entry_errors(it, key, p, today)
        if key in out:
            errs.append(f"{p}: 引用键 {key} 重复")
        out[key] = it
    return out


def entry_errors(it: dict, key: str, p: str, today: dt.date | None = None) -> list[str]:
    """单条登记的离线字段检查（load_sources 与 score_research.py 共用同一套规则）。"""
    errs: list[str] = []
    today = today or dt.date.today()
    for f in REQUIRED_FIELDS:
        if not str(it.get(f) or "").strip():
            label = "原文关键句摘录 excerpt" if f == "excerpt" else f
            errs.append(f"{p}: 引用 {key} 缺少 {label}")
    url = str(it.get("url") or "")
    if url and not URL_RE.match(url):
        errs.append(f"{p}: 引用 {key} 的 url 不是合法 http/https 地址：{url}")
    if it.get("accessed") is not None:
        d = parse_date(it.get("accessed"))
        if d is None:
            errs.append(f"{p}: 引用 {key} 的抓取日期 accessed 必须是 YYYY-MM-DD")
        elif d > today or d.year < 2000:
            errs.append(f"{p}: 引用 {key} 的抓取日期 {d} 不合理")
    ex = str(it.get("excerpt") or "").strip()
    if ex and len(ex) < MIN_EXCERPT_LEN:
        errs.append(f"{p}: 引用 {key} 的摘录过短（{len(ex)} 字符 < {MIN_EXCERPT_LEN}），须为原文关键句")
    return errs


def verify_one(report_path: Path, root: Path, mode: str, fetcher) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    rep = parse_report(report_path)
    rp = str(report_path.relative_to(root)) if report_path.is_relative_to(root) else str(report_path)
    if rep.wo_num is None:
        return [f"{rp}: 文件名必须是 WO-xx.md"], warns
    src_path = root / "sources" / f"WO-{rep.wo_num:02d}.yaml"
    sp = str(src_path.relative_to(root))
    if not src_path.is_file():
        return [f"{rp}: 缺少引用登记文件 {sp}"], warns
    sources = load_sources(src_path, errs, sp)

    sec = dict(rep.sections)
    body_cites: list[str] = []
    s5_cites: set[str] = set()
    for name, lines in rep.sections:
        for _, text in lines:
            keys = CITE_RE.findall(text)
            if name == REQUIRED_SECTIONS[4]:
                s5_cites.update(keys)
            else:
                body_cites += keys
    for key in sorted(set(body_cites) | s5_cites):
        if key not in sources:
            errs.append(f"{rp}: 引用 [@{key}] 未在 {sp} 登记（须含 URL、抓取日期与原文关键句摘录）")
    if REQUIRED_SECTIONS[4] in sec:
        for key in sorted(set(body_cites) - s5_cites):
            errs.append(f"{rp}: 正文引用 [@{key}] 未在第 5 章「可溯源文献与出处」列出")
    for c in rep.claims:
        if c.level in ("PAPER", "PLATFORM_DOC", "CASE") and not c.cites:
            errs.append(f"{rp}:{c.line_no}: 论断 {c.cid} 标为 {c.level} 但没有挂任何 [@引用]")
    for key in sorted(set(sources) - set(body_cites) - s5_cites):
        warns.append(f"{sp}: 引用 {key} 已登记但报告未使用")

    if mode == "online":
        for key in sorted((set(body_cites) | s5_cites) & set(sources)):
            it = sources[key]
            url = str(it.get("url") or "")
            try:
                status, page = fetcher(url)
            except Exception as exc:  # noqa: BLE001
                errs.append(f"{sp}: 引用 {key} 在线访问失败：{exc}")
                continue
            if status != 200:
                errs.append(f"{sp}: 引用 {key} 返回 HTTP {status}（要求 200）：{url}")
            elif not title_matches(str(it.get("title") or ""), page):
                errs.append(f"{sp}: 引用 {key} 页面标题与登记标题不匹配：{it.get('title')!r}")
    return errs, warns


def run(root: Path, mode: str = DEFAULT_MODE, paths: list[Path] | None = None, fetcher=None):
    if mode not in ("offline", "online"):
        raise ValueError(f"未知模式 {mode}")
    fetcher = fetcher or fetch
    errors: list[str] = []
    warnings: list[str] = []
    paths = paths if paths is not None else list_reports(root)
    if not paths:
        warnings.append("reports/ 下暂无 WO-xx.md 报告")
    for path in paths:
        e, w = verify_one(path, root, mode, fetcher)
        errors += e
        warnings += w
    return errors, warnings


# ---------------------------------------------------------------------------
# 在线验真报告模式（--online，WO-10A）：只写报告，不改变门禁退出码
# ---------------------------------------------------------------------------
VERIFIED = "VERIFIED"
DEAD = "DEAD_OR_MISMATCH"
SKIPPED = "SKIPPED"
USER_AGENT = "research-citation-checker/1.0"
ARXIV_API = "https://export.arxiv.org/api/query"
CROSSREF_API = "https://api.crossref.org/works/"
ARXIV_ID_RE = re.compile(
    r"(?:^|//)(?:www\.|export\.)?(?:ar5iv\.labs\.|ar5iv\.)?arxiv\.org/(?:abs|pdf|html)/"
    r"([0-9]{4}\.[0-9]{4,5}|[a-z][a-z\-]*(?:\.[A-Z]{2})?/[0-9]{7})(?:v\d+)?",
    re.I,
)
AR5IV_ID_RE = re.compile(r"//ar5iv\.(?:labs\.)?org/(?:abs|html)/([0-9]{4}\.[0-9]{4,5})", re.I)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s?#\"'<>]+)")
ATOM = "{http://www.w3.org/2005/Atom}"
DEAD_STATUSES = {404, 410}


class OnlineError(Exception):
    """网络层失败；kind 为 dns（域名不存在，判 DEAD）或 network（暂时失败，判 SKIPPED）。"""

    def __init__(self, kind: str, detail: str):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


def http_request(method: str, url: str, timeout: float = 20.0) -> tuple[int, str, str]:
    """返回 (HTTP 状态码, 响应文本前 300KB, 跳转后的最终 URL)；网络层失败抛 OnlineError。可在测试中替换。"""
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = b"" if method == "HEAD" else resp.read(300_000)
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.status, raw.decode(charset, errors="replace"), resp.geturl() or url
    except urllib.error.HTTPError as exc:
        return exc.code, "", url
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, socket.gaierror):
            raise OnlineError("dns", f"域名解析失败：{exc.reason}") from exc
        raise OnlineError("network", f"网络错误：{exc.reason}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise OnlineError("network", "超时") from exc
    except OSError as exc:  # 连接重置等
        raise OnlineError("network", f"网络错误：{exc}") from exc


def arxiv_id(url: str) -> str | None:
    m = ARXIV_ID_RE.search(url) or AR5IV_ID_RE.search(url)
    return m.group(1) if m else None


def doi_of(entry: dict) -> str | None:
    for raw in (entry.get("doi"), entry.get("url")):
        if not raw:
            continue
        m = DOI_RE.search(urllib.parse.unquote(str(raw)))
        if m:
            return m.group(1).rstrip(".,;)")
    return None


def collect_entries(root: Path) -> list[dict]:
    """读取 sources/WO-*.yaml 的全部登记条目（无法解析的文件记为一条 SKIPPED）。"""
    out: list[dict] = []
    for path in sorted((root / "sources").glob("WO-*.yaml")):
        wo = path.stem
        try:
            items = (load_yaml(path) or {}).get("sources") or []
        except Exception as exc:  # noqa: BLE001
            out.append({"wo": wo, "key": f"<{path.name}>", "url": "", "title": "",
                        "_parse_error": f"YAML 无法解析：{exc}"})
            continue
        for i, it in enumerate(items):
            if not isinstance(it, dict):
                continue
            out.append({
                "wo": wo,
                "key": str(it.get("key") or f"#{i + 1}"),
                "type": str(it.get("type") or ""),
                "url": str(it.get("url") or "").strip(),
                "title": str(it.get("title") or "").strip(),
                "doi": str(it.get("doi") or "").strip(),
            })
    return out


def _result(e: dict, status: str, method: str, reason: str, **extra) -> dict:
    r = {"wo": e["wo"], "key": e["key"], "url": e.get("url", ""), "title": e.get("title", ""),
         "status": status, "method": method, "reason": reason}
    r.update(extra)
    return r


def _arxiv_titles(ids: list[str], http, timeout: float) -> tuple[dict[str, str] | None, str]:
    """批量查询 arXiv API；返回 ({基础编号: 标题}, 错误说明)。整批失败时返回 (None, 说明)。"""
    found: dict[str, str] = {}
    for start in range(0, len(ids), 50):
        chunk = ids[start:start + 50]
        q = urllib.parse.urlencode({"id_list": ",".join(chunk), "max_results": str(len(chunk))})
        try:
            status, body = http("GET", f"{ARXIV_API}?{q}", timeout)[:2]
        except OnlineError as exc:
            return None, f"arXiv API 不可用：{exc.detail}"
        if status != 200:
            return None, f"arXiv API 返回 HTTP {status}"
        try:
            feed = ET.fromstring(body)
        except ET.ParseError as exc:
            return None, f"arXiv API 返回无法解析：{exc}"
        for entry in feed.findall(f"{ATOM}entry"):
            eid = (entry.findtext(f"{ATOM}id") or "").strip()
            title = re.sub(r"\s+", " ", entry.findtext(f"{ATOM}title") or "").strip()
            m = re.search(r"abs/(.+?)(?:v\d+)?$", eid)
            if m and title and title.lower() != "error":
                found[m.group(1)] = title
        if start + 50 < len(ids):
            time.sleep(3)  # arXiv API 使用约定：连续请求间隔约 3 秒
    return found, ""


def _check_crossref(e: dict, doi: str, http, timeout: float) -> dict:
    url = CROSSREF_API + urllib.parse.quote(doi, safe="/")
    try:
        status, body = http("GET", url, timeout)[:2]
    except OnlineError as exc:
        return _result(e, SKIPPED, "crossref", f"CrossRef 不可用：{exc.detail}", doi=doi)
    if status in DEAD_STATUSES:
        return _result(e, DEAD, "crossref", f"CrossRef 查无此 DOI（HTTP {status}）", doi=doi)
    if status != 200:
        return _result(e, SKIPPED, "crossref", f"CrossRef 返回 HTTP {status}，无法判断", doi=doi)
    try:
        titles = (json.loads(body).get("message") or {}).get("title") or []
    except (ValueError, AttributeError):
        return _result(e, SKIPPED, "crossref", "CrossRef 返回无法解析", doi=doi)
    found = str(titles[0]) if titles else ""
    if found and titles_match(e["title"], found):
        return _result(e, VERIFIED, "crossref", "DOI 存在且标题匹配", doi=doi, found_title=found, title_checked=True)
    return _result(e, DEAD, "crossref", "DOI 存在但标题与登记不匹配", doi=doi, found_title=found, title_checked=True)


def _redirected_to_home(url: str, final: str) -> bool:
    """深层链接被跳转到网站首页：原页面多半已不存在（软 404）。"""
    a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(final)
    deep = a.path.strip("/") != "" or bool(a.query)
    return deep and b.path.strip("/") == "" and not b.query and a.netloc.split(":")[0].lower().removeprefix("www.") \
        == b.netloc.split(":")[0].lower().removeprefix("www.")


def _check_http(e: dict, http, timeout: float) -> dict:
    url = e["url"]
    try:
        res = http("HEAD", url, timeout)
        method = "http_head"
        if res[0] in (400, 403, 405, 501):
            res = http("GET", url, timeout)
            method = "http_get"
    except OnlineError as exc:
        if exc.kind == "dns":
            return _result(e, DEAD, "http_head", exc.detail)
        return _result(e, SKIPPED, "http_head", exc.detail)
    status = res[0]
    final = res[2] if len(res) > 2 and res[2] else url
    if 200 <= status < 400 and _redirected_to_home(url, final):
        return _result(e, DEAD, method, f"HTTP {status}，但被跳转到网站首页（原页面疑似不存在）",
                       http_status=status, final_url=final)
    if 200 <= status < 400:
        return _result(e, VERIFIED, method, f"HTTP {status}，可访问（未比对标题）", http_status=status, title_checked=False)
    if status in DEAD_STATUSES:
        return _result(e, DEAD, method, f"HTTP {status}，页面不存在", http_status=status)
    return _result(e, SKIPPED, method, f"HTTP {status}，站点拒绝或暂时失败，需人工核对", http_status=status)


def online_audit(root: Path, http=None, timeout: float = 20.0, workers: int = 8) -> dict:
    """在线核验全部登记引用，返回可写成 JSON 的结果字典。"""
    http = http or http_request
    entries = collect_entries(root)
    results: dict[int, dict] = {}
    arxiv_idx: dict[int, str] = {}
    crossref_idx: dict[int, str] = {}
    head_idx: list[int] = []
    for i, e in enumerate(entries):
        if e.get("_parse_error"):
            results[i] = _result(e, SKIPPED, "none", e["_parse_error"])
        elif not URL_RE.match(e["url"]):
            results[i] = _result(e, SKIPPED, "none", "URL 缺失或格式不合法（离线门禁会报错）")
        elif arxiv_id(e["url"]):
            arxiv_idx[i] = arxiv_id(e["url"])
        elif doi_of(e):
            crossref_idx[i] = doi_of(e)
        else:
            head_idx.append(i)

    if arxiv_idx:
        found, err = _arxiv_titles(sorted(set(arxiv_idx.values())), http, timeout)
        for i, aid in arxiv_idx.items():
            e = entries[i]
            if found is None:
                results[i] = _result(e, SKIPPED, "arxiv_api", err, arxiv_id=aid)
            elif aid not in found:
                results[i] = _result(e, DEAD, "arxiv_api", "arXiv 查无此编号", arxiv_id=aid)
            elif titles_match(e["title"], found[aid]):
                results[i] = _result(e, VERIFIED, "arxiv_api", "arXiv 编号存在且标题匹配",
                                     arxiv_id=aid, found_title=found[aid], title_checked=True)
            else:
                results[i] = _result(e, DEAD, "arxiv_api", "arXiv 编号存在但标题与登记不匹配",
                                     arxiv_id=aid, found_title=found[aid], title_checked=True)
    for i, doi in crossref_idx.items():
        results[i] = _check_crossref(entries[i], doi, http, timeout)
    if head_idx:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futs = {pool.submit(_check_http, entries[i], http, timeout): i for i in head_idx}
            for f in concurrent.futures.as_completed(futs):
                results[futs[f]] = f.result()

    rows = [results[i] for i in range(len(entries))]
    return {"generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": summarize_online(rows), "results": rows}


def summarize_online(rows: list[dict]) -> dict:
    def block(rs: list[dict]) -> dict:
        v = sum(r["status"] == VERIFIED for r in rs)
        d = sum(r["status"] == DEAD for r in rs)
        s = sum(r["status"] == SKIPPED for r in rs)
        decided = v + d
        return {
            "total": len(rs), "verified": v, "dead_or_mismatch": d, "skipped": s,
            "existence_rate": round(v / decided, 4) if decided else None,
            "decidable_coverage": round(decided / len(rs), 4) if rs else None,
            "title_checked_verified": sum(r["status"] == VERIFIED and r.get("title_checked") for r in rs),
        }

    by_wo: dict[str, list[dict]] = {}
    for r in rows:
        by_wo.setdefault(r["wo"], []).append(r)
    return {**block(rows), "by_wo": {wo: block(rs) for wo, rs in sorted(by_wo.items())}}


def _pct(x) -> str:
    return "未测" if x is None else f"{x * 100:.1f}%"


def _cell(s) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def online_markdown(report: dict) -> str:
    s = report["summary"]
    lines = [
        "## 在线文献验真（verify_citations.py --online）",
        "",
        f"运行时间（UTC）：{report['generated_at']}。本报告不阻断合并，门禁结果以离线检查为准。",
        "",
        "| 条目 | VERIFIED | DEAD_OR_MISMATCH | SKIPPED | 真实存在率 | 可判定覆盖率 |",
        "| --- | --- | --- | --- | --- | --- |",
        f"| {s['total']} | {s['verified']} | {s['dead_or_mismatch']} | {s['skipped']} | "
        f"{_pct(s['existence_rate'])} | {_pct(s['decidable_coverage'])} |",
        "",
        "- 真实存在率 = VERIFIED /（VERIFIED + DEAD_OR_MISMATCH），只在能判定的条目里算；",
        "- 可判定覆盖率 = 能判定的条目 / 全部条目；SKIPPED 多时（站点拒绝机器访问、超时）存在率只代表少数条目；",
        f"- VERIFIED 中 {s['title_checked_verified']} 条经 arXiv 或 CrossRef 比对了标题，其余只确认网址可访问，不等于内容核对。",
        "",
        "### 按工单",
        "",
        "| 工单 | 条目 | VERIFIED | DEAD_OR_MISMATCH | SKIPPED | 真实存在率 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for wo, b in s["by_wo"].items():
        lines.append(f"| {wo} | {b['total']} | {b['verified']} | {b['dead_or_mismatch']} | {b['skipped']} | "
                     f"{_pct(b['existence_rate'])} |")
    dead = [r for r in report["results"] if r["status"] == DEAD]
    lines += ["", f"### 疑似无效或不匹配的引用（{len(dead)} 条，需人工复核）", ""]
    if dead:
        lines += ["| 工单 | 引用键 | 方法 | 原因 | 登记标题 | 查到的标题 | URL |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        for r in dead:
            lines.append(f"| {r['wo']} | {_cell(r['key'])} | {r['method']} | {_cell(r['reason'])} | "
                         f"{_cell(r['title'])} | {_cell(r.get('found_title', ''))} | {_cell(r['url'])} |")
    else:
        lines.append("无。")
    skipped = [r for r in report["results"] if r["status"] == SKIPPED]
    lines += ["", f"<details><summary>无法判定的条目（SKIPPED，{len(skipped)} 条）</summary>", ""]
    if skipped:
        lines += ["| 工单 | 引用键 | 原因 | URL |", "| --- | --- | --- | --- |"]
        for r in skipped:
            lines.append(f"| {r['wo']} | {_cell(r['key'])} | {_cell(r['reason'])} | {_cell(r['url'])} |")
    lines += ["", "</details>", ""]
    return "\n".join(lines)


def write_online_outputs(report: dict, json_path: Path | None, md_path: Path | None) -> str:
    md = online_markdown(report)
    if json_path:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if md_path:
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(md, encoding="utf-8")
    step = os.environ.get("GITHUB_STEP_SUMMARY")
    if step:
        with open(step, "a", encoding="utf-8") as fh:
            fh.write(md + "\n")
    return md


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=REPO_ROOT)
    ap.add_argument("--mode", choices=("offline", "online"), default=os.environ.get("CITATION_MODE", DEFAULT_MODE))
    ap.add_argument("--online", action="store_true",
                    help="另做在线验真报告（arXiv / CrossRef / HTTP HEAD），不改变退出码")
    ap.add_argument("--online-json", type=Path, default=Path("build/online_citation_audit.json"))
    ap.add_argument("--summary", type=Path, default=None, help="在线验真 Markdown 摘要输出路径")
    ap.add_argument("--online-workers", type=int, default=8)
    ap.add_argument("--online-timeout", type=float, default=20.0)
    ap.add_argument("reports", nargs="*", type=Path)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    paths = [p.resolve() for p in args.reports] or None
    errors, warnings = run(root, args.mode, paths)
    n = len(paths) if paths else len(list_reports(root))
    code = emit("verify_citations", errors, warnings, f"模式 {args.mode}，检查报告 {n} 份")
    if args.online:
        report = online_audit(root, timeout=args.online_timeout, workers=args.online_workers)
        write_online_outputs(report, args.online_json, args.summary)
        s = report["summary"]
        print(f"[verify_citations] ONLINE（报告模式，不影响退出码）：共 {s['total']} 条，"
              f"VERIFIED {s['verified']}，DEAD_OR_MISMATCH {s['dead_or_mismatch']}，SKIPPED {s['skipped']}，"
              f"真实存在率 {_pct(s['existence_rate'])}，可判定覆盖率 {_pct(s['decidable_coverage'])}")
    return code


if __name__ == "__main__":
    sys.exit(main())
