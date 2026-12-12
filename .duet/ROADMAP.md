# ROADMAP

状态标记：`[TODO]` 待认领 · `[DOING]` 施工中 · `[DONE]` 已合并 · `[BLOCKED]` 审计两次 FAIL，未合并。
每次只认领从上到下第一张 `[TODO]`。`[STAGE_TAG: x]` 表示该单合并后打 git tag `x`。
「需仿真」= 必须在 sims/ 附带可运行仿真并通过 pytest（门禁 d）。

## 阶段 0：工程基建

- [DONE] WO-00 工程基建与门禁自检

## 阶段 1：平台分发与传播动力学

- [TODO] WO-01 推荐引擎架构解剖（TikTok vs IG）
- [TODO] WO-02 传播动力学与引爆模型（Hawkes / 复杂传染 / 回捞） · 需仿真
- [TODO] WO-03 互动信号真实杠杆率 · 需仿真
- [TODO] WO-04 流量衰减与外部算法审计 · 阶段末跨单账本复核 [STAGE_TAG: stage-1]

## 阶段 2：多维人群细分与跨圈层扩散

- [TODO] WO-05 四维用户细分框架（锁定 SEGMENT_ENUM.yaml 6 类人群 ID）
- [TODO] WO-06 分众注意力与排斥雷区
- [TODO] WO-07 种子节点与冷启动扩散（结构洞 / 饱和渗透） · 需仿真
- [TODO] WO-08 破圈机制与跨平台溢出 · 阶段末跨单账本复核 [STAGE_TAG: stage-2]

## 阶段 3：影响策略与高粘性互动工程

- [TODO] WO-09 情绪唤醒与说服边界
- [TODO] WO-10 互动工程与评论区运营
- [TODO] WO-11 公域爆款到长期心智转化 · 阶段末跨单账本复核 [STAGE_TAG: stage-3]

## 阶段 4：算法预判、反向干预与趋势引领

- [TODO] WO-12 算法预判与早期信号捕捉
- [TODO] WO-13 反向干预与算法玄学证伪 · 需仿真
- [TODO] WO-14 议程设置与模因造风框架
- [TODO] WO-15 对抗失效、反作弊与总决策矩阵 [STAGE_TAG: v1.0-final]
