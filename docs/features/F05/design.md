# F05 本地语义检索设计

- 版本：F05-design-1；2026-11-23；Chat2 `01a205ff-1037-7850-9cf2-7dd42bac3403`。
- 状态（2026-11-30）：Chat1 D-01/C-01 授权继续实现。当前40源/真实模型/依赖指纹的独立QA功能验证通过：实际嵌入、中文重排、索引激活/重启/快照、两个split四模式无降级及实际MCP。真实业务质量、20GB和原生平台验收仍待完成，最终阶段验收由Chat1处理。§2的候选和§9的网络结果为2026-11-23历史，当前证据见§10、usage.md和qa-report.md。
- 目标：现有 MCP 可调用 embedding、向量召回、混合检索、重排序流水线。
- 已知需求：约 20 GB 原件、低增量、单人优先、预留多人上下文；真实语料未整理，质量/P95/预算/联网方案未冻结。

## 1. 调研结果与依赖裁剪

实际 cwd、Python os.getcwd 和 evaluation 模块路径均为 `D:/repo/mcp`。虚拟环境 sys.executable 和团队 guide/team.json 保留旧 D 盘路径，不能据此切换检出。本轮保持 C 盘，用相对 `.venv/Scripts/python.exe`。未找到仓库或适用父目录 AGENTS.md。已读取 README、操作说明、项目方案、feature 模板、F00 acceptance、evaluation README；F00 到 F01 交接只作背景，不覆盖本次 F05 方向。

现有 documents/chunks 使用自增整数 ID；ingest 按路径/mtime/size 判断变化，更新删除并重建 chunk，source_info 为空。FTS5 是唯一召回源。旧 search_documents 对空白分词 AND 查询，逐项引用转义，无显式排序。现有回归覆盖 P5-35/P5.35/引号变体、纯文本运算符、limit。MCP 经 HTTP API，当前测试主要为 MockTransport。F00 benchmark 在只读 SQLite backup 上替换 app.search.get_conn；必须保留 R1 完整题集字节/语料绑定与 R2 首次正式提交规则。

初始环境探测（2026-11-23）：Windows Python 3.11.9、SQLite 3.45.1、i7-10510U、8 逻辑核、物理内存 34,133,594,112 bytes，探测时可用约 7.4 GB，工作卷空闲约 460.9 GB。nvidia-smi 返回 MX330 / 2048 MiB；先选 CPU，不把 GPU 当作已验证推理条件。当时numpy/torch/sentence_transformers/onnxruntime/sqlite_vec/faiss均未安装。2026-11-30已实际安装FastEmbed/ONNX/NumPy CPU依赖，详见§10；原生Linux/WSL仍未实测。

F00 仅工具阶段 PASS，F01/F02/F04 未交付。只纳入以下 F05 最小前置子任务，不宣称完整上游完成：

| 前置 | F05 最小契约 | 仍属后续 feature |
|---|---|---|
| 身份/版本 | 保留 document_id/chunk_id；内容 SHA-256、模型/索引指纹、原路径/chunk_index/source_info | F01 稳定跨路径身份、改名复制、历史文档版本、结构锚点和系统映射 |
| 更新/删除 | 同库向量、触发器即时失效、推理后事务核对源、批次提交/重跑补缺 | F02 持久任务队列、完整扫描保护、解析重试、取消及旧文档原子发布 |
| 词法候选 | 独立 FTS5 BM25 候选、引用转义、稳定顺序、过滤、编号保护 | F04 完整中文切词、领域参数字段、标题权重和质量目标 |

现有 ingest 来源扫描风险不在本次全面改造。所有迁移/故障/更新测试只用隔离库；不运行生产 ingest，不改 knowledge.db/raw。不默认新增生成服务、聊天 UI、OCR/视频、多用户鉴权或 ANN 服务。

## 2. 候选选型与资料核对状态（2026-11-23历史）

候选为 FastEmbed / ONNX Runtime CPU，embedding 优先评估 `BAAI/bge-small-zh-v1.5`（预期 512 维、512 token、MIT、权重约 0.1 GB 量级）。中文重排候选 `BAAI/bge-reranker-base`（预期 MIT、约 1 GB）；资源较小的英文备选 `Xenova/ms-marco-MiniLM-L-6-v2` 仅用于英文集成，不代替中文改善验收。这些是候选资料值，不是本轮已核实的下载字节、许可证或运行能力。

官方核对已尝试：Context7 返回月配额耗尽；web 工具与对 GitHub raw 的 curl 没返回可用正文；带错误输出的 Hugging Face 请求实际连接失败，Windows urllib/经审批的 PowerShell 读取都返回 SSL unexpected EOF。因此最终选库/模型、版本锁定和权重下载前仍必须成功取得当前官方支持表/源码、模型卡 LICENSE、远端文件清单。不得拿记忆值当已验证事实。此缺口不阻止存储、融合、故障和接口开发；真实模型集成保持 NOT RUN，直到官方资料及实际推理都有证据。

需复核的官方入口：

- https://qdrant.github.io/fastembed/examples/Supported_Models/
- https://github.com/qdrant/fastembed
- https://huggingface.co/BAAI/bge-small-zh-v1.5
- https://huggingface.co/BAAI/bge-reranker-base
- https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2
- https://pypi.org/pypi/fastembed/json

选择依据：ONNX CPU 避免默认引入 PyTorch；同库 SQLite BLOB 保持更新删除事务边界。FAISS 需另做元数据事务/Windows 适配，sqlite-vec 需核实扩展轮子与加载，Qdrant 增加服务部署，暂不选为最小切片默认。真实规模后端选型留 F09。

第一切片采用分页精确 cosine 检索，过滤后的向量总数硬上限建议 50,000，页大小 512；超限显式降级，不能截取前 50,000 冒充完整召回。512 维 float32 为 2,048 bytes/chunk，50,000 条原始向量约 102.4 MB，另有 SQLite/正文/模型/备份开销。这不是 20 GB 支持承诺。

可选依赖独立 requirements-rag.txt，冻结实际安装版本；旧查询无需安装模型包。下载前记录实际文件清单总 bytes、许可、可用空间及审批结果。仅下载公开权重，不发送真实文档，不调用付费服务。请求仅使用明确本地模型目录和 local_files_only/offline 开关；没有权重就降级，不在请求时自动联网。

## 3. 数据模型、更新与恢复

由显式 CLI migrate/index 添加 rag_* 表/触发器，API startup/查询不自动迁移生产库。

- rag_models：model_key 为模型配置+完整权重包 SHA-256 的指纹；记录模型名、包版本、dim、float32 little-endian、L2/cosine、token 上限、前缀/池化/截断处理版本、索引格式、逐文件清单。维度相同也不能视为兼容。
- rag_vectors：主键 (model_key, chunk_id)，内容 SHA-256、vector BLOB；长度/维度、有限数、非零校验，统一 L2 归一化，禁止 NaN/Inf/零向量发布。
- rag_state：schema_version、active_model_key。新模型独立构建，只有事务内核对当前全库覆盖、无失败/源变化后显式 activate；旧模型保留，回切同样核对当前覆盖，不混模型查询。
- rag_failures：按模型+chunk+内容版本记录错误类别和尝试次数，不记录正文/凭据；成功清除对应错误。模型加载失败写为整轮失败，不伪造逐块成功。

chunk DELETE/UPDATE OF content、document DELETE 触发器清理相关向量和错误；旧连接没启用外键，不能只依赖 CASCADE。查询总与当前 chunks/documents 联接，避免孤儿。已有 ID/FTS 内容不变。新文档即时可走词法，缺向量覆盖必须在响应明确报告。

索引按 ID keyset、batch=16 读取内容并计算摘要，无长写锁进行推理；BEGIN IMMEDIATE 后重读本批摘要，仅发布仍匹配的 chunk，更新/删除项跳过并报告源变化。逐批提交，重跑跳过匹配向量并重试失败项；中断保留已完成批次，旧有效向量不因新批次失败而清空。这只是 F05 嵌入补缺恢复，不是 F02 全流程任务系统。

模型目录运行期不得原地替换，启动核对指纹；模型/处理/归一化/维度变化建立新 key。迁移事务幂等、先核对旧表和 rag schema，未知版本拒绝；故障注入验证中途回滚。回滚入口为停用新 API/MCP；派生表删除只针对隔离副本或用户另行授权的已备份库。原件和旧表保留。

构建清单额外记录 chunk_size/chunk_overlap、解析器/ingest 源码 SHA 和本轮构建代次；它们不冒充 F01 的历史版本。原位内容更新使 content_sha 失效，即使 chunk_id 不变也不可复用。配置或解析器变更后，旧向量只对当前逐块内容/处理签名匹配项有效；不自动改写原 chunk，需原索引重新产出新文本后补嵌入。备份使用 SQLite backup 一并带走正文/派生索引/活动 key；模型目录和清单单独配套备份。恢复先校验权重包/模型 key/当前覆盖，再启用语义路径。

candidate3 将实际构建来源持久化到 schema v2 的 rag_builds.provenance_json，与 build id/model_key 关联：记录当次进程已加载的 settings.chunk_size/chunk_overlap、实际 app/config.py/app/parsers.py/app/ingest.py 文件 SHA-256、source_generation，明确 scope=build_runtime、chunk_origin=unknown。这不证明现存 chunk 最初使用这些设置解析，也不把用户填写的 ModelSpec.chunk_signature 当实际来源证据。显式 migrate 仅在核对已知 v1 签名及全部表/触发器 SQL 后事务升级；保留旧构建、向量和 active key，历史构建来源 NULL，不推测补写。未知/篡改 schema 拒绝，查询不自动升级。

## 4. 查询与兼容

新 `POST /api/retrieve`、MCP `search_knowledge`；旧 `/api/search`、search_documents(query, limit) 和 JSON 形状保留。新参数：query <= 2,000 字符、limit 1..20、candidate_limit 1..100、mode=lexical/vector/hybrid/rerank、category/document_id 过滤。预留 local 主体/资料域；首版只允许默认本地上下文，其他值拒绝；字段预留不等于 F10 授权。

items 保留现有 chunk/document/title/category/index/content，新增 source_path/source_info/content_sha256、模型 key、各路分数。metadata 返回 requested/effective_mode、降级原因、向量覆盖数、模型/索引版本、阶段耗时和预算。来源绑定查询快照的 chunk 内容版本；page/section 不可知不编造，不承诺历史全文读取。

查询预算校验后，在同一读取事务快照获得当前候选：

1. 词法用原转义规则、bm25/chunk_id 排序，category/document_id 在 SQL LIMIT 前过滤。最小中文策略增加独立 rag_lexical FTS5 trigram 表：迁移填充现有 chunk，INSERT/UPDATE/DELETE 触发器同步；中文连续文本拆成至多64个去重三字查询片段，OR 召回再按 BM25 稳定排序，与原字面候选去重。2字以下的中文只走现有字面策略并标记限制，不凭空扩展同义词；SQLite 不支持 trigram 时迁移拒绝并保留旧入口。此策略仍不是 F04 完整分词/参数提取。
2. 向量 query 模型必须匹配 active key；先检查过滤后数量，再 fetchmany 分页解码 float32、cosine topK；不全量加载正文/向量。缺向量/损坏单列覆盖或错误，绝不调用其他模型凑齐。
3. hybrid 各路召回 candidate_limit，以 chunk_id 去重，RRF=sum(1/(60+rank))，并列 chunk_id；保留原始分数，不直接相加 BM25/cosine。
4. 识别带字母数字的完整参数/型号 token，统一大小写和标点变体。准确完整 token 组排在不匹配组前，组内仍按融合或重排；P5-35 不得匹配 P5-350/P5-36。旧入口由原回归保护。
5. rerank 对融合 topN（初值20）成对推理，检查数量/有限数，稳定排序后再次应用编号保护；失败/超时/缺模型则保持融合原顺序并返回原因。

无答案不凭任意 cosine 阈值造拒答能力；vector/hybrid 可能产生假阳性，评测如实记录。阈值仅能在 dev 冻结后评 holdout。返回正文设总预算，截断须标记；source 哈希仍针对完整 chunk。

## 5. 超时与资源

query embedding/重排放在可终止、有限槽的独立工作进程，CPU threads=2/batch=16；父进程管理冷启动、请求超时 terminate/join、重建与关闭。每类模型最多一个进程，繁忙直接降级，不无限排队；不用 Future 超时但任由后台推理继续的假超时。

建议可配置保护预算：冷启动60s、热 query embedding10s、rerank5s；均不是已确认 SLA。缺模型立即返回原因；索引有限 batch/重试，磁盘错误回滚事务并失败退出。数据库锁有 timeout。未初始化 rag schema 的新入口只读词法降级，不建空库冒充成功。

报告区分父进程和模型子进程 RSS，无法采集的字段 null+reason；F00 当前进程峰值不能当整条管线内存。记录模型文件 bytes、SQLite/副本空间、batch/threads、扫描条数、原始时延。Linux/WSL 分环境 NOT RUN，不能由 Windows Python 结果外推。

## 6. 纵向切片与所有权申请

批准后顺序：存储迁移/触发器/模型清单与可重跑索引 → 经官方核对的本地 embedding 适配与真实权重验证 → 词法/向量/RRF/编号/有界重排 → 新 API/MCP → 四组消融与自测 → 冻结版本并在本 Chat2 创建独立 QA。

Chat2 申请：新增 app/rag/、requirements-rag.txt、tests/test_rag*.py、evaluation/f05/（不含 qa）、F05 使用说明；最小修改 app/main.py、app/schemas.py、app/mcp_server.py、.env.example、README。尽量不改 app/db.py、ingest.py、search.py/F00 核心。Chat1 独占 feature.md/acceptance.md/项目台账；QA 独占 qa-report.md、evaluation/f05/qa/ 及原始证据，产品代码只读。不覆盖他人修改，不 commit/push/发布。

## 7. 验证与独立 QA

先跑原 tests 和 F00 自测作为当前基线。新验证：迁移幂等/回滚、向量维度/零值/NaN、更新删除/推理期间变化、重试幂等、模型升级/覆盖拒绝、过滤前置、RRF 去重、近似型号干扰、实际超时进程终止及后续恢复、扫描/输入/输出资源上限。

本 Chat2 在可测产物冻结 SHA 后创建独立 QA subagent，负责 qa-report 和独立测试目录，不新建 QA App chat，不以设计者自测代替。真实 surface：隔离合成数据库、独立 API 端口、实际 uvicorn、MCP stdio 握手/发现/search_knowledge 调用和旧工具回归；MockTransport 不算真实 MCP 通过。QA 必须保留失败历史，由同一个 QA 对修复复测；Chat1 最终验收。

四组消融：BM25 lexical、vector、hybrid、hybrid+rerank，同一数据库快照/完整题集 bytes/K/过滤，报告实际 effective_mode，降级不能冒充模型成功。复用 F00 QuerySet/Ranking/metrics/first_submissions；新 runner 额外绑定全部 rag 源码/包/模型指纹。R1 保留 corpus_id+完整题集 SHA，R2 每题首正式 submission_index，首错不被后续成功替换，预热单列，全部重复计性能。

原创合成题覆盖精确编号、中文/同义、相似型号、无答案，dev/holdout 明确隔离；真实样本单列，缺标签质量 null。记录候选召回与最终 Recall@K/MRR、无答案空/非空/error、P95 原始样本、吞吐、内存范围、模型磁盘、错误/降级。表格组不暗示解析升级。

分别登记管线工具、真实 embedding、中文重排、真实质量改善、20 GB 容量与平台结论。mock 模型不能关闭真实集成缺口；合成满分不能关闭真实质量/规模缺口，不自创改善阈值。

## 8. 当前出口

design-1 已由 Chat1 D-01 接受。实现所有权以 D-01 为准，使用共享文件回报；没有跨 chat 回发授权。

## 9. D-01 实现细化（2026-11-23）

当前实现硬上限：query 2,000 字符、候选每路100、rerank20、每返回块4,000字符、返回正文总计16,000字符、embedding batch16、分页512、过滤后扫描50,000；输入模型先截头4,000字符，再由已指纹绑定的 tokenizer_config.json 截断到 manifest 指定的 <=512 token。缺失/不符 tokenizer 策略拒绝启动，不能默默采用更长上下文。

模型进程各1槽，繁忙显式降级；冷启动60s，在线嵌入10s、重排5s；索引每批60s；terminate/join2s，必要时kill/join2s。不把父进程P95/RSS当整条服务预算。索引有操作系统自动释放的文件写锁，崩溃恢复通过持久向量缺口和 interrupted 构建记录，批次失败保留错误计数。活动发布逐块复核内容和向量，不只核对数量。新词法候选还校验旧FTS正文等于当前chunk，拒绝旧FTS残留。

PyPI 官方包已可读取：FastEmbed 0.9.1，wheel 150,228 bytes，SHA-256 95042ac7f685bda6697861066d49f8b119fbde8b75ed5162bbb7e84e2dad0e1d，包许可证 Apache-2.0。该官方发行包内支持表确认 bge-small-zh-v1.5 512维/512token/MIT/约0.09GB，bge-reranker-base MIT/约1.04GB，MiniLM L6 Apache-2.0/约0.08GB；离线构造参数、rerank逐输入分数和tokenizer截断实现已核对。Hugging Face 仍连接失败，因此实际模型文件/许可文件/精确字节/修订及真实推理仍未核实。未安装依赖、未下载权重；requirements-rag.txt 暂不锁定可安装模型方案，使用说明给出资源就绪后的准确准备要求。

## 10. C-01 真实模型续作（2026-11-30）

当前保留新多目录功能的 app/config.py、app/ingest.py、app/sources.py；唯一新增产品修复为 app/rag/provenance.py 把扫描器源码纳入真实构建记录。原有独立QA先证明缺失（RED），再验证 build→reopen→SQLite backup 均包含四源（GREEN）。不改变历史构建来源的unknown含义。

已核对官方FastEmbed v0.9.1标签/源码提交4305bb4bd1d6155aaa9e21258b6255a81accf110和本地实际注册表，采用现成支持项：BAAI/bge-small-zh-v1.5 对应 Qdrant/bge-small-zh-v1.5/model_optimized.onnx，BAAI/bge-reranker-base 对应同名仓库onnx/model.onnx，无自定义注册或适配器替换。实际运行FastEmbed0.9.1、ONNX Runtime1.32.0、NumPy2.4.6、tokenizers0.23.3，59包兼容检查通过，联合固定requirements离线dry-run无需变更。实际安装文件完整哈希和59包版本另存 data/f05-local/dependency-inventory-20261130.json；requirements-rag.txt 是本次Windows3.11.9兼容版本固定文件。

两模型16项运行文件共1,229,996,127 bytes：embedding9项95,333,749 bytes，reranker ONNX子集7项1,134,662,378 bytes。清单不可变HF修订为46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59、2cfc18c9415c912f9d8155881c133215df768a70；HF镜像清单与ModelScope不同修订的副本交叉核对bytes/sha，再完整校验本地每一文件。官方模型卡/注册表MIT与实际FlagEmbedding项目MIT许可证共同归档；HF仓库无LICENSE文件，不伪造其来源。实际下载地址、镜像和官方端点区别、Git blob/LFS SHA、许可证修订/内容SHA及资源口径见usage.md§2和团队artifacts/chat2-real-model-handoff-20261130.md。系统hosts/TLS验证未修改，冷请求无网络下载。

模型清单分别为 data/f05-local/embedding-real-20261130.json、reranker-real-20261130.json。512token、右截断、两种前缀为空、CPU双线程保持已实现策略，未改写上游tokenizer配置。embedding key fcc966975d834795cb1ebba0ca5910135720002b10e0cd87a2e6e8fa2f61612b，reranker key8edbca03906acca2a9237d6e5b8c544c109f3da77ce94ddd677553fe11bec7ce。chunk_signature绑定生成时四源及800/100设置，仍由实际build provenance解释运行时来源。

实现者已在新隔离样例运行真实index --publish，5/5 complete、failed/stale/missing均0；另起CLI进程执行中文rerank检索，coverage5/5、effective_mode=rerank、reasons=[]，保留原始索引输出和检索JSON。首次查询向量约2.58秒、重排阶段约9.76秒含冷启动/验证，不能当5秒热重排预算失败或热P95。完整40源、固定requirements、实际依赖文件和模型manifest指纹在 data/f05-local/chat2-current-freeze-20261130.json。独立QA使用另行原创8文档8题，不复用实现者查询标签；最终验收仍由Chat1依据qa-report.md处理。
