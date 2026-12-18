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

## 量化评分与成果看板（WO-10A）

```bash
python3 scripts/score_research.py      # 生成 docs/scorecard.json 与 SCORECARD.md（会跑一遍 sims/ 测试）
python3 scripts/build_dashboard.py     # 生成 docs/index.html 与 docs/reports/WO-xx.html
```

- 看板 `docs/index.html` 零外部依赖，可直接双击打开；在仓库 Settings → Pages 选 `main` 分支 `/docs` 目录即可在线浏览。
- WO-11 至 WO-15 每张工单在 Step 3 结尾重跑上面两条命令；`tests/` 会检查提交的 scorecard 与看板是否过期。
- 在线文献验真：`python3 scripts/verify_citations.py --online`（arXiv API / CrossRef / HTTP HEAD，输出
  VERIFIED / DEAD_OR_MISMATCH / SKIPPED 与真实存在率）。报告模式，不改变门禁退出码；沙盒出站受限时大多为 SKIPPED。
  GitHub Actions `online-citation-audit` 工作流在每次推送 main 与 PR 时运行，结果见运行摘要与 artifact。
- 离线核对率只说明引用登记完整（URL、标题、抓取日期、原文摘录），不等于文献真实存在；真实存在率以在线验真为准。
