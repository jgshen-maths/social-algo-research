# social-algo-research

以 TikTok 与 Instagram 为核心对象的传播动力学、多维人群细分、互动与影响工程、算法预判与反向干预通用方法论研究（Research-as-Code）。

- 范围契约：`contracts/SCOPE_CONTRACT.yaml`
- 路线图：`.duet/ROADMAP.md`（WO-00 至 WO-15）
- 当前状态：`.duet/STATE.md`
- 研究 SOP：`.duet/ROLES.md`
- 报告 / 引用 / 仿真格式：`reports/README.md`、`sources/README.md`、`sims/README.md`

## 门禁

```bash
python3 -m pip install -r requirements.txt
bash scripts/run_gates.sh
```

| 门禁 | 脚本 | 作用 |
| --- | --- | --- |
| (a) | `scripts/lint_report.py` | 元数据、固定 5 章节、证据等级、SPECULATION <= 30%、失效条件、空话词库、仿真要求 |
| (b) | `scripts/verify_citations.py` | 默认离线：每条引用须有 URL、抓取日期、原文摘录；可选在线 200 + 标题匹配 |
| (c) | `scripts/check_ledger.py` | 人群 ID 锁定、论断账本登记与冲突裁决 |
| (d) | `pytest` | 门禁自检 + sims/ 仿真测试 |
