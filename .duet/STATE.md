# STATE

<!-- 机器可读字段：协调会话据此判断能否开新任务。只改冒号后的值。 -->
STATUS: ACTIVE
LAST_DONE: WO-03
NEXT_WO: WO-04
CITATION_MODE: offline
UPDATED: 2026-12-14

`STATUS` 取值：`ACTIVE`（可继续）· `BLOCKED`（某单审计两次 FAIL，等待人工处理）· `COMPLETE`（WO-15 已合并）。

## 沙盒外网实测（WO-00，2026-12-12 23:45 UTC / 2026-12-13 12:45 NZDT）

在任务沙盒终端亲自执行，原样记录：

```
$ curl -sS -I --max-time 20 https://arxiv.org
curl: (56) CONNECT tunnel failed, response 403
HTTP/1.1 403 Forbidden (agent proxy: no rule or network setting allows this host)

$ curl -sS -I --max-time 20 https://doi.org
curl: (56) CONNECT tunnel failed, response 403
HTTP/1.1 403 Forbidden (agent proxy: no rule or network setting allows this host)
```

结论：沙盒不能直接访问 arxiv.org 与 doi.org（出站代理拒绝，HTTP 403）。

因此 `scripts/verify_citations.py` 默认采用 **offline（离线强校验）** 模式：每条 `[@引用]` 必须在
`sources/WO-xx.yaml` 登记 URL、抓取日期与原文关键句摘录，无摘录直接报红。
online 模式（HTTP 200 + 标题匹配）已实现并有测试，只在确认可出站的环境用 `--mode online`
或 `CITATION_MODE=online` 手动开启（GitHub Actions 的 workflow_dispatch 可选）。
后续工单如需检索文献，以能访问的检索途径为准，并在 plans 中写明来源获取方式。

## 门禁现状

- (a) lint_report.py · (b) verify_citations.py · (c) check_ledger.py · (d) pytest
- 一键运行：`bash scripts/run_gates.sh`；GitHub Actions `gates` 工作流在 PR 与 main 上运行同样四项。

## 审计教训（每单 Step 1 必读，按时间倒序追加）

- WO-03：证据里的数字只按摘录能支持的程度写（摘录给出 75 与 −369，就只能说约 5 倍，不能说一个数量级）；其他平台数据集也要写可迁移性假设；平台规则页面要写版本与地区（美国区规则归 USDS 合资公司）；随机分组策略的主判定用处理对结果的直接效果，比值类估计只在处理足够强时作辅助；分组变量与阈值必须同一口径。
- WO-02：仿真里由设定直接决定的数值（如分支比等于扩大倍数）不能写成发现，只报告形状与条件；"不显著"不等于"没有差异"，要用等价区间；跟进类策略要随机分配，对照基线要按同样的筛选条件选；两篇论文用同一批数据时要提示证据不独立。
- WO-01：2020 年等旧官方文档描述 2026 机制时也要写可迁移性假设；策略指标必须是后台真实可见的数据（不可见的要写手动采集方式）；控制早期互动时注意中介变量。
- WO-00：工程基建单，无研究论断。门禁自检夹具在 tests/fixtures/minirepo（内容虚构，不得当作研究来源）。

## 工单日志

- WO-03 DONE 2026-12-14：互动信号真实杠杆率，17 条论断（SPECULATION 4 条），5 条策略，无新冲突，附混杂、阈值局部杠杆、时长偏差、诱导信号净杠杆四组仿真；审计第 1 轮 FAIL、回炉后 PASS。
- WO-02 DONE 2026-12-13：传播动力学与引爆模型，18 条论断（SPECULATION 4 条），6 条策略，冲突裁决 X-001（粉丝数），附分批试投、分支比、复杂传染、回捞四组仿真；审计第 1 轮 FAIL、回炉后 PASS。
- WO-01 DONE 2026-12-13：两平台推荐架构对比，21 条论断（SPECULATION 4 条），6 条策略，附漏斗截断仿真；审计第 1 轮 FAIL、回炉后 PASS。
- WO-00 DONE 2026-12-13：仓库结构、四项门禁、5 步 SOP、16 张工单路线图。
