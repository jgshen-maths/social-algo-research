# WO-10A 方案：量化评分、在线文献验真与成果看板

- 阶段：stage-3 内的工程插单（排在 WO-11 之前；用户 2026-12-19 00:57 NZDT 在频道下发）
- 日期：2026-12-18（UTC）/ 2026-12-19（NZDT）
- 施工者：协调会话按用户要求开的任务会话
- 性质：工程单，**不新增研究论断**，不新增 reports/WO-10A.md、sources/WO-10A.yaml，不改 CLAIM_LEDGER / SEGMENT_ENUM / SCOPE_CONTRACT。

## Step 1 温故摘要

- SCOPE_CONTRACT：本单只做工具，不触碰 in_scope / out_of_scope；看板上的"可执行结论"只摘录已合并报告第 4 章策略原文，不新编结论。
- CLAIM_LEDGER（main 47069f3）：207 条论断（PAPER 91、PLATFORM_DOC 45、CASE 24、SPECULATION 47），状态 active 205、contested 1（C-WO09-04）、superseded 1（C-WO08-10）；冲突裁决 X-001 至 X-007 共 7 条。
- SEGMENT_ENUM：version 1 锁定 6 类；论断账本没有人群字段（只有 1 条 statement 提到 SEG-），人群筛选需要从报告取关联。
- sources：WO-01 至 WO-10 共 181 条引用。域名最多的是 arxiv.org（约 37 条，含 ar5iv 与 www.arxiv.org），少量 URL 内含 DOI（aeaweb、uchicago、informs、springer）。
- 现有门禁：`verify_citations.py` 已有 `--mode online`（严格模式：要求 200 且页面标题匹配，失败即报错），只在 workflow_dispatch 手动选用；默认 offline。`gates.yml` 跑四项。
- 审计教训（WO-10 与此前各单）中与本单相关的两条：
  1. "平台不提供某指标"一律写"本单抓取的页面中未见"——同理，在线验真里"站点拒绝自动访问"不能写成"文献不存在"。
  2. "不显著不等于没有差异"——同理，"离线核对通过"不等于"在线确认存在"，两种口径分开报告，不合并成一个数。

## 必答问题

1. 五项指标各用什么口径算，数据从哪个文件来，能不能和现有门禁的判定对上？
2. 在线验真怎样区分"文献确实不存在或登记错误"与"站点拒绝机器访问、网络暂时失败"？真实存在率的分母是什么？
3. 在线验真怎样做到"不阻断、不放水"：沙盒默认离线不变，离线规则一条不删，Actions 里失败也不挡合并？
4. 看板怎样做到零外部依赖、双击可开、经 GitHub Pages（main / docs）可浏览？
5. 看板首页的"最新阶段核心可执行结论"从哪里来，怎样保证不是新编的？
6. 人群筛选的依据是什么？账本没有人群字段时怎样不误导？

## 待证伪假设

- **H1（评分口径与门禁一致）**：`score_research.py` 给出的每份报告论断数、SPECULATION 占比，与 `lint_report.py` 用同一解析函数得到的结果完全一致；账本论断总数等于各报告论断编号的并集；"未裁决冲突数 = 0"与 `check_ledger.py` 通过同时成立。
  - 推翻条件：新增的一致性单测（tests/test_score_research.py）在真实仓库上发现任一不一致。
- **H2（存量引用真实存在率不低于 90%）**：WO-01 至 WO-10 的 181 条引用中，能在线判定的条目（VERIFIED + DEAD_OR_MISMATCH）里 VERIFIED 占比 ≥ 90%。
  - 推翻条件：GitHub Actions `online-citation-audit` 首次运行的真实存在率 < 90%，或人工复核确认任一 DEAD_OR_MISMATCH 条目是编造的出处。
  - 本单在沙盒内无法检验（沙盒出站 403），在汇报中写为"未定，待 Actions 首次运行结果"；H2 不影响本单合并判定。
- **H3（看板零外部依赖）**：生成的 docs/index.html 与 docs/reports/*.html 不含任何外部 `src` / `href` 资源（脚本、样式、字体、图片），内嵌脚本能通过 `node --check`。
  - 推翻条件：单测在生成产物中找到外部资源引用，或 node 报语法错误。

## 设计

### 1. scripts/score_research.py

输入：`.duet/ROADMAP.md`、`reports/WO-*.md`（用 `_common.parse_report`，与 lint 共用解析）、`contracts/CLAIM_LEDGER.yaml`、`contracts/SEGMENT_ENUM.yaml`、`sources/WO-*.yaml`、`sims/test_wo*.py` 的 pytest 结果、可选的在线验真 JSON。

输出：`docs/scorecard.json`（机器可读）与仓库根目录 `SCORECARD.md`（人类可读）。

五项指标的口径：

| 指标 | 口径 | 数据来源 |
| --- | --- | --- |
| 进度 | ROADMAP 中 `[DONE]` 工单数 / 全部工单数（含插单 WO-10A）；另列各阶段完成数 | .duet/ROADMAP.md |
| 证据等级占比 | 账本全部论断按四个等级计数与占比；每份报告的 SPECULATION 占比，超过 30% 标红（lint 门禁上限同为 30%） | CLAIM_LEDGER.yaml、reports |
| 引用合规率 | **离线核对率** = 字段全部合规的引用条目 / 登记条目（与 verify_citations.py 离线规则同一套检查）；另报"报告引用键已登记率"；**在线真实存在率**单列，只有读到在线验真 JSON 时才有数，否则显示"未测" | sources/、reports、online 审计 JSON |
| 策略仿真通过率 | 每张 WO 的策略条数、带验证指标与失效条件的策略占比（策略覆盖）、引用论断编号的策略占比；该 WO 仿真测试通过数 / 总数（pytest junit 结果，按 test_woXX_ 文件归属） | reports 第 4 章、sims/ |
| 冲突裁决数 | 账本 conflicts 条目数；已裁决 = ruling、decided_in、outcome 齐全；未裁决 = 账本 conflicts_with 或报告 {conflicts:} 声明了但没有裁决条目的冲突对 | CLAIM_LEDGER.yaml、reports |

- 默认会以子进程运行 `python -m pytest sims -p no:cacheprovider --junitxml=<临时文件>` 获取仿真结果；`--no-sims` 跳过（单测里用桩，避免 pytest 内递归调用 pytest）。
- 评分脚本不是门禁：它只读、只算、只写 docs/ 与 SCORECARD.md，退出码恒为 0（除非输入文件损坏无法解析）。
- 为了让 PR 的 diff 可读，scorecard.json 的 `generated_at` 只写日期，不写时刻。

### 2. verify_citations.py 增加 `--online`（在线验真报告模式）

改动门禁脚本的理由：用户要求在公网环境核验 WO-00 至 WO-10 存量引用真伪；离线模式只能检查"登记得是否完整"，不能检查"文献是否存在"。

- **不放宽离线检查**：`--online` 先完整执行现有离线检查，退出码只由离线检查决定；在线结果只写报告，不改变退出码（报告模式，非阻断）。现有 `--mode online`（严格模式）保留不动。
- 判定方法，按优先级：
  1. URL 是 arXiv（arxiv.org、www.arxiv.org、ar5iv、export.arxiv.org 的 abs/pdf/html）→ arXiv API `export.arxiv.org/api/query?id_list=`（一次批量请求），取 entry 标题与登记标题比对；
  2. URL 或登记字段含 DOI（`10.xxxx/...`）→ CrossRef `api.crossref.org/works/{doi}`，取 title 比对；
  3. 其他 → HTTP HEAD（405 / 403 / 501 时退回 GET 只看状态码）。
- 三种结论：
  - `VERIFIED`：API 找到且标题匹配（与现有 `title_matches` 同一阈值 0.6），或 HEAD 最终 2xx / 3xx（记 `title_checked: false`，只说明可访问）；
  - `DEAD_OR_MISMATCH`：404 / 410、域名解析失败、arXiv 或 CrossRef 查无此条、标题不匹配；
  - `SKIPPED`：401 / 403 / 429 / 5xx、超时、连接被重置等无法判断的情况（站点拒绝机器访问不等于文献不存在），以及 URL 格式不合法的条目。
- **真实存在率** = VERIFIED / (VERIFIED + DEAD_OR_MISMATCH)；同时报告**可判定覆盖率** = (VERIFIED + DEAD_OR_MISMATCH) / 全部条目，避免大量 SKIPPED 时比率虚高。
- 输出：`--online-json PATH`（默认 build/online_citation_audit.json）与 Markdown 摘要（`--summary PATH`；环境变量 `GITHUB_STEP_SUMMARY` 存在时追加写入）。
- 请求头只用通用 User-Agent（research-citation-checker/1.0），不带邮箱、用户名或仓库信息。
- 单测用桩替换网络函数，不依赖外网。

### 3. .github/workflows/online-citation-audit.yml

- 触发：push 到 main、pull_request、workflow_dispatch。
- 作业级与步骤级都 `continue-on-error: true`，`permissions: contents: read`，不写回仓库。
- 运行 `python scripts/verify_citations.py --online --online-json build/online_citation_audit.json --summary build/online_citation_audit.md`；摘要写入 `$GITHUB_STEP_SUMMARY`；`actions/upload-artifact@v4` 上传 JSON 与 Markdown（含疑似无效 / 不匹配引用表）。
- 再跑一次 `score_research.py --online-json build/online_citation_audit.json` 并把 scorecard 一起上传，便于看到含在线存在率的评分卡（仓库里提交的 scorecard 仍是离线版本，在线存在率显示"未测"）。

### 4. scripts/build_dashboard.py → docs/index.html

- 零外部依赖：样式与脚本全部内嵌；数据以 `<script type="application/json">` 内嵌（`</` 转义），由内嵌脚本解析渲染。
- 首页顶部：总体完成度进度条、五项指标卡片、最新阶段核心可执行结论。
- 区块：评分明细（每张 WO 的论断数、等级构成、SPECULATION 占比标红、策略数、仿真通过率）；论断账本（按 WO / 证据等级 / 人群 / 状态 / 关键词筛选）；冲突裁决表（X-001 起）；人群表（6 类锁定 ID）；仿真结果摘要；报告目录。
- 报告渲染为 `docs/reports/WO-xx.html`（一个简单的 Markdown 子集渲染器：标题、列表、表格、粗体、行内代码、代码块；全部 HTML 转义），首页链接到它们，避免首页过大。
- **可执行结论的来源**：取 ROADMAP 中已 DONE 的研究工单里阶段最新的那一阶段（当前为 stage-3：WO-09、WO-10），逐条摘录第 4 章策略的标题行与"做法："原文，不改写、不新编；每条标出来自哪张 WO 的哪条策略。
- **人群筛选的依据**：一条论断与某人群关联，当且仅当报告第 3 章人群表中写着该人群 ID 的那一行引用了该论断编号，或论断原文提到该 ID。看板上写明这一规则；WO-01 至 WO-04 早于人群锁定，没有关联。
- 加 `docs/.nojekyll`，避免 Pages 用 Jekyll 处理。不改仓库 Pages 设置，开不开由用户在 Settings → Pages 选择 main / docs。

### 5. 单测（tests/）

- `tests/test_score_research.py`：迷你仓库夹具上可干净运行、口径正确（等级计数、SPECULATION 标红、未裁决冲突、策略覆盖、仿真结果按 WO 归属）；真实仓库上与 lint / check_ledger 一致（H1）。
- `tests/test_online_audit.py`：桩网络下 arXiv / CrossRef / HEAD 三条路径的三种结论、真实存在率与覆盖率计算、`--online` 不改变离线退出码（离线有错仍然返回 1，在线全死也不影响离线通过时的 0）。
- `tests/test_build_dashboard.py`：生成 index.html 与报告页成功；无外部资源（H3）；内嵌 JSON 可解析；抽出内嵌脚本跑 `node --check`（没有 node 时跳过此项，CI 的 ubuntu-latest 自带 node）。

### 是否需要仿真

不需要。本单不新增仿真；评分脚本只读取现有 sims/ 测试结果。

## 检索策略

本单不检索文献。在线验真只访问 sources/ 中已登记的 URL 与两个公开元数据接口（arXiv API、CrossRef API），且只在 GitHub Actions 中运行。
