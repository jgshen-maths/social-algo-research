import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "minirepo"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """复制一份合格的迷你仓库（WO-02 + WO-06 报告、引用、账本、已锁定人群）。"""
    dst = tmp_path / "repo"
    shutil.copytree(FIXTURE, dst)
    return dst


def edit(path: Path, old: str, new: str, count: int = 1) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"夹具中找不到要替换的文本：{old!r}"
    path.write_text(text.replace(old, new, count), encoding="utf-8")


@pytest.fixture
def replace():
    return edit
