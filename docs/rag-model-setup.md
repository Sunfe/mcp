# 本地 RAG 模型部署与模式切换

## 1. 拉取后直接启动

默认 BGE embedding 模型已随 Git 分发到 `data/models/bge-small-zh-v1.5/`，无需另行下载、复制或执行 `relocate`。项目根目录执行：

```bash
git pull
bash start.sh rag
```

脚本创建虚拟环境、检查依赖、导入资料、补建并发布向量索引，最后启动 API。缺少 `.env` 时自动从示例创建本机配置并生成随机 `API_TOKEN`；已有配置原样保留。默认资料目录是 `raw/`，外部资料继续使用 `.env` 中的 `RAW_DIR` / `RAW_DIRS_FILE`。空资料库可以启动，放入资料并重新索引后才能检索。

系统需有 Python 3.11+、venv/pip 和 Bash。首次安装 Python 依赖仍需访问包源；这里免除的是单独下载模型的操作。完全离线安装还需准备目标平台的 wheels。默认 Python 版本过低时使用 `PYTHON=python3.11 bash start.sh rag`。Linux 使用 `.venv/bin/python`，Windows Git Bash 使用 `.venv/Scripts/python.exe`，不同系统不要复制虚拟环境。

## 2. 内置模型与配置

模型为 `BAAI/bge-small-zh-v1.5` 的 CPU ONNX embedding，通过 FastEmbed 0.9.1 将问题和资料片段转换为 512 维向量。无需独立模型服务、GPU 或模型 API Key。这不是生成答案的大语言模型；MCP 客户端取得资料后，由客户端自己的模型回答。

```text
configs/rag/bge-small-zh-v1.5.json  默认模型清单
data/models/bge-small-zh-v1.5/     8 个模型运行文件
data/models/FlagEmbedding-MIT-LICENSE
.env                             本机资料、端口和鉴权配置
```

8 个运行文件共 95,332,230 bytes（约 91 MiB），通过普通 Git 对象保存，无需 Git LFS。清单校验完整文件列表、大小、SHA256、维度及预处理参数。来源固定为 Qdrant/bge-small-zh-v1.5 的修订 `46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59`；来源和许可见 `data/models/README.md`。上游 Git LFS 属性文件不是运行资产，未包含在内，因此本打包版本的模型 key 与历史 9 文件清单不同，首次使用会重建向量。

已有 `.env` 中以下配置可以留空，也可以不写：

```dotenv
RAG_EMBEDDING_MANIFEST=
RAG_RERANKER_MANIFEST=
```

embedding 配置为空或未设置时，索引和在线检索都使用默认清单。manifest 路径及清单的 `directory` 相对路径均以项目根目录为基准，换机器或换项目路径无需重写。重排模型可选且未打包；留空时 hybrid 正常使用，rerank 请求明确降级到 hybrid。

**旧配置写了失效路径时，清空 `RAG_EMBEDDING_MANIFEST` 即可。** 非空自定义配置优先；路径不存在或模型校验失败时 RAG 启动报错。系统环境变量优先于 `.env`，必要时先 `unset RAG_EMBEDDING_MANIFEST`。

## 3. 日常使用

| 命令 | 行为 |
|---|---|
| `bash start.sh` | 默认：更新关键词索引并启动 API，不加载模型 |
| `bash start.sh reindex` | 与无参启动相同 |
| `bash start.sh rag` | 使用默认或自定义模型，更新文档和向量，发布索引并启动 API |
| `bash scripts/reindex.sh` | 只更新关键词索引 |
| `bash scripts/reindex.sh rag` | 只更新文档和向量 |
| `bash start.sh --help` | 查看用法 |

Windows PowerShell 仅索引入口为 `scripts/reindex.ps1` 或 `scripts/reindex.ps1 -Mode rag`。切换模式或修改配置前先停止旧服务。HTTP/MCP 重新索引遵循 API 启动时的模式，单独重建索引不会改变运行中服务的模式。

无参启动始终为关键词模式，即使 `.env` 保存了模型配置。首次 RAG 计算全部向量，后续复用未变化的向量。RAG 模型缺失、校验或索引构建失败时停止启动。两种模式共用资料目录清单和数据库；关键词模式不新建向量，正文变化使对应向量失效，下次 RAG 启动补齐。移除目录再索引会移除对应数据库资料，原文件保留。

直接启动 `scripts/start_api.sh` / `python -m app.main`（例如 systemd）需在服务环境设置 `RAG_ENABLED=0` 或 `1`；旧直接入口未设置时保持启用 RAG 检索的兼容行为。启用前先用 `scripts/reindex.sh rag` 准备向量。

## 4. 可选：移动或更换模型

默认使用不需要本节。自定义模型继续放在其他磁盘，通过独立 JSON 清单配置，清单必须位于模型目录外。如果将内置 8 文件复制到 `/opt/models/bge-small-zh-v1.5`，可生成绑定该目录的新清单：

```bash
source scripts/python_env.sh
"$python_bin" -m app.rag relocate \
  --manifest configs/rag/bge-small-zh-v1.5.json \
  --directory /opt/models/bge-small-zh-v1.5 \
  --output data/models/embedding.json
```

目录必须已存在且文件完整。命令核对文件大小、SHA256 和 tokenizer 配置，成功才创建清单；输出已存在时拒绝覆盖。移动目录不改变同一文件清单的模型 key。在 `.env` 设置 `RAG_EMBEDDING_MANIFEST=data/models/embedding.json` 后重启 RAG。

更换 embedding 模型需准备当前 FastEmbed 支持的 ONNX/tokenizer/config 文件、正确维度和前缀，再生成新清单；仅把名字改为 Qwen 不会转换或下载模型。模型 key 改变后需重建向量。自定义模型、生成清单和数据库继续作为本地数据忽略。

## 5. 验证与排错

启动日志应出现 `[RAG] Embedding index ready` 和 API 就绪。使用实际资料相关问题调用 MCP `search_knowledge`（`mode=hybrid`），确认 `metadata.effective_mode=hybrid`、`reasons=[]`、`covered_chunks=total_chunks`。原 `search_documents` 始终提供关键词检索。仅 `/health` 正常无法证明语义检索就绪。

关键词模式的语义请求返回 `effective_mode=lexical` 和 `rag_disabled`。模型目录或哈希错误时检查 Git 模型文件是否完整，并避免向内置模型目录放其他文件。`rag_embedding_manifest_missing` 表示非空自定义路径失效，清空配置可用默认值。检索无资料时检查 `raw/` 或外部目录配置，再运行 `bash start.sh rag`。完整验证见 [RAG 使用说明](rag-usage.md)与[测试指南](testing.md)。
