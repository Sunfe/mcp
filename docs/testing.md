# 测试与评测指南

需要 Python 3.11+ 和项目依赖；本地 RAG 集成另需 `requirements-rag.txt` 及完整本地模型。Linux 用 `.venv/bin/python`，Windows 用 `.venv/Scripts/python.exe`。以下以 `python` 表示已选好的项目解释器。

## 自动回归

```bash
python -m unittest discover -s tests -t . -v
```

该命令包含常规产品、评测及可发现的检索回归。需要单独检查检索存储、融合、构建来源、工作进程和实际 MCP 链路时：

```bash
python -m unittest discover -s tests/retrieval -t . -v
```

实际启动与模型集成较慢，显式运行：

```bash
python -m unittest tests.startup_integration -v
```

启动集成使用独立目录、数据库和端口，覆盖真实 embedding、外部目录、重启复用、更新后向量检索及关键词模式；需要目标平台支持其进程清理机制。该入口不属于默认 `test*.py` 自动发现。缺失依赖或模型时先准备环境，不能把未运行或跳过记为通过。

## 真实服务检查

使用隔离资料目录/数据库、独立端口和测试密钥进行迁移、重建、故障或更新测试。不可默认根目录 knowledge.db 就是服务当前库，先核对 DB_PATH。运行中的 WAL 数据库使用 SQLite backup 复制。

API 启动后验证实际 stdio MCP：

```bash
python scripts/check_mcp.py --query 资料中存在的关键词 -- python -u -m app.mcp_server
```

检查初始化、工具发现、文档列表和查询；零命中可能仍返回成功退出码，需核对资料与结果。此自检主要覆盖关键词入口，还需真实调用 `search_knowledge` 的 hybrid 模式，检查来源、effective_mode、reasons 和 covered_chunks/total_chunks。MockTransport、健康检查或工具可见性不代替真实调用。

## 质量与性能

[评测工具说明](../evaluation/README.md)包含 inventory、score、benchmark；[RAG 使用说明](rag-usage.md)包含 `evaluation.retrieval` 四模式评测。

每次运行保存明确命令、解释器/依赖/平台、源码及模型指纹、完整题集 SHA、语料快照、参数和原始结果。使用新的输出路径，保留失败，修复后再运行同一相关场景。判断要对应真实二元观测，例如退出码、模式无降级、向量覆盖完整、来源版本一致；不得只凭报告标题宣称通过。

质量取每题最早正式提交，预热独立；全部正式重复用于性能，失败不能被后续成功覆盖。评分绑定完整题集与语料快照；标签由人工确认，当前搜索结果不能反过来充当真值。合成好坏对照验证工具，真实 dev 用于调优，独立 holdout 用于评估，部分标签只能解释为受限召回。

基准中成功 P95、吞吐、错误/降级与冷启动分开。Python 分配峰值、父进程工作集和模型子进程 RSS 不等价，未测字段应为 null 并说明原因。函数级压测不代表 HTTP/MCP 端到端 SLA；规模、平台、质量边界见 [已知限制](known-limitations.md)。

历史真实业务结果见 [ArmPi 评测](evaluation-results.md)。
