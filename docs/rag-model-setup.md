# 本地 RAG 模型部署与模式切换

## 1. 默认 small 与进阶 base

默认使用随库保留的 `BAAI/bge-small-zh-v1.5`（512 维，CPU ONNX）。其运行文件在 `data/models/bge-small-zh-v1.5/`，清单为 `configs/rag/bge-small-zh-v1.5.json`，无需额外下载或生成清单，直接运行 `bash start.sh rag`。

进阶选项为 `BAAI/bge-base-zh-v1.5`（768 维，CPU ONNX）。本项目已通过 Git LFS 保存 base 权重，用户端按第 2 节拉取模型并生成本机清单；本机清单不提交 Git。以下 Hugging Face 下载步骤作为备用获取方式，无需与 LFS 拉取重复执行。下载来源：[Xenova ONNX 转换版](https://huggingface.co/Xenova/bge-base-zh-v1.5/tree/71e50dc531959f9e04ebf190ea25b00261a0a186)，固定修订 `71e50dc531959f9e04ebf190ea25b00261a0a186`。原始模型说明与许可见 [BAAI](https://huggingface.co/BAAI/bge-base-zh-v1.5)。

以下命令在项目根目录的 Bash / Windows Git Bash 中运行。先准备 Python 3.11+ 环境（已有可用 `.venv` 时跳过创建）：

```bash
python -m venv .venv
source scripts/python_env.sh
"$python_bin" -m pip install -r requirements.txt -r requirements-rag.txt
```

Windows 可用 `py -3.11 -m venv .venv` 创建环境，Linux 可用 `python3.11 -m venv .venv`。从虚拟环境运行下载工具：

```bash
hf_bin="$(dirname "$python_bin")/hf"
"$hf_bin" download Xenova/bge-base-zh-v1.5 \
  onnx/model.onnx config.json tokenizer.json \
  tokenizer_config.json special_tokens_map.json vocab.txt \
  --revision 71e50dc531959f9e04ebf190ea25b00261a0a186 \
  --local-dir data/models/bge-base-zh-v1.5
```

Windows Git Bash 将 `hf_bin` 设为 `.venv/Scripts/hf.exe`。无法直连时，可在下载命令前设置 `HF_ENDPOINT=https://hf-mirror.com HF_HUB_DISABLE_XET=1` 使用第三方镜像；也可从下载链接手动保存相同文件。只需六个运行文件，必须保留 `onnx/model.onnx` 子目录。该权重为 406,953,171 bytes，SHA256：`5e5619f7cca7380b824d329c157dba10bee7cc00d0c139e82fdb7906051b8e4f`。

下载工具可能在模型目录内创建 `.cache`。下载完全结束后，将它移到模型目录外：

```bash
mkdir -p backups
if [ -d data/models/bge-base-zh-v1.5/.cache ]; then
  mv data/models/bge-base-zh-v1.5/.cache "backups/bge-base-download-cache-$(date +%Y%m%d-%H%M%S)"
fi
```

然后由项目程序扫描文件、计算 SHA256 并生成清单，无需手写 JSON：

```bash
"$python_bin" -m app.rag manifest \
  --directory data/models/bge-base-zh-v1.5 \
  --output data/models/bge-base-zh-v1.5.manifest.json \
  --name BAAI/bge-base-zh-v1.5 \
  --revision 71e50dc531959f9e04ebf190ea25b00261a0a186 \
  --library-version 0.9.1 --dimension 768 \
  --chunk-signature local-bge-base-v1 \
  --query-prefix '为这个句子生成表示以用于检索相关文章：'
```

输出文件必须不存在，而且必须在模型目录外；已有清单需要先备份，或换一个输出文件名。清单记录全部运行文件、512 token 上限与查询前缀；文档前缀留空。`chunk_signature` 是调用者标签，实际分块设置与源码哈希在构建索引时另行记录。生成清单后不要再向模型目录添加文件。Linux 使用 `.venv/bin/python`，Windows 使用 `.venv/Scripts/python.exe`，不要跨系统复制虚拟环境。

## 2. 配置并启动

项目通过 FastEmbed 0.9.1 的自定义注册加载 base 模型，使用 CLS 池化和 L2 归一化。无需独立模型服务、GPU 或模型 API Key；模型只生成检索向量，答案由 MCP 客户端自己的模型组织。

```text
configs/rag/bge-small-zh-v1.5.json         随库的默认 small 清单
data/models/bge-small-zh-v1.5/            随库的 small 运行文件
data/models/bge-base-zh-v1.5.manifest.json  本机生成的进阶 base 清单
data/models/bge-base-zh-v1.5/              下载的运行文件
data/models/FlagEmbedding-MIT-LICENSE
.env                             本机资料、端口和鉴权配置
```

在项目根目录的 `.env` 中选择模型；`.venv` 是 Python 虚拟环境目录，不是模型配置文件。默认 small：

```dotenv
RAG_EMBEDDING_MANIFEST=configs/rag/bge-small-zh-v1.5.json
RAG_RERANKER_MANIFEST=
```

进阶 base 下载并生成清单后，将上面的 embedding 配置替换为：

```dotenv
RAG_EMBEDDING_MANIFEST=data/models/bge-base-zh-v1.5.manifest.json
RAG_RERANKER_MANIFEST=
```

本项目已使用 Git LFS 保存 base 模型，用户端无需从 Hugging Face
重复下载。首次获取仓库或在已有工作树中更新模型时，在项目根目录运行：

```bash
git lfs install
git lfs pull --include="data/models/bge-base-zh-v1.5/*"
```

如果是首次克隆，也可以先执行普通克隆，再拉取 LFS 文件：

```bash
git clone <仓库地址>
cd <项目目录>
git lfs install
git lfs pull --include="data/models/bge-base-zh-v1.5/*"
```

确认 `data/models/bge-base-zh-v1.5/onnx/model.onnx` 已恢复为实际的大文件，
而不是只包含 `version https://git-lfs.github.com/spec/v1` 的指针文件。然后
继续执行本节前面的 `.cache` 清理和 `manifest` 生成命令。manifest 绑定本机
模型目录，保留在模型目录外，不从 Git LFS 获取，也不提交到仓库：

```bash
mkdir -p backups
if [ -d data/models/bge-base-zh-v1.5/.cache ]; then
  mv data/models/bge-base-zh-v1.5/.cache "backups/bge-base-download-cache-$(date +%Y%m%d-%H%M%S)"
fi

source scripts/python_env.sh
"$python_bin" -m app.rag manifest \
  --directory data/models/bge-base-zh-v1.5 \
  --output data/models/bge-base-zh-v1.5.manifest.json \
  --name BAAI/bge-base-zh-v1.5 \
  --revision 71e50dc531959f9e04ebf190ea25b00261a0a186 \
  --library-version 0.9.1 --dimension 768 \
  --chunk-signature local-bge-base-v1 \
  --query-prefix '为这个句子生成表示以用于检索相关文章：'
```

最后在 `.env` 选择 base 并重建索引：

```dotenv
RAG_EMBEDDING_MANIFEST=data/models/bge-base-zh-v1.5.manifest.json
```

```bash
bash start.sh rag
```

Windows Git Bash 将 `python_bin` 换成 `.venv/Scripts/python.exe`；如果项目
没有安装 Git LFS，先安装 Git LFS 后再运行 `git lfs install`。只执行普通
`git pull` 不保证下载 LFS 实体文件，遇到指针文件时重新执行
`git lfs pull --include="data/models/bge-base-zh-v1.5/*"`。

embedding 配置为空或未设置时使用随库 small 清单。非空自定义配置优先，选择 base 时不会自动下载或生成清单，也不会在缺失时自动回退 small。相对路径以项目根目录为基准；`manifest` 命令生成的 `directory` 为绝对路径，迁移模型目录时使用下文的 `relocate`。重排模型可选，留空时 hybrid 正常使用，rerank 请求明确降级到 hybrid。

系统环境变量优先于 `.env`，必要时先 `unset RAG_EMBEDDING_MANIFEST`。停止旧 API 后执行 `bash start.sh rag`：脚本检查依赖和模型、更新资料、重建并发布向量索引，然后启动 API。模型从 small 的 512 维切换为 base 的 768 维，旧向量不会复用。无需删除数据库。缺少 `.env` 时会从示例生成本机配置和随机 `API_TOKEN`。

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

模型可以放在其他磁盘，通过独立 JSON 清单配置，清单必须位于模型目录外。如果将完整六个文件复制到 `/opt/models/bge-base-zh-v1.5`，可生成绑定该目录的新清单：

```bash
source scripts/python_env.sh
"$python_bin" -m app.rag relocate \
  --manifest data/models/bge-base-zh-v1.5.manifest.json \
  --directory /opt/models/bge-base-zh-v1.5 \
  --output data/models/embedding.json
```

目录必须已存在且文件完整。命令核对文件大小、SHA256 和 tokenizer 配置，成功才创建清单；输出已存在时拒绝覆盖。移动目录不改变同一文件清单的模型 key。在 `.env` 设置 `RAG_EMBEDDING_MANIFEST=data/models/embedding.json` 后重启 RAG。

更换其他 embedding 模型需准备 FastEmbed 支持的 ONNX/tokenizer/config 文件、正确维度和前缀；未内置支持的模型需要额外注册。仅修改名称不会转换或下载模型。模型 key 改变后需重建向量。small 运行文件和默认清单继续由 Git 跟踪，base 权重通过 Git LFS 保存；本机生成的清单和数据库作为本地数据忽略。

## 5. 验证与排错

启动日志应出现 `[RAG] Embedding index ready` 和 API 就绪。使用实际资料相关问题调用 MCP `search_knowledge`（`mode=hybrid`），确认 `metadata.effective_mode=hybrid`、`reasons=[]`、`covered_chunks=total_chunks`。原 `search_documents` 始终提供关键词检索。仅 `/health` 正常无法证明语义检索就绪。

关键词模式的语义请求返回 `effective_mode=lexical` 和 `rag_disabled`。模型目录或哈希错误时核对文件是否完整，确认缓存已移走、目录内没有新增文件。`rag_embedding_manifest_missing` 表示所选清单不存在：small 应恢复随库文件；base 应先下载并生成清单，或修正配置路径。检索无资料时检查 `raw/` 或外部目录配置，再运行 `bash start.sh rag`。完整验证见 [RAG 使用说明](rag-usage.md)与[测试指南](testing.md)。
