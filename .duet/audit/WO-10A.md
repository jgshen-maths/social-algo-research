# WO-10A 审计：量化评分、在线文献验真与成果看板

- 审计对象：scripts/score_research.py、scripts/build_dashboard.py、scripts/verify_citations.py（新增 `--online`）、.github/workflows/online-citation-audit.yml、tests/test_score_research.py、tests/test_online_audit.py、tests/test_build_dashboard.py、生成物 docs/scorecard.json、SCORECARD.md、docs/index.html、docs/reports/WO-01～10.html、README 新增一节
- 工程插单，无研究论断：reports/、sources/、contracts/ 下所有文件未改（`git diff --stat origin/main -- contracts reports sources sims` 为空）
- 门禁：lint_report、verify_citations（离线）、check_ledger 与 pytest 四项全绿（213 passed，其中新增 27 条）
- 非阶段末工单，不做跨单账本复核

## 第 1 轮

### 视角 A：评分口径、门禁与契约

1. 评分口径与门禁一致：论断数 207、各证据等级计数、SPECULATION 比例与超 30% 的单张报告，都由 `_common.parse_report` 与账本同时统计，`test_real_repo_consistency` 逐项对照 check_ledger 与 lint_report 的结果；构造的反例（把 C-WO06-03 改成 SPECULATION 使单张超限、删掉一条裁决、弄坏一条来源）都让评分与门禁同向变化。H1 未被推翻。
2. 在线验真不会给离线门禁放水：`--online` 只在离线检查之后追加报告，退出码只取离线结果；`test_online_flag_never_changes_exit_code` 证明在线全部 404 时离线通过仍返回 0、离线删掉一条 URL 时仍返回 1。原有严格的 `--mode online` 未改。为复用而抽出的 `entry_errors` 与 `titles_match` 与原规则逐行一致，全部旧门禁测试未改动仍通过。
3. 在线判定口径保守：403、429、5xx、超时一律记 SKIPPED，只有 404/410、域名不存在、arXiv 编号查无、DOI 查无、标题对不上与"深层链接被跳回首页"才记 DEAD_OR_MISMATCH，避免把代理拦截误报为幻觉引用。工作流整个 job 设 `continue-on-error: true`，权限只读，不阻断合并，符合用户"先设为非阻断报告模式"的要求。
4. 没有越权：CLAIM_LEDGER.yaml、SEGMENT_ENUM.yaml、SCOPE_CONTRACT.yaml 与四项门禁的判定规则都没有改；没有改仓库的 Pages 设置；请求头只写通用的 `research-citation-checker/1.0`，不含用户信息。
5. 看板里的"可执行结论"逐字取自已合并报告第 4 章策略的标题与"做法"，`test_actions_quoted_verbatim` 校验原文一致，没有新写研究结论。人群关联只按报告第 3 章表格行与论断行里同时出现的 SEG 编号建立，规则写在看板上。
6. 不阻塞的提醒：H2（存量引用真实存在率 ≥ 90%）在沙盒里无法检验，本轮在线运行 181 条中 180 条因代理拦截记 SKIPPED，结论为"未定"，以 GitHub Actions 首次运行结果为准。

### 视角 B：使用者能否一眼看懂、指标会不会误导

1. 首页顶部直出总体完成度（含插单后的 17 张）、5 张指标卡与最新阶段的可执行结论，符合用户要求；离线打开与经 Pages 打开都无外部资源（测试检查无 http(s) 引用，node 语法检查与筛选运行测试通过）。
2. 最容易误导的是"引用合规率 100%"。卡片与 SCORECARD.md 都写明"离线核对率只说明登记字段齐全，不等于文献真实存在"，在线结果未接入时显示"未测"，接入后同时给真实存在率与可判定覆盖率，覆盖率低时不会让一个 100% 的存在率看起来很可靠。合格。
3. "策略仿真通过率 100%"同样容易被读成"策略已被验证"。初稿只写了数字，现已在卡片和 SCORECARD.md 加一句：验证指标、失效条件与仿真测试都是门禁强制项，100% 只说明格式与代码完整，仿真参数是示意值，不说明策略在真实账号上有效。合格。
4. HEAD 请求返回 200 只说明网址可访问，不说明标题对得上；在线清单里按方法分列（arxiv_api、crossref、http_head），读者能看出哪些只核到"可访问"。合格。
5. 看板按工单、证据等级、人群、状态与关键词筛选论断，点击论断编号跳到对应报告页的锚点，测试检查所有链接都有落点。WO-11 至 WO-15 每单重跑两个脚本的要求已写进 README，且 `test_committed_scorecard_matches_repo` 与 `test_committed_dashboard_is_fresh` 会在忘记重跑时让 pytest 变红，纪律有门禁兜底。
6. Pages 需要用户自己在 Settings → Pages 选择 `main` 分支的 `/docs` 目录，本单只放了 `.nojekyll`，README 写明了步骤。

VERDICT: PASS
