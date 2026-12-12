# reports/

每张研究工单产出一份 `reports/WO-xx.md`。`scripts/lint_report.py` 会按下面的格式逐项校验。

```markdown
---
wo_id: WO-xx
title: 工单标题
stage: stage-1            # 与 .duet/ROADMAP.md 一致
date: 2026-12-13
platforms: [TikTok, Instagram]
segments: []              # WO-05 起必须列出 SEGMENT_ENUM.yaml 已锁定的人群 ID
sims: []                  # WO-02/03/07/13 必填，例如 [sims/wo02_hawkes.py]
requires_sim: false       # 其他工单如涉及机制推演可设为 true
---

## 1. 核心机制与模型拆解
- [C-WOxx-01][PAPER] 论断正文 [@引用键]
- [C-WOxx-02][SPECULATION] 推测性论断（占全部论断 <= 30%）

## 2. TikTok 与 Instagram 差异对比表
| 维度 | TikTok | Instagram |
| --- | --- | --- |

## 3. 按细分人群的分化表现
| 人群 | 表现 |
| --- | --- |

## 4. 可验证实操策略与失效边界
- [S-01] 策略
  - 验证指标：可观测指标 + 判定阈值
  - 失效条件：在什么条件下这条策略不成立（反向失效条件）

## 5. 可溯源文献与出处
- [@引用键] 文献 / 文档 / 案例名称
```

规则摘要：
- 核心论断 >= 5 条，每条带 `[PAPER|PLATFORM_DOC|CASE|SPECULATION]`；非 SPECULATION 论断必须挂 `[@引用]`。
- 与账本已有论断冲突时写 `{conflicts: C-WOyy-mm}`，并在 `contracts/CLAIM_LEDGER.yaml` 的 `conflicts` 写裁决。
- 空话词库见 `contracts/SCOPE_CONTRACT.yaml` 的 `banned_phrases`，命中即报错。
