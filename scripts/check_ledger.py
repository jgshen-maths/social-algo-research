#!/usr/bin/env python3
"""门禁 (c)：人群 ID 锁定与论断账本一致性检查。

1. contracts/SEGMENT_ENUM.yaml：结构合法；locked: true 时必须恰好 expected_count(=6) 个
   唯一 ID（SEG-XXX 格式），每个有 name 与 definition。
2. contracts/CLAIM_LEDGER.yaml：claims / conflicts 结构合法；论断 ID 唯一；
   凡写了 conflicts_with 的论断，必须有一条 conflicts 裁决条目同时包含双方且 ruling 非空。
3. 每份报告：
   - 每条 [C-WOxx-nn] 必须已增量登记进账本，且 wo 与证据等级一致；
   - 正文 {conflicts: ...} 声明的冲突对象必须存在于账本，并有显式裁决条目；
   - WO-05 及之后的报告：SEGMENT_ENUM 必须已锁定；正文/元数据中出现的 SEG-* 只能是已锁定 ID；
     第 3 章至少引用 1 个已锁定 ID。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    EVIDENCE_LEVELS,
    REPO_ROOT,
    REQUIRED_SECTIONS,
    SEGMENT_LOCK_WO,
    SEGMENT_TOKEN_RE,
    emit,
    list_reports,
    load_yaml,
    parse_report,
)

SEG_ID_RE = re.compile(r"^SEG-[A-Z0-9_]+$")
CLAIM_ID_RE = re.compile(r"^C-WO\d{2}-\d{2,3}$")
WO_RE = re.compile(r"^WO-\d{2}$")
CLAIM_STATUS = ("active", "contested", "superseded", "retracted")


def _load(path: Path, errs: list[str]):
    if not path.is_file():
        errs.append(f"缺少 {path.name}")
        return None
    try:
        return load_yaml(path) or {}
    except Exception as exc:  # noqa: BLE001
        errs.append(f"{path.name} 无法解析：{exc}")
        return None


def check_segments(data, errs: list[str]) -> tuple[bool, set[str]]:
    if not isinstance(data, dict):
        errs.append("SEGMENT_ENUM.yaml 顶层必须是映射")
        return False, set()
    locked = data.get("locked")
    if not isinstance(locked, bool):
        errs.append("SEGMENT_ENUM.yaml 的 locked 必须是 true/false")
        locked = False
    expected = data.get("expected_count", 6)
    segs = data.get("segments")
    if not isinstance(segs, list):
        errs.append("SEGMENT_ENUM.yaml 的 segments 必须是列表")
        return False, set()
    ids: set[str] = set()
    for i, s in enumerate(segs):
        if not isinstance(s, dict):
            errs.append(f"SEGMENT_ENUM.yaml segments 第 {i + 1} 项不是映射")
            continue
        sid = str(s.get("id") or "")
        if not SEG_ID_RE.match(sid):
            errs.append(f"SEGMENT_ENUM.yaml 人群 ID {sid!r} 不符合 SEG-XXX 格式")
        if sid in ids:
            errs.append(f"SEGMENT_ENUM.yaml 人群 ID {sid} 重复")
        ids.add(sid)
        if locked:
            for f in ("name", "definition"):
                if not str(s.get(f) or "").strip():
                    errs.append(f"SEGMENT_ENUM.yaml 人群 {sid} 缺少 {f}")
    if locked and len(ids) != expected:
        errs.append(f"SEGMENT_ENUM.yaml 已锁定但人群 ID 数为 {len(ids)}，应为 {expected}")
    return locked, ids


def check_ledger_file(data, errs: list[str]) -> tuple[dict[str, dict], list[dict]]:
    if not isinstance(data, dict):
        errs.append("CLAIM_LEDGER.yaml 顶层必须是映射")
        return {}, []
    claims = data.get("claims")
    conflicts = data.get("conflicts")
    if not isinstance(claims, list):
        errs.append("CLAIM_LEDGER.yaml 的 claims 必须是列表")
        claims = []
    if not isinstance(conflicts, list):
        errs.append("CLAIM_LEDGER.yaml 的 conflicts 必须是列表")
        conflicts = []
    by_id: dict[str, dict] = {}
    for i, c in enumerate(claims):
        if not isinstance(c, dict):
            errs.append(f"CLAIM_LEDGER.yaml claims 第 {i + 1} 项不是映射")
            continue
        cid = str(c.get("id") or "")
        if not CLAIM_ID_RE.match(cid):
            errs.append(f"账本论断 ID {cid!r} 不符合 C-WOxx-nn 格式")
        if cid in by_id:
            errs.append(f"账本论断 ID {cid} 重复")
        if not WO_RE.match(str(c.get("wo") or "")):
            errs.append(f"账本论断 {cid} 的 wo 字段必须是 WO-xx")
        elif not cid.startswith("C-" + str(c.get("wo")).replace("-", "")):
            errs.append(f"账本论断 {cid} 与其 wo={c.get('wo')} 不一致")
        if c.get("evidence") not in EVIDENCE_LEVELS:
            errs.append(f"账本论断 {cid} 的 evidence 必须是 {'/'.join(EVIDENCE_LEVELS)}")
        if c.get("status", "active") not in CLAIM_STATUS:
            errs.append(f"账本论断 {cid} 的 status 必须是 {'/'.join(CLAIM_STATUS)}")
        if not str(c.get("statement") or "").strip():
            errs.append(f"账本论断 {cid} 缺少 statement")
        cw = c.get("conflicts_with", [])
        if not isinstance(cw, list):
            errs.append(f"账本论断 {cid} 的 conflicts_with 必须是列表")
        by_id[cid] = c
    valid_conf: list[dict] = []
    for i, x in enumerate(conflicts):
        if not isinstance(x, dict):
            errs.append(f"CLAIM_LEDGER.yaml conflicts 第 {i + 1} 项不是映射")
            continue
        xid = x.get("id") or f"#{i + 1}"
        members = x.get("claims")
        if not isinstance(members, list) or len(members) < 2:
            errs.append(f"冲突裁决 {xid} 的 claims 至少要列出 2 条论断")
            continue
        for m in members:
            if m not in by_id:
                errs.append(f"冲突裁决 {xid} 引用了账本中不存在的论断 {m}")
        if not str(x.get("ruling") or "").strip():
            errs.append(f"冲突裁决 {xid} 缺少 ruling（裁决理由）")
            continue
        if not WO_RE.match(str(x.get("decided_in") or "")):
            errs.append(f"冲突裁决 {xid} 的 decided_in 必须是 WO-xx")
        valid_conf.append(x)
    for cid, c in by_id.items():
        for other in c.get("conflicts_with") or []:
            if other not in by_id:
                errs.append(f"账本论断 {cid} 声明冲突的 {other} 不在账本中")
            elif not _ruled(cid, other, valid_conf):
                errs.append(f"账本论断 {cid} 与 {other} 冲突但没有显式裁决条目")
    return by_id, valid_conf


def _ruled(a: str, b: str, conflicts: list[dict]) -> bool:
    return any(a in x["claims"] and b in x["claims"] for x in conflicts)


def check_report(path: Path, root: Path, ledger: dict[str, dict], conflicts: list[dict],
                 locked: bool, seg_ids: set[str]) -> list[str]:
    errs: list[str] = []
    rep = parse_report(path)
    p = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    if rep.wo_num is None:
        return [f"{p}: 文件名必须是 WO-xx.md"]
    wo = f"WO-{rep.wo_num:02d}"
    for c in rep.claims:
        entry = ledger.get(c.cid)
        if entry is None:
            errs.append(f"{p}:{c.line_no}: 论断 {c.cid} 未增量登记进 CLAIM_LEDGER.yaml")
        else:
            if entry.get("wo") != wo:
                errs.append(f"{p}:{c.line_no}: 论断 {c.cid} 在账本中的 wo={entry.get('wo')} 与报告 {wo} 不符")
            if c.level and entry.get("evidence") != c.level:
                errs.append(
                    f"{p}:{c.line_no}: 论断 {c.cid} 证据等级在报告中为 {c.level}，账本中为 {entry.get('evidence')}"
                )
        for other in c.conflicts:
            if other not in ledger:
                errs.append(f"{p}:{c.line_no}: 论断 {c.cid} 声明冲突的 {other} 不在账本中")
            elif not _ruled(c.cid, other, conflicts):
                errs.append(
                    f"{p}:{c.line_no}: 论断 {c.cid} 与账本论断 {other} 冲突，必须在 CLAIM_LEDGER.yaml conflicts 写入显式裁决条目"
                )
    text = path.read_text(encoding="utf-8")
    tokens = set(SEGMENT_TOKEN_RE.findall(text))
    meta_segs = [str(s) for s in ((rep.meta or {}).get("segments") or [])] if isinstance((rep.meta or {}).get("segments"), list) else []
    if rep.wo_num >= SEGMENT_LOCK_WO:
        if not locked:
            errs.append(f"{p}: {wo} 位于 WO-05 之后，但 SEGMENT_ENUM.yaml 尚未锁定（locked: true）")
        else:
            for t in sorted(tokens | set(meta_segs)):
                if t not in seg_ids:
                    errs.append(f"{p}: 使用了未在 SEGMENT_ENUM.yaml 锁定的人群 ID {t}")
            if not meta_segs:
                errs.append(f"{p}: 元数据 segments 必须列出本报告涉及的已锁定人群 ID")
            s3 = dict(rep.sections).get(REQUIRED_SECTIONS[2], [])
            s3_tokens = set(SEGMENT_TOKEN_RE.findall("\n".join(t for _, t in s3)))
            if not (s3_tokens & seg_ids):
                errs.append(f"{p}: 第 3 章「{REQUIRED_SECTIONS[2]}」至少要引用 1 个已锁定人群 ID")
    return errs


def run(root: Path, paths: list[Path] | None = None) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    cdir = root / "contracts"
    seg_data = _load(cdir / "SEGMENT_ENUM.yaml", errors)
    led_data = _load(cdir / "CLAIM_LEDGER.yaml", errors)
    locked, seg_ids = check_segments(seg_data, errors) if seg_data is not None else (False, set())
    ledger, conflicts = check_ledger_file(led_data, errors) if led_data is not None else ({}, [])
    paths = paths if paths is not None else list_reports(root)
    if not paths:
        warnings.append("reports/ 下暂无 WO-xx.md 报告，仅校验契约文件结构")
    for path in paths:
        errors += check_report(path, root, ledger, conflicts, locked, seg_ids)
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
    return emit("check_ledger", errors, warnings, f"检查报告 {n} 份 + 契约文件")


if __name__ == "__main__":
    sys.exit(main())
