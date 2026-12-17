# STATE

<!-- 机器可读字段：协调会话据此判断能否开新任务。只改冒号后的值。 -->
STATUS: ACTIVE
LAST_DONE: WO-06
NEXT_WO: WO-07
CITATION_MODE: offline
UPDATED: 2026-12-17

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

- WO-06：论文表格里的计数与日期也要登记原文（表格行或含计数的句子），不能只写在 note；"平台不提供某指标"一律写成"本单抓取的页面中未见"；策略只用已确认后台可见的指标（TikTok 已确认：平均观看时长、完整看完比例、流量来源；未确认：跳过率、留存曲线、粉丝与非粉丝拆分），仿真里能做而创作者做不到的计算（如分层直接标准化）不写进做法；SPECULATION 检验路径依赖的数据字段要有出处；跨平台迁移的"增长型"发现（如对立群体措辞提高转发）要写明只作雷区、不作手段；观察性比较要写清最低条数与预计累积时间。
- WO-05：论断里的方法描述（如"账号核对"）和推算比例的分母也要有原文摘录；"页面未提到某项"是抓取核对结论，要写成"本单抓取的页面中未见"；仿真数值按多个随机种子给范围；SPECULATION 的检验路径必须能在已规划的数据上直接算；"适合转发"之类处理组只能在选题上不同，文案不得出现请人转发的词语；同一判定的样本下限要和判定粒度匹配（调门槛 ≥ 100 人）。使用 `SEG-*` 时注明来自个体层数据还是创作者汇总代理，引用 SEG-DRIFTER 占比时写门槛版本。
- WO-04：论断里的每个数字都要在 sources 的 excerpt 里有原文，抓取工具的转述只能写进 note，不能承载论断；两组数字口径不同（如"含已互动创作者的视频比例"与"利用占比"）时不能并列比较；策略的采样表要给出创作者做得到的最低方案（按天记录），区间速率要规定记在哪个时间点；"7 天播放"这类指标要固定记录时刻；同一种随机分组设计全项目只用一个样本量下限（每组 30 条）。
- WO-03：证据里的数字只按摘录能支持的程度写（摘录给出 75 与 −369，就只能说约 5 倍，不能说一个数量级）；其他平台数据集也要写可迁移性假设；平台规则页面要写版本与地区（美国区规则归 USDS 合资公司）；随机分组策略的主判定用处理对结果的直接效果，比值类估计只在处理足够强时作辅助；分组变量与阈值必须同一口径。
- WO-02：仿真里由设定直接决定的数值（如分支比等于扩大倍数）不能写成发现，只报告形状与条件；"不显著"不等于"没有差异"，要用等价区间；跟进类策略要随机分配，对照基线要按同样的筛选条件选；两篇论文用同一批数据时要提示证据不独立。
- WO-01：2020 年等旧官方文档描述 2026 机制时也要写可迁移性假设；策略指标必须是后台真实可见的数据（不可见的要写手动采集方式）；控制早期互动时注意中介变量。
- WO-00：工程基建单，无研究论断。门禁自检夹具在 tests/fixtures/minirepo（内容虚构，不得当作研究来源）。

## 工单日志

- WO-06 DONE 2026-12-17：分众注意力与排斥雷区，21 条论断（SPECULATION 5 条），5 条策略，无新冲突（C-WO06-06 把 C-WO02-10 的"2026 年"限定为发表年份、数据在 2025-03 至 04），附批次构成翻转与分层样本量两组仿真；审计第 1 轮 FAIL、回炉后 PASS。
- WO-05 DONE 2026-12-16：四维用户细分框架，锁定 SEGMENT_ENUM.yaml 6 类人群 ID（SEG-CREATOR、SEG-CONVERSER、SEG-SHARER、SEG-SEEKER、SEG-LOYALIST、SEG-DRIFTER，version 1），17 条论断（SPECULATION 4 条），5 条策略，无新冲突，附复测一致性、门槛敏感度、评论区构成偏差三组仿真；审计第 1 轮 FAIL、回炉后 PASS。
- WO-04 DONE 2026-12-15：流量衰减与外部算法审计，19 条论断（SPECULATION 5 条），5 条策略，冲突裁决 X-002（审计结论的时效），附分段衰减、回归均值、审计功效三组仿真；审计第 1 轮 FAIL、回炉后 PASS；阶段 1 跨单账本复核通过，合并后打 tag stage-1。
- WO-03 DONE 2026-12-14：互动信号真实杠杆率，17 条论断（SPECULATION 4 条），5 条策略，无新冲突，附混杂、阈值局部杠杆、时长偏差、诱导信号净杠杆四组仿真；审计第 1 轮 FAIL、回炉后 PASS。
- WO-02 DONE 2026-12-13：传播动力学与引爆模型，18 条论断（SPECULATION 4 条），6 条策略，冲突裁决 X-001（粉丝数），附分批试投、分支比、复杂传染、回捞四组仿真；审计第 1 轮 FAIL、回炉后 PASS。
- WO-01 DONE 2026-12-13：两平台推荐架构对比，21 条论断（SPECULATION 4 条），6 条策略，附漏斗截断仿真；审计第 1 轮 FAIL、回炉后 PASS。
- WO-00 DONE 2026-12-13：仓库结构、四项门禁、5 步 SOP、16 张工单路线图。
