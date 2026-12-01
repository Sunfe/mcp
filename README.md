# MCP 文档知识库

F05 本地混合检索开发入口：[使用与验证](docs/features/F05/usage.md)。新增检索支持明确降级；真实模型资源和规模验收状态见该说明。

将 TXT、PDF、DOCX、DOC 文档解析到 SQLite FTS5，通过 FastAPI 和 MCP stdio 提供文档列表、全文检索及文档读取。支持 Linux 本机 Codex、Windows 本地部署，以及 Windows Codex CLI / App 通过 SSH 访问 Linux 知识库。

已有一批文件时，从根目录的 **[操作说明](操作说明.md)** 开始：包含 Linux、MSYS2 / Git Bash、两种 WSL 运行方式，以及资料清单、索引、MCP 自检和 F00 评测。新增 F00 要求 Python 3.11+，各平台验证范围见该说明。

Windows 本地部署、后台启动、登录自启、MSYS / WSL 建立索引，以及 Codex 优先查询知识库的规则示例，见 **[Windows 本地部署说明](docs/codex-windows-local.md)**。

Linux 部署、SSH 密钥配置、Codex 接入、备份迁移与故障排查见 **[MCP部署与Codex接入手册](docs/MCP部署与Codex接入手册.md)**。

## 快速启动

在 Linux 项目根目录执行，使用 Python 3.11+（需支持 `venv` 和 `pip`）；读取旧版 `.doc` 还需要系统安装 `antiword`。

将文档放进 `raw/`，然后执行：

```bash
bash start.sh
```

需要 RAG 时执行：

```bash
bash start.sh rag
```

`start.sh` 首次运行会创建 `.venv`，支持 Linux 的 `.venv/bin/python` 和 Windows Git Bash 的 `.venv/Scripts/python.exe`。无参或 `reindex` 参数会检查基础依赖、更新原关键词索引并启动 API，即使 `.env` 保存了模型配置也不加载模型。显式 `bash start.sh rag` 才会安装 RAG 依赖、检查本地模型、增量补建并发布向量索引，随后启动 API。任一步失败即停止。首次安装依赖需要访问包源；若默认 `python3` 版本过低，可使用 `PYTHON=python3.11 bash start.sh`。按 `Ctrl+C` 停止服务；切换模式或修改配置后，停止旧进程再运行所选命令。

默认 BGE 模型已入库到 `data/models/bge-small-zh-v1.5/`，Git 拉取后无需另行下载模型或执行 `relocate`。`RAG_EMBEDDING_MANIFEST` 为空或未设置即使用内置模型；旧配置指向失效路径时清空该项。模型详情及自定义配置见 **[本地模型部署指南](docs/rag-model-setup.md)**。无需独立模型服务；CPU 本地推理。资料变化后执行 `bash start.sh rag`，有效向量会复用。只更新索引可执行 `bash scripts/reindex.sh`（关键词）或 `bash scripts/reindex.sh rag`（文档与向量）。已有 systemd 管理的 API 应继续用 systemd，并显式配置其 `RAG_ENABLED`。使用 MCP 的 `search_knowledge` 调用语义检索；原 `search_documents` 继续提供关键词检索。

文档也可以保留在外部目录，无需复制：将 `.env` 的 `RAW_DIR` 设为资料根目录。只索引部分文件夹时，再设置 `RAW_DIRS_FILE=configs/index-directories.txt`，在该文件中逐行填写需要索引的目录（相对 `RAW_DIR` 或绝对路径）。模板见 [index-directories.example.txt](configs/index-directories.example.txt)，具体规则见[部署手册第 2.3 节](docs/MCP部署与Codex接入手册.md#23-放入文档并建立索引)。每次修改清单后重新执行 `scripts/reindex.sh`。

API 默认监听 `127.0.0.1:8016`。另开终端做 MCP 协议自检：

```bash
.venv/bin/python scripts/check_mcp.py --query 资料中存在的关键词
```

## Codex 接入

将适合当前机器的模板合并到该机器的 Codex `config.toml`，调整实际路径、SSH 地址和密钥配置：

- [Linux 本机配置](configs/codex-mcp-local.toml)
- [使用 SSH 别名的配置](configs/codex-mcp.toml)
- [Windows SSH 配置](configs/codex-mcp-windows.toml)
- [Windows 本地配置](configs/codex-mcp-windows-local.toml)

本机和 SSH 模板中的服务器目录是已验证环境的示例，迁移时需要修改。API 持续运行，MCP stdio 进程由 Codex 自动启动。

## 开发验证

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## 仓库内容与本地数据

仓库保留应用代码、测试、脚本、配置模板、默认 BGE 模型及其许可和使用文档。真实 `.env`、SSH 私钥、虚拟环境、SQLite 数据库、`raw/` 原始资料、自定义模型、日志和备份均作为本地数据排除；空目录通过 `.gitkeep` 保留。

新机器克隆仓库后，将资料放入 `raw/` 即可执行 `bash start.sh`（关键词）或 `bash start.sh rag`（RAG）。首次缺少 `.env` 时自动从示例创建本机配置、生成随机 `API_TOKEN`，已有配置原样保留。使用外部资料时，在 `.env` 设置来源目录和目录清单，再重启。以后修改配置或文档后，停止旧进程，再运行同一命令。

历史方案参考保留在 `setup.md` 和 `next.md`；日常部署以本手册和当前代码为准。
