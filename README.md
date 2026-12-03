# MCP 文档知识库

将 TXT、PDF、DOCX、DOC 资料导入 SQLite，通过 FastAPI 和 MCP 提供关键词、向量与混合检索，以及文档列表和全文读取。模型在本机 CPU 上运行，检索结果包含来源与实际执行模式，供 Codex 等客户端组织答案；服务端不运行生成式大模型。

支持单人本地知识库，以及通过 SSH 接入远端知识库。业务质量、重排延迟和规模限制见 [已知限制](docs/known-limitations.md)。

## 快速启动

需要 Python 3.11+、Bash、venv 和 pip；读取旧版 DOC 还需系统安装 `antiword`。把资料放入 `raw/`，在项目根目录运行：

```bash
bash start.sh
```

无参或 `bash start.sh reindex` 更新关键词索引并启动 API。仓库附带 small 模型，启用本地 RAG 运行：

```bash
bash start.sh rag
```

首次启动创建虚拟环境；缺少 `.env` 时生成配置和随机 `API_TOKEN`，已有配置保留。首次安装 Python 依赖可能访问包源。默认 Python 过旧时使用 `PYTHON=python3.11 bash start.sh rag`。Linux 与 Windows Git Bash 分别使用 `.venv/bin/python` 和 `.venv/Scripts/python.exe`，不要跨系统复制虚拟环境。

默认模型为 **BAAI/bge-small-zh-v1.5**（512 维），随仓库保留，开箱即可用于 RAG。进阶选项 **BAAI/bge-base-zh-v1.5**（768 维）的权重已通过 Git LFS 保存，用户端拉取后生成本机清单；本机清单不提交 Git。两者均在本机 CPU 运行，无需 GPU、模型服务或模型 API Key。

在项目根目录的 `.env` 中选择模型（以下两项只启用一项）：

```dotenv
# 默认 small；也可以留空
RAG_EMBEDDING_MANIFEST=configs/rag/bge-small-zh-v1.5.json
# 进阶 base：先完成下方下载及清单生成，再替换上一行
# RAG_EMBEDDING_MANIFEST=data/models/bge-base-zh-v1.5.manifest.json
```

进阶 base 下载：

- [模型下载：Xenova ONNX 转换版](https://huggingface.co/Xenova/bge-base-zh-v1.5/tree/71e50dc531959f9e04ebf190ea25b00261a0a186)；[原始模型说明](https://huggingface.co/BAAI/bge-base-zh-v1.5)。
- 下载 `onnx/model.onnx`（约 407 MB）及 `config.json`、`tokenizer.json`、`tokenizer_config.json`、`special_tokens_map.json`、`vocab.txt`，保留目录结构，放入 `data/models/bge-base-zh-v1.5/`。
- 本项目已使用 Git LFS 保存 base 模型。用户端先执行 `git lfs install` 和 `git lfs pull --include="data/models/bge-base-zh-v1.5/*"`，无需从 Hugging Face 重复下载。
- 按[模型部署指南](docs/rag-model-setup.md)移走 `.cache`、运行 `python -m app.rag manifest`，生成本机清单 `data/models/bge-base-zh-v1.5.manifest.json`。

`RAG_EMBEDDING_MANIFEST` 留空或未设置时使用随库 small 清单；非空自定义配置优先。选定的模型或清单缺失时 RAG 启动失败，关键词模式仍可使用。重排模型可选，hybrid 无需它。切换模型后停止旧 API，再运行 `bash start.sh rag`，自动构建并发布对应模型的向量索引。

资料更新后停止旧 API，再运行所需启动命令。只更新索引用 `bash scripts/reindex.sh`（关键词）或 `bash scripts/reindex.sh rag`（文档与向量）。已有 systemd 部署继续由 systemd 管理，并明确设置服务的 `RAG_ENABLED`。

## 外部资料与查询

在 `.env` 设置 `RAW_DIR` 可直接索引外部资料。选择多个目录时设置 `RAW_DIRS_FILE=configs/index-directories.txt`，逐行填写相对 `RAW_DIR` 的目录或绝对路径；参见 [目录清单模板](configs/index-directories.example.txt)。清单必须包含全部仍需保留的资料：移除目录后重新索引会移除其数据库记录，原始文件保留。

按示例配置，API 监听 `127.0.0.1:8016`，实际端口以部署配置为准。API 启动后另开终端：

```bash
.venv/bin/python scripts/check_mcp.py --query 资料中存在的关键词
```

MCP 的 `search_knowledge` 默认使用 hybrid；`search_documents` 保持关键词查询。RAG 查询需核对 `metadata.effective_mode`、`reasons`、向量覆盖和返回来源；健康检查或 HTTP 200 本身不能证明检索质量。

`API_TOKEN` 是知识库 API 的共享密钥，不是 Codex 登录 Token 或 OpenAI API Key。不要将密钥、原始资料或数据库提交 Git。

## 文档

- [操作说明](操作说明.md)：环境选择、资料导入、查询和评测。
- [RAG 使用说明](docs/rag-usage.md)与[模型部署指南](docs/rag-model-setup.md)：模式、模型、更新和恢复。
- [部署与 Codex 接入](docs/MCP部署与Codex接入手册.md)、[Windows 本地部署](docs/codex-windows-local.md)、[Windows SSH 接入](docs/codex-windows-ssh.md)。
- [架构与数据约束](docs/architecture.md)、[测试指南](docs/testing.md)、[评测工具](evaluation/README.md)。
- [真实资料评测](docs/evaluation-results.md)、[已知限制](docs/known-limitations.md)、[后续路线](docs/roadmap.md)。

Codex 配置模板： [Linux 本机](configs/codex-mcp-local.toml)、[SSH 别名](configs/codex-mcp.toml)、[Windows SSH](configs/codex-mcp-windows.toml)、[Windows 本机](configs/codex-mcp-windows-local.toml)。调整实际目录、SSH 地址和密钥路径；API 持续运行，MCP stdio 由客户端启动。

仓库保留代码、测试、脚本、模板、small 模型及其清单、base 配套文件与许可，base 权重通过 Git LFS 保存。本机生成的模型清单、真实 `.env`、私钥、虚拟环境、数据库、原始资料、日志和评测输出保留在本地，不提交 Git。
