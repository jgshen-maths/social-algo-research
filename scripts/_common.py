"""门禁脚本共用的解析工具。

报告格式约定（详见 .duet/ROLES.md 与 reports/README.md）：
- reports/WO-xx.md 以 YAML 元数据开头（--- 包裹）。
- 固定 5 个二级标题章节，顺序不可变。
- 核心论断写成列表项：`- [C-WOxx-nn][证据等级] 论断正文 [@引用键] {conflicts: C-WOyy-mm}`
- 实操策略写成列表项：`- [S-nn] 策略`，其后须有 `验证指标：` 与 `失效条件：` 两行。
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

EVIDENCE_LEVELS = ("PAPER", "PLATFORM_DOC", "CASE", "SPECULATION")

REQUIRED_SECTIONS = (
    "核心机制与模型拆解",
    "TikTok 与 Instagram 差异对比表",
    "按细分人群的分化表现",
    "可验证实操策略与失效边界",
    "可溯源文献与出处",
)

# 工单编号 -> 阶段标签（与 .duet/ROADMAP.md 保持一致）
STAGE_OF_WO = {
    **{n: "stage-1" for n in range(1, 5)},
    **{n: "stage-2" for n in range(5, 9)},
    **{n: "stage-3" for n in range(9, 12)},
    **{n: "stage-4" for n in range(12, 16)},
}

# 必须附带 sims/ 仿真与 pytest 的工单（用户硬规则 d，可在元数据 requires_sim: true 追加）
SIM_REQUIRED_WOS = {2, 3, 7, 13}

# WO-05 锁定人群 ID；编号 >= 5 的报告只能使用已锁定 ID
SEGMENT_LOCK_WO = 5

WO_FILE_RE = re.compile(r"^WO-(\d{2})\.md$")
CLAIM_ID_RE = re.compile(r"\[(C-WO\d{2}-\d{2,3})\]")
CLAIM_LINE_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s*\[(C-WO\d{2}-\d{2,3})\](.*)$")
EVIDENCE_TAG_RE = re.compile(r"\[(PAPER|PLATFORM_DOC|CASE|SPECULATION)\]")
LEADING_TAG_RE = re.compile(r"^\s*\[([A-Z_]+)\]")
CITE_RE = re.compile(r"\[@([A-Za-z0-9_.:\-]+)\]")
CONFLICT_RE = re.compile(r"\{conflicts:\s*([^}]*)\}")
SEGMENT_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])SEG-[A-Z0-9_]+")
STRATEGY_LINE_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s*\[(S-\d{2,3})\]")
HEADING2_RE = re.compile(r"^##\s+(.*?)\s*$")


@dataclass
class Claim:
    cid: str
    level: str | None
    text: str
    line_no: int
    cites: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)


@dataclass
class Report:
    path: Path
    wo_num: int | None
    meta: dict | None
    meta_error: str | None
    body: str
    body_start_line: int
    sections: list[tuple[str, list[tuple[int, str]]]]
    claims: list[Claim]


def wo_num_from_name(name: str) -> int | None:
    m = WO_FILE_RE.match(name)
    return int(m.group(1)) if m else None


def split_front_matter(text: str) -> tuple[dict | None, str | None, str, int]:
    """返回 (meta, 错误信息, 正文, 正文起始行号)。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, "缺少 YAML 元数据（文件首行必须是 ---）", text, 1
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            raw = "\n".join(lines[1:i])
            try:
                meta = yaml.safe_load(raw)
            except yaml.YAMLError as exc:  # pragma: no cover - 信息透传
                return None, f"YAML 元数据无法解析：{exc}", "\n".join(lines[i + 1:]), i + 2
            if not isinstance(meta, dict):
                return None, "YAML 元数据必须是键值映射", "\n".join(lines[i + 1:]), i + 2
            return meta, None, "\n".join(lines[i + 1:]), i + 2
    return None, "YAML 元数据没有结束的 ---", text, 1


def normalize_heading(title: str) -> str:
    # 去掉 "1." "1、" "第一章" 之类的编号前缀
    t = re.sub(r"^(第[一二三四五六七八九十]+章|\d+\s*[.、．)]?)\s*", "", title.strip())
    return re.sub(r"\s+", " ", t)


def parse_claim(line: str, line_no: int) -> Claim | None:
    m = CLAIM_LINE_RE.match(line)
    if not m:
        return None
    rest = m.group(2)
    tag = LEADING_TAG_RE.match(rest)
    level = None
    if tag and tag.group(1) in EVIDENCE_LEVELS:
        level = tag.group(1)
        rest = rest[tag.end():]
    elif tag:
        level = tag.group(1)  # 非法等级，交给 lint 报错
        rest = rest[tag.end():]
    conflicts: list[str] = []
    for cm in CONFLICT_RE.finditer(rest):
        conflicts += [c.strip() for c in cm.group(1).split(",") if c.strip()]
    return Claim(
        cid=m.group(1),
        level=level,
        text=rest.strip(),
        line_no=line_no,
        cites=CITE_RE.findall(rest),
        conflicts=conflicts,
    )


def parse_report(path: Path) -> Report:
    text = path.read_text(encoding="utf-8")
    meta, err, body, start = split_front_matter(text)
    sections: list[tuple[str, list[tuple[int, str]]]] = []
    claims: list[Claim] = []
    current: list[tuple[int, str]] | None = None
    in_code = False
    for offset, line in enumerate(body.splitlines()):
        line_no = start + offset
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        h = HEADING2_RE.match(line)
        if h and not line.startswith("###"):
            current = []
            sections.append((normalize_heading(h.group(1)), current))
            continue
        if current is not None:
            current.append((line_no, line))
        c = parse_claim(line, line_no)
        if c:
            claims.append(c)
    return Report(
        path=path,
        wo_num=wo_num_from_name(path.name),
        meta=meta,
        meta_error=err,
        body=body,
        body_start_line=start,
        sections=sections,
        claims=claims,
    )


def list_reports(root: Path) -> list[Path]:
    d = root / "reports"
    if not d.is_dir():
        return []
    return sorted(p for p in d.glob("WO-*.md") if p.is_file())


def load_yaml(path: Path):
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def parse_date(value) -> _dt.date | None:
    if isinstance(value, _dt.datetime):
        return value.date()
    if isinstance(value, _dt.date):
        return value
    if isinstance(value, str):
        try:
            return _dt.date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def emit(name: str, errors: list[str], warnings: list[str], checked: str) -> int:
    for w in warnings:
        print(f"[{name}] WARN  {w}")
    for e in errors:
        print(f"[{name}] ERROR {e}")
    if errors:
        print(f"[{name}] FAIL：{len(errors)} 个错误（{checked}）")
        return 1
    print(f"[{name}] PASS（{checked}）")
    return 0
