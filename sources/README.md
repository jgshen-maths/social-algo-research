# sources/

每份报告对应一份 `sources/WO-xx.yaml`，`scripts/verify_citations.py` 默认离线强校验（见 .duet/STATE.md 的外网实测）。

```yaml
sources:
  - key: zhang2024hawkes          # 报告里写作 [@zhang2024hawkes]
    type: PAPER                   # PAPER | PLATFORM_DOC | CASE
    url: https://...              # 必填，http/https
    title: 原文标题               # 必填；online 模式会与页面 <title> 比对
    accessed: 2026-12-13          # 必填，抓取日期
    excerpt: "原文关键句摘录，>= 15 字符，必须是原文，不是转述"   # 必填，无摘录直接报红
```
