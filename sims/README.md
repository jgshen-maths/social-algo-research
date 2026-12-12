# sims/

机制推演类工单（至少 WO-02、WO-03、WO-07、WO-13）必须在这里附带可运行的 Python 仿真，并有同名测试：

- 仿真：`sims/woxx_<主题>.py`
- 测试：`sims/test_woxx_<主题>.py`（由 `python -m pytest` 运行）

只用标准库或 `requirements.txt` 中列出的依赖；需要新依赖时在工单计划里说明并写入 requirements.txt。
`wo00_example_hawkes.py` 是格式范例（指数核 Hawkes 过程），不是研究结论。
