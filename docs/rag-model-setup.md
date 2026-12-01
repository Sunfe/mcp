# 本地 RAG 模型部署与模式切换

## 1. 需要准备什么

当前检索使用 `BAAI/bge-small-zh-v1.5` 的 ONNX embedding 模型，将问题和资料片段转换为 512 维向量。项目通过 FastEmbed 在 CPU 上运行模型，无需单独部署模型服务、GPU 或模型 API Key；这一步不包含生成答案的大语言模型。MCP 客户端取得资料后，可由客户端自己的模型回答。

项目已验证的一组模型文件合计 95,333,749 bytes（约 91 MiB），固定清单在 `configs/rag/bge-small-zh-v1.5.json`。不要随意替换成同名 PyTorch 权重；当前适配器读取清单绑定的 ONNX 文件。重排模型可选，初次部署把 `RAG_RERANKER_MANIFEST` 留空即可；真实资料上的重排超时仍待优化。

建议目录布局（模型目录内仅放清单列出的 9 个文件）：

```text
项目根目录/
  data/models/bge-small-zh-v1.5/   模型权重、tokenizer、config 等
  data/models/embedding.json     本机生成的 manifest，放在模型目录外
  .env                          保存 manifest 路径和资料目录配置
```

模型目录也可以放在其他磁盘。生成 manifest 时会绑定其绝对路径；迁移后重新执行 `relocate`，不直接沿用旧机器路径或虚拟环境。

## 2. 准备 Python 环境

以下命令在项目根目录执行。已存在可用 `.venv` 时跳过创建步骤。Linux 需要 Python 3.11+ 及 venv/pip 支持：

```bash
python3 -m venv .venv
source scripts/python_env.sh
"$python_bin" -m pip install -r requirements.txt -r requirements-rag.txt
mkdir -p data/models
```

Windows Git Bash 新建环境时第一行可用 `py -3.11 -m venv .venv`；后续命令相同。Windows PowerShell 使用 `.\.venv\Scripts\python.exe` 替代 `"$python_bin"`。依赖安装需要包源；完全离线机器还需提前准备适合目标系统的 wheels。当前真实运行验证在 Windows CPU，原生 Linux 的依赖兼容性和运行仍需在目标机器检查。

## 3. 准备模型文件（二选一）

### 方式 A：复制本机已验证模型

当前开发工作区已有 `data/f05-local/models/embedding-46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59/`。将该目录完整复制到目标机器的 `data/models/bge-small-zh-v1.5/`，包括隐藏文件 `.gitattributes`。若在当前工作区整理路径，Git Bash/Linux 可以执行：

```bash
mkdir -p data/models/bge-small-zh-v1.5
cp -a data/f05-local/models/embedding-46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59/. data/models/bge-small-zh-v1.5/
```

也可直接绑定现有模型目录而不复制，只需在第 4 步替换 `--directory`。这些本地模型资产不随源码仓库分发；部署新机器时需要另行传输。

### 方式 B：从固定模型仓库版本下载

项目绑定 Qdrant 的 Hugging Face ONNX 仓库及不可变修订 `46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59`。在可访问 Hugging Face 的机器上执行以下 Bash 命令；下载成功后再运行第 4 步校验。以下目标目录必须尚不存在，避免覆盖已有模型：

```bash
(
set -euo pipefail
mkdir -p data/models
mkdir data/models/bge-small-zh-v1.5
model_url='https://huggingface.co/Qdrant/bge-small-zh-v1.5/resolve/46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59'
for file in .gitattributes README.md config.json model_optimized.onnx ort_config.json special_tokens_map.json tokenizer.json tokenizer_config.json vocab.txt; do
  curl --fail --location --retry 3 "$model_url/$file" --output "data/models/bge-small-zh-v1.5/$file"
done
)
```

网络不可达时可在另一台机器下载，然后按方式 A 传输。下载失败会留下不完整目录；补齐原文件后再校验。不要绕过哈希检查或关闭 TLS 校验。模型许可及历史下载取证见 [F05 已验证模型](features/F05/usage.md#2-已验证模型与显式流程)。

## 4. 校验并生成当前机器的 manifest

```bash
source scripts/python_env.sh
"$python_bin" -m app.rag relocate \
  --manifest configs/rag/bge-small-zh-v1.5.json \
  --directory data/models/bge-small-zh-v1.5 \
  --output data/models/embedding.json
```

该命令检查完整文件列表、大小、SHA256 和 tokenizer 配置，成功才创建 manifest，输出模型 key。输出文件已存在时会拒绝覆盖；已有文件正确就直接使用，重新部署时指定新输出名并更新 `.env`。改变模型位置不改变模型 key。

在 `.env` 中填写：

```dotenv
RAG_EMBEDDING_MANIFEST=data/models/embedding.json
RAG_RERANKER_MANIFEST=
```

这里指向 JSON 清单，不是权重文件或模型目录。manifest 路径可为绝对路径或相对项目根目录；`RAW_DIR` / `RAW_DIRS_FILE` 继续使用已有资料配置。没有 `.env` 时先从 `.env.example` 创建并设置 API_TOKEN、资料目录和端口。

当前开发机器还可直接使用已有的 `RAG_EMBEDDING_MANIFEST=data/f05-local/embedding-real-20261130.json`，前提是其中的绝对模型路径仍有效。

## 5. 日常启动和索引

| 命令 | 行为 |
|---|---|
| `bash start.sh` | 默认：更新原关键词索引并启动 API，不加载模型 |
| `bash start.sh reindex` | 与无参启动相同 |
| `bash start.sh rag` | 检查 RAG 依赖与本地模型，更新文档及向量，发布索引并启动 API |
| `bash scripts/reindex.sh` | 只更新关键词索引，不启动服务 |
| `bash scripts/reindex.sh rag` | 只更新文档及向量，不启动服务 |
| `bash start.sh --help` | 查看用法 |

Windows PowerShell 的仅索引入口为 `scripts/reindex.ps1`（关键词）或 `scripts/reindex.ps1 -Mode rag`（RAG）。切换 API 模式时先停止旧服务再启动；单独重建索引不会改变已运行服务的模式。

即使 `.env` 保存了模型配置，无参启动仍是关键词模式。启动脚本覆盖本进程的 `RAG_ENABLED`，无须手动维护此开关；无效参数返回退出码 2。显式 `rag` 缺少模型配置或模型校验失败会停止，不会悄悄以关键词模式启动。首次需要计算全部向量；后续复用未变化向量，只处理新增或变化片段。

两种模式共用资料目录清单和 SQLite 文档库。关键词模式不新建向量；已存在的派生向量不会因切换模式被整库删除，内容更新或删除仍会使对应向量失效，下次 `rag` 启动补齐。移除目录再索引会移除对应数据库资料，原文件保留。

直接启动 `scripts/start_api.sh` / `python -m app.main`（例如 systemd）不会接收 `start.sh` 的模式参数，需在服务环境显式设置 `RAG_ENABLED=0` 或 `1`；旧直接入口未设置时保持启用 RAG 检索的兼容行为。启用前先运行 `scripts/reindex.sh rag` 准备向量。HTTP/MCP 的重新索引遵循 API 进程启动时的模式。

## 6. 验证

RAG 启动日志应出现 `[RAG] Embedding index ready`，随后 API 就绪。通过 MCP 调用 `search_knowledge`，`mode=hybrid`，使用实际资料相关问题；确认 `metadata.effective_mode=hybrid`、`reasons=[]`、`covered_chunks=total_chunks`。原 `search_documents` 始终提供关键词检索。

关键词模式对 `search_knowledge` 的语义请求返回 `effective_mode=lexical` 和 `rag_disabled`；这表示明确关闭 RAG。仅检查 `/health` 无法证明语义检索就绪。完整验证方法见 [F05 使用说明](features/F05/usage.md)。
