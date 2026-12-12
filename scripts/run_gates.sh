#!/usr/bin/env bash
# 一次跑完四项确定性门禁；任一失败则整体失败。
# 用法：bash scripts/run_gates.sh [reports/WO-xx.md ...]
set -u
cd "$(dirname "$0")/.."
status=0
python3 scripts/lint_report.py "$@" || status=1
python3 scripts/verify_citations.py "$@" || status=1
python3 scripts/check_ledger.py "$@" || status=1
python3 -m pytest || status=1
if [ "$status" -eq 0 ]; then echo "GATES: ALL GREEN (4/4)"; else echo "GATES: RED"; fi
exit "$status"
