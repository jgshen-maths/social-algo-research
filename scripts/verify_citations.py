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
"""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import html
import os
import re
import sys
import urllib.error
import urllib.request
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


def title_matches(expected: str, page: str) -> bool:
    m = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    candidates = [m.group(1)] if m else []
    m2 = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:title|citation_title)["\'][^>]+content=["\']([^"\']+)', page, re.I)
    if m2:
        candidates.append(m2.group(1))
    e = _norm(expected)
    for c in candidates:
        n = _norm(c)
        if not n or not e:
            continue
        if e in n or n in e or difflib.SequenceMatcher(None, e, n).ratio() >= TITLE_MATCH_RATIO:
            return True
    return False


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
        if key in out:
            errs.append(f"{p}: 引用键 {key} 重复")
        out[key] = it
    return out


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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=REPO_ROOT)
    ap.add_argument("--mode", choices=("offline", "online"), default=os.environ.get("CITATION_MODE", DEFAULT_MODE))
    ap.add_argument("reports", nargs="*", type=Path)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    paths = [p.resolve() for p in args.reports] or None
    errors, warnings = run(root, args.mode, paths)
    n = len(paths) if paths else len(list_reports(root))
    return emit("verify_citations", errors, warnings, f"模式 {args.mode}，检查报告 {n} 份")


if __name__ == "__main__":
    sys.exit(main())
