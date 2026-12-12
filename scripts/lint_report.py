#!/usr/bin/env python3
"""门禁 (a)：报告结构与证据纪律检查。

检查 reports/WO-xx.md：
  1. YAML 元数据：wo_id / title / stage / date / platforms / segments / sims 齐全且合法；
  2. 固定 5 章节，名称与顺序不可变；第 2、3 章必须含 Markdown 表格；
  3. 每条核心论断 [C-WOxx-nn] 必须带证据等级 PAPER / PLATFORM_DOC / CASE / SPECULATION；
     论断数 >= MIN_CLAIMS；SPECULATION 占比 <= 30%；
  4. 第 4 章每条策略 [S-nn] 必须写 `验证指标：` 与 `失效条件：`（反向失效条件）；
  5. 命中 contracts/SCOPE_CONTRACT.yaml 中 banned_phrases 空话词库直接报错；
  6. WO-02/03/07/13（或元数据 requires_sim: true）必须在 sims/ 附带仿真脚本与对应 test_ 文件。

用法：python scripts/lint_report.py [--root DIR] [reports/WO-xx.md ...]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    EVIDENCE_LEVELS,
    EVIDENCE_TAG_RE,
    CLAIM_ID_RE,
    REPO_ROOT,
    REQUIRED_SECTIONS,
    SIM_REQUIRED_WOS,
    STAGE_OF_WO,
    STRATEGY_LINE_RE,
    emit,
    list_reports,
    load_yaml,
    parse_date,
    parse_report,
)

MIN_CLAIMS = 5
MAX_SPECULATION_RATIO = 0.30
REQUIRED_META = ("wo_id", "title", "stage", "date", "platforms", "segments", "sims")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")
FAIL_COND_RE = re.compile(r"失效条件\s*[:：]\s*\S")
VERIFY_RE = re.compile(r"验证指标\s*[:：]\s*\S")


def load_banned(root: Path) -> list[str]:
    path = root / "contracts" / "SCOPE_CONTRACT.yaml"
    if not path.exists():
        return []
    data = load_yaml(path) or {}
    return [str(p) for p in (data.get("banned_phrases") or []) if str(p).strip()]


def has_table(lines: list[tuple[int, str]]) -> bool:
    return any(TABLE_SEP_RE.match(text) for _, text in lines)


def lint_one(path: Path, root: Path, banned: list[str]) -> list[str]:
    errs: list[str] = []
    rel = path.relative_to(root) if path.is_relative_to(root) else path
    p = f"{rel}"
    rep = parse_report(path)

    if rep.wo_num is None:
        return [f"{p}: 文件名必须是 WO-xx.md"]

    # 1. 元数据
    if rep.meta_error:
        errs.append(f"{p}: {rep.meta_error}")
    meta = rep.meta or {}
    if rep.meta is not None:
        for key in REQUIRED_META:
            if key not in meta:
                errs.append(f"{p}: 元数据缺少字段 {key}")
        expected_id = f"WO-{rep.wo_num:02d}"
        if "wo_id" in meta and meta.get("wo_id") != expected_id:
            errs.append(f"{p}: 元数据 wo_id={meta.get('wo_id')!r} 与文件名 {expected_id} 不符")
        if "title" in meta and not str(meta.get("title") or "").strip():
            errs.append(f"{p}: 元数据 title 为空")
        exp_stage = STAGE_OF_WO.get(rep.wo_num)
        if "stage" in meta and exp_stage and meta.get("stage") != exp_stage:
            errs.append(f"{p}: 元数据 stage={meta.get('stage')!r}，ROADMAP 规定应为 {exp_stage}")
        if "date" in meta and parse_date(meta.get("date")) is None:
            errs.append(f"{p}: 元数据 date 必须是 YYYY-MM-DD")
        plats = meta.get("platforms")
        if "platforms" in meta:
            if not isinstance(plats, list) or not {"TikTok", "Instagram"} <= set(map(str, plats)):
                errs.append(f"{p}: 元数据 platforms 必须同时包含 TikTok 与 Instagram")
        for key in ("segments", "sims"):
            if key in meta and not isinstance(meta.get(key), list):
                errs.append(f"{p}: 元数据 {key} 必须是列表（可为空列表 []）")

    # 2. 固定 5 章节
    titles = [t for t, _ in rep.sections]
    if titles != list(REQUIRED_SECTIONS):
        missing = [s for s in REQUIRED_SECTIONS if s not in titles]
        extra = [t for t in titles if t not in REQUIRED_SECTIONS]
        msg = f"{p}: 二级章节必须依次为 {list(REQUIRED_SECTIONS)}，实际为 {titles}"
        if missing:
            msg += f"；缺少 {missing}"
        if extra:
            msg += f"；多出 {extra}（细分内容请用 ### 三级标题）"
        errs.append(msg)
    sec = dict(rep.sections)
    for name in (REQUIRED_SECTIONS[1], REQUIRED_SECTIONS[2]):
        if name in sec and not has_table(sec[name]):
            errs.append(f"{p}: 章节「{name}」必须包含 Markdown 表格")
    for name in REQUIRED_SECTIONS:
        if name in sec and not any(t.strip() for _, t in sec[name]):
            errs.append(f"{p}: 章节「{name}」为空")

    # 3. 论断与证据等级
    claim_lines = {c.line_no for c in rep.claims}
    prefix = f"C-WO{rep.wo_num:02d}-"
    seen: set[str] = set()
    for c in rep.claims:
        if not c.cid.startswith(prefix):
            errs.append(f"{p}:{c.line_no}: 论断编号 {c.cid} 必须以 {prefix} 开头")
        if c.cid in seen:
            errs.append(f"{p}:{c.line_no}: 论断编号 {c.cid} 重复")
        seen.add(c.cid)
        if c.level is None:
            errs.append(f"{p}:{c.line_no}: 论断 {c.cid} 缺少证据等级（{'/'.join(EVIDENCE_LEVELS)}）")
        elif c.level not in EVIDENCE_LEVELS:
            errs.append(f"{p}:{c.line_no}: 论断 {c.cid} 的证据等级 [{c.level}] 非法")
        if not c.text.strip():
            errs.append(f"{p}:{c.line_no}: 论断 {c.cid} 正文为空")
    for i, line in enumerate(rep.body.splitlines()):
        ln = rep.body_start_line + i
        if ln in claim_lines:
            continue
        if EVIDENCE_TAG_RE.search(line) and not line.lstrip().startswith("|") and not CLAIM_ID_RE.search(line):
            errs.append(f"{p}:{ln}: 出现证据等级标签但没有论断编号 [C-WOxx-nn]")
    if len(rep.claims) < MIN_CLAIMS:
        errs.append(f"{p}: 核心论断只有 {len(rep.claims)} 条，至少需要 {MIN_CLAIMS} 条")
    if rep.claims:
        spec = sum(1 for c in rep.claims if c.level == "SPECULATION")
        ratio = spec / len(rep.claims)
        if ratio > MAX_SPECULATION_RATIO + 1e-9:
            errs.append(
                f"{p}: SPECULATION 占比 {spec}/{len(rep.claims)}={ratio:.0%}，超过上限 {MAX_SPECULATION_RATIO:.0%}"
            )

    # 4. 策略的验证指标与反向失效条件
    s4 = sec.get(REQUIRED_SECTIONS[3])
    if s4 is not None:
        blocks: list[tuple[str, int, list[str]]] = []
        for ln, text in s4:
            m = STRATEGY_LINE_RE.match(text)
            if m:
                blocks.append((m.group(1), ln, [text]))
            elif blocks:
                blocks[-1][2].append(text)
        if not blocks:
            errs.append(f"{p}: 第 4 章至少需要 1 条编号策略 [S-nn]")
        for sid, ln, texts in blocks:
            joined = "\n".join(texts)
            if not FAIL_COND_RE.search(joined):
                errs.append(f"{p}:{ln}: 策略 {sid} 缺少反向失效条件（`失效条件：...`）")
            if not VERIFY_RE.search(joined):
                errs.append(f"{p}:{ln}: 策略 {sid} 缺少可验证指标（`验证指标：...`）")

    # 5. 空话词库
    full = path.read_text(encoding="utf-8")
    for i, line in enumerate(full.splitlines(), start=1):
        for phrase in banned:
            if phrase in line:
                errs.append(f"{p}:{i}: 命中空话词库「{phrase}」")

    # 6. 仿真要求
    if rep.meta is not None:
        need_sim = rep.wo_num in SIM_REQUIRED_WOS or bool(meta.get("requires_sim"))
        sims = meta.get("sims") if isinstance(meta.get("sims"), list) else []
        if need_sim and not sims:
            errs.append(f"{p}: WO-{rep.wo_num:02d} 涉及机制推演，元数据 sims 必须列出 sims/ 下的仿真脚本")
        for s in sims:
            sp = root / str(s)
            if not str(s).startswith("sims/") or sp.suffix != ".py":
                errs.append(f"{p}: sims 条目 {s!r} 必须是 sims/ 下的 .py 文件")
                continue
            if not sp.is_file():
                errs.append(f"{p}: 仿真脚本 {s} 不存在")
                continue
            test = sp.with_name(f"test_{sp.name}")
            if not test.is_file():
                errs.append(f"{p}: 仿真脚本 {s} 缺少 pytest 测试 {test.relative_to(root)}")
    return errs


def run(root: Path, paths: list[Path] | None = None) -> tuple[list[str], list[str]]:
    banned = load_banned(root)
    warnings: list[str] = []
    if not banned:
        warnings.append("SCOPE_CONTRACT.yaml 未提供 banned_phrases，空话检查未生效")
    paths = paths if paths is not None else list_reports(root)
    if not paths:
        warnings.append("reports/ 下暂无 WO-xx.md 报告")
    errors: list[str] = []
    for path in paths:
        errors += lint_one(path, root, banned)
    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=REPO_ROOT)
    ap.add_argument("reports", nargs="*", type=Path)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    paths = [p.resolve() for p in args.reports] or None
    errors, warnings = run(root, paths)
    n = len(paths) if paths else len(list_reports(root))
    return emit("lint_report", errors, warnings, f"检查报告 {n} 份")


if __name__ == "__main__":
    sys.exit(main())
