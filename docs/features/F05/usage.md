# F05 本地检索使用与验证

状态（2026-11-30）：独立 QA 已通过真实本地embedding/中文重排、8文档多目录导入及索引激活、进程重启/快照恢复、两个split四模式非降级消融、实际HTTP/MCP；当前40源码/完整模型/59包文件哈希审计也已通过。详细结果见 qa-report.md。20GB、真实业务标签/阈值及原生Linux/WSL验收仍待完成。F01/F02/F04/F06 仍保留各自完整范围。

## 一键启动

2026-12-01 已将本地 RAG 接入 `start.sh`，默认 BGE 模型随 Git 分发到 `data/models/bge-small-zh-v1.5/`。`bash start.sh` 或 `bash start.sh reindex` 默认启动原关键词检索；`bash start.sh rag` 才启用 RAG。拉取后无需单独下载模型或运行 `relocate`；缺少 `.env` 时自动创建本机配置和随机 Token，已有配置保留。完整说明见 [本地模型部署指南](../../rag-model-setup.md)。默认模型配置可留空：

```dotenv
RAG_EMBEDDING_MANIFEST=
RAG_RERANKER_MANIFEST=
```

embedding 配置为空或未设置时，自动使用 `configs/rag/bge-small-zh-v1.5.json`，其模型目录相对于项目根目录解析。非空配置优先，旧配置写了失效路径时清空该项即可。无参启动仍不加载模型。RAG 模式下 `search_knowledge` 默认使用 hybrid；重排可选且未打包，已知真实资料重排超时问题仍保留。新机器需安装对应平台的 Python 依赖，不能复制其他系统的虚拟环境。

日常 RAG 启动和资料变更后的操作相同：停止旧前台服务，再运行 `bash start.sh rag`。启动会检查依赖，在导入前探测 embedding 模型，按现有 `RAW_DIR` / `RAW_DIRS_FILE` 导入，自动迁移 RAG 表、补建缺失或过时向量，覆盖完整后发布，再启动 API。首次建向量较慢；未变化的向量不会重新计算。安装依赖可能访问包源；本地推理不发送正文或自动下载模型。自定义 manifest 错误或模型检查失败会停止；导入或向量构建失败也不会继续启动 API。

默认关键词模式不安装 RAG 推理依赖、不加载 manifest，也不补建向量。需要独立更新关键词索引时执行 `bash scripts/reindex.sh`，向量同步用 `bash scripts/reindex.sh rag`；Windows PowerShell 对应 `scripts/reindex.ps1` 和 `scripts/reindex.ps1 -Mode rag`。HTTP/MCP 重新索引遵循 API 启动时所选模式。仅配置 reranker 不足以启用语义检索。直接运行 `python -m app.ingest` 仍只更新文档。

API 启动后，MCP 使用 `search_knowledge`（默认 `mode=hybrid`）；原 `search_documents` 保持关键词检索。关键词启动模式下，语义请求明确返回 `effective_mode=lexical` 和 `rag_disabled`，即使库里已有向量也不使用模型。RAG 模式检查 `metadata.effective_mode`、`reasons` 和 `covered_chunks`，不要仅凭服务健康检查判断向量就绪。启用目录清单后必须保留所有希望查询的目录；移除目录再索引会移除对应数据库记录，原始文件不会删除。

启动检查覆盖两个外部目录、真实 embedding、RAG 重启复用向量、HTTP 更新后向量检索，以及默认/显式关键词模式忽略无效模型配置、已有向量和继承的环境开关。复现命令为 `.venv/Scripts/python.exe -m unittest discover -s tests -p startup_surface.py -v`；使用独立目录/数据库/端口，证据写入 `data/startup-surface-*`，当前测试进程清理使用 Windows `taskkill`。原生 Linux/WSL 未在本次运行。

## 1. 解释器与隔离样例

当前实测 Windows Python 3.11.9，PowerShell 和 Git Bash 调用同一 Windows 解释器。工作目录 D:/repo/mcp。Linux 原生使用 .venv/bin/python，WSL 调 Windows 与 WSL 原生须分别部署/验证，当前均 NOT RUN；不要复制 Windows venv 到 Linux。

```bash
PY=./.venv/Scripts/python.exe
"$PY" -m evaluation.f05.prepare_demo --output-directory data/f05-demo-new
"$PY" -m app.rag search 'P5-35' --database data/f05-demo-new/demo.db --mode lexical
"$PY" -m app.rag search '如何排查电机过热' --database data/f05-demo-new/demo.db --mode hybrid
"$PY" -m evaluation.f05 --database data/f05-demo-new/demo.db --queries data/f05-demo-new/queries.jsonl --k 3 --warmup 1 --repeats 3 --output data/f05-local/dev-new.json
"$PY" -m evaluation.f05 --database data/f05-demo-new/demo.db --queries data/f05-demo-new/queries.jsonl --split holdout --k 3 --output data/f05-local/held-new.json
```

输出目录/报告必须使用新名称。样例为原创 synthetic，有 dev/holdout，不能替代 real 标签；没有附带假生产模型。hybrid 在没有模型时明确 effective_mode=lexical 和原因。四模式报告中 requested_path_complete=false 的组不是向量或重排集成通过；质量对应实际降级路径。

## 2. 已验证模型与显式流程

已实际安装 FastEmbed 0.9.1、ONNX Runtime 1.32.0、NumPy 2.4.6、tokenizers 0.23.3，使用 CPUExecutionProvider。requirements-rag.txt 固定本次兼容版本；与 requirements.txt 联合离线 dry-run 显示无需变更，59 个已安装包的兼容检查通过。完整版本/实际安装文件 SHA 保存在 data/f05-local/dependency-inventory-20261130.json；这不是 Linux 依赖锁验证。安装入口为 `uv pip install --python .venv/Scripts/python.exe -r requirements.txt -r requirements-rag.txt`。模型文件另行获取，请求时不下载模型，正文和查询仅在本地推理。

官方 FastEmbed v0.9.1 源码提交 4305bb4bd1d6155aaa9e21258b6255a81accf110 的注册表支持下列模型。完整资产绑定在 data/f05-local/embedding-real-20261130.json 和 reranker-real-20261130.json：

| 模型 | 绑定的 Hugging Face 不可变修订 | 实际运行文件 |
|---|---|---|
| BAAI/bge-small-zh-v1.5，512维 | Qdrant/bge-small-zh-v1.5：46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59 | 9文件，95,333,749 bytes；model_optimized.onnx 为94,781,076 bytes，SHA256 1294ea4b6331115a353d81f96b85e8c8d7fdcc284453d5b2fab5b016230aad38 |
| BAAI/bge-reranker-base | BAAI/bge-reranker-base：2cfc18c9415c912f9d8155881c133215df768a70 | ONNX运行子集7文件，1,134,662,378 bytes；onnx/model.onnx 为1,112,459,588 bytes，SHA256 15b9a8c3da82eddf263df571281166e00e9308fe19d077084b642ebfcaf06d2b |

本机系统 hosts 将 huggingface.co 映射到127.0.0.1。实际未改系统配置：HF仓库清单由 hf-mirror.com 获取，主体文件通过 ModelScope 上的不可变副本取得并逐一核对 HF镜像清单的 bytes、LFS SHA256或Git blob SHA1，再记录实际 SHA256。ModelScope 对应修订分别为677b527935023b31f309ecb027745526aa5f680f、313e6ba57eab108a5b2e9e3c6810840755528349；它们与HF修订不同。没有关闭TLS校验。精确16项清单/下载地址/最终端点/耗时见 model-acquisition-assets-20261130.json；大重排权重的实际完整下载另见 reranker-modelscope-full.log，37.245879秒。后续16.1886秒是校验/补齐窗口，其中重排权重3.699秒为校验时间，不是下载时间。未下载冗余Torch/safetensors权重。

模型卡和官方注册表标注MIT。两份HF清单均没有LICENSE文件；实际MIT许可证是配套保存的官方 FlagOpen/FlagEmbedding LICENSE，提交c086741f5e117b7b8ce1745ea00b6c262f281a01、Git blob360931513aa6c02f933a403202afa99ac2c5bc88，1,065 bytes、SHA256 587a673933425dbc36ec61268d3b954051b2d3ef3c9b322ede357976055ffdd5，位于 data/f05-local/FlagEmbedding-MIT-LICENSE。来源明确为代码/模型项目许可证，不声称来自HF仓库。完整取证见团队 artifacts/chat2-real-model-handoff-20261130.md。

离线适配器要求 fastembed 包的实际版本等于 manifest.library_version。当前核对的接口为0.9.1；运行证据不能只引用版本名。模型目录应有完整 ONNX/tokenizer/config 文件，tokenizer_config.json 的实际有限 max_length/model_max_length 最小值等于 manifest.max_tokens（<=512）、右侧截断。模型目录不可含链接/reparse point，不可运行期原地替换，manifest 必须在目录外。

在新隔离样例上使用现有清单；命令仍要求显式数据库。创建新的模型清单可用 manifest 命令并指定新输出路径，不能覆盖现有证据：

```bash
"$PY" -m app.rag migrate --database data/f05-demo-new/demo.db
"$PY" -m app.rag index --database data/f05-demo-new/demo.db --manifest data/f05-local/embedding-real-20261130.json --publish
export RAG_EMBEDDING_MANIFEST="$(pwd -W)/data/f05-local/embedding-real-20261130.json"
export RAG_RERANKER_MANIFEST="$(pwd -W)/data/f05-local/reranker-real-20261130.json"
"$PY" -m app.rag search '如何排查电机过热' --database data/f05-demo-new/demo.db --mode rerank
```

manifest 记录完整文件 bytes/SHA，key 含模型、包、预处理、维度、归一化、分块签名和格式。本地 manifest 只是绑定，不证明填写的官方 revision/许可已核实；归档官方资料与实际模型文件证据后才有真实集成结论。无文件/包/许可时不使用mock补齐。

配置环境变量 RAG_EMBEDDING_MANIFEST、RAG_RERANKER_MANIFEST 为绝对文件路径后重启 API；PowerShell 使用 `$env:RAG_EMBEDDING_MANIFEST='绝对路径'` 等语法。评测支持显式 --embedding-manifest/--reranker-manifest，不旁路使用生产向量。重排 manifest 用 --reranker，dimension=1。本次两种前缀均为空，符合已核对的FastEmbed支持项，且显式进入模型指纹；未用评测结果调前缀。迁移/索引改变DB字节，因此索引前生成的旧corpus_id题集不可直接用于新库评测；必须核对原始标签和正文后重新冻结语料/完整题集。

## 3. 新 API / MCP

旧 list_documents/search_documents/get_document/reindex_documents 保持签名和默认行为。新增 MCP search_knowledge(query,limit=5,mode='hybrid',category=None,document_id=None)，经鉴权的 POST /api/retrieve；MCP 参数不提供任意用户/域授权。

mode 可为 lexical/vector/hybrid/rerank；JSON 响应返回 items 和 metadata。必须读取 requested_mode/effective_mode、reasons、模型key、coverage、source_generation 和阶段耗时；缺模型/索引、向量损坏、超扫描量、繁忙/超时均不隐藏为空成功。vector 覆盖不全时以词法补充并标注，重排失败保持融合顺序。没有相关性阈值，向量非空不等于“有答案”。

来源包含 source_path、source_info（未知为null）、内容SHA和chunk/document/index。正文单块截4,000，总16,000，truncated明确；SHA针对完整当前chunk。不能把路径和chunk序号当PDF页码。短于3字的中文只走旧字面召回并标 short_chinese_query，trigram策略不承诺完整分词。

隔离 MCP 测试启动 API 时必须显式设置 DB_PATH 指向样例库、RAW_DIR 指向独立空目录、独立端口/测试token；不要调用 reindex。真实 stdio→HTTP→检索与开发单元测试分别记录。

## 4. 更新、恢复与回退

migrate 只对显式已存在数据库运行，事务创建派生表/触发器，重复执行核对实际 schema/触发器；查询不自动迁移。测试迁移只用隔离样例或 SQLite backup 副本；本次没有迁移生产 knowledge.db。

当前 schema v2 为每轮新构建写入 rag_builds.provenance_json：实际加载的 chunk_size/chunk_overlap、config/parser/ingest/sources四个源文件SHA、source_generation，以及 scope=build_runtime、chunk_origin=unknown。它记录本轮运行环境，不证明旧chunk的历史解析设置。SQLite backup会包含该记录；模型清单中手填chunk_signature不能替代它。已知v1库须显式migrate，只有旧签名及所有表/触发器SQL完整匹配才事务升级，旧构建来源保持NULL，向量/active key保留；篡改或未知版本拒绝，失败回滚。

正文更新/删除使向量失效，新查询复核当前内容哈希；旧FTS残留也不作为新词法候选。索引按batch16补缺，逐批提交，失败表记录原因/次数，重跑跳过有效项。崩溃后旧 running 标为interrupted；缺口由逐块内容/向量校验枚举，状态complete/partial/failed明确。相邻 .rag-lock 为OS自动释放写锁，文件保留是正常状态；不要在活跃写入时删除它。

新模型独立key构建；index --publish 或 activate --model-key 只有全库当前内容覆盖且向量格式有效才切换active，失败保留旧key。正文变化后旧key也可能不完整，必须检查降级信息。完整F02来源扫描/解析任务恢复未在此交付。

备份用SQLite backup，正文/向量/模型清单和active在同一库；另配套备份模型目录及外部manifest。恢复后验证文件key/内容覆盖再启用。回退为停用新入口/回旧服务，旧表未改；删除派生表只针对已确认隔离库或另行授权的备份库，不删除raw。

## 5. 资源与验证口径

过滤后向量<=50,000、每页512、候选<=100、重排<=20；超过扫描量显式降级，绝不截前N。512维原始向量每条2,048 bytes，非整个内存预算。模型各一个进程/一个运行槽，CPU threads2，冷启动60s/在线嵌入10s/重排5s/索引批60s，失败terminate/join2s再kill/join2s；繁忙不排无限队列。它们是防护值，不是SLA。

评测冻结DB后四模式使用同一corpus_id与完整题集SHA，额外绑定全部执行源码/模型/配置；任何DB变化必须重新人工核对标签/绑定，不能只替换哈希。首正式submission_index决定质量，预热独立，全部重复计性能。报告含候选与最终指标、成功P95/吞吐、error/degraded、原始请求。父进程Python内存与生命周期峰值不包含模型子进程，子进程RSS未采集为null+reason。

当前构建来源还包含 app/sources.py 的 SHA，保留 RAW_DIRS_FILE 多目录扫描功能；独立QA已有实际双目录导入/更新/移除和四源构建溯源RED→GREEN记录。

本轮原创8文档/8题仅用于synthetic功能验证：K=3、每split四模式、warmup1/repeats2/concurrency1，dev每模式10次、holdout每模式6次，64次正式请求零错误/降级。lexical的dev Recall/MRR为1/.875，holdout为.5/.5；三种语义模式两split均为1/1。每split仅1个无答案问题：dev四模式均误报，holdout只有lexical为空，三语义模式仍误报；没有拒答能力或业务质量改善验收结论。

真实服务首次HTTP向量2.653秒、首次重排9.992秒（embedding已热、reranker冷）；后续MCP四模式约.264/.241/.256/1.009秒是暖调用。消融正式请求P95详见独立报告，不能混称冷启动或SLA。模型子进程RSS未采样，字段明确为null/not_sampled，不以父进程峰值替代。

已知缺口：真实人工dev/holdout、业务阈值、20GB规模、原生Linux/WSL、静态类型/ruff工具。最终独立QA结论以qa-report.md为准；合成测试不能关闭真实业务质量和规模缺口。
