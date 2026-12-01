# F05 独立 QA 报告

2026-11-30 续办结论：第 7 节记录当前 40 源冻结版本的真实 embedding、中文重排、实际索引/激活/重启、非降级四模式消融及隔离 MCP 通过。通过限于实际功能验证范围；合成无答案误报、真实业务质量、20 GB、未测平台和 SLA 保留，F05 整体仍为 PARTIAL。下述 candidate-3 的 23 例及 39 源指纹为历史证据。

报告时间：2026-11-23 UTC（America/Los_Angeles 本地为 2026-11-22）。最终验证对象：**F05-candidate-3**。

本次结论：**在已执行的隔离功能验证范围内通过；F05 整体为 PARTIAL，不能据此签 F05 Done。** 真实 embedding、真实中文 reranker、真实业务质量、20 GB 和 SLA 尚未验证。Chat1 保留最终验收权。

## 1. 身份、范围与冻结版本

- 独立 QA 原生任务身份：`/root/f05_independent_qa`；由设计/实现 Chat2 `01a205ff-1037-7850-9cf2-7dd42bac3403` 内创建，向 `/root` 报告。QA 没有产品代码修改权。
- 实际 cwd：`D:/repo/mcp`；解释器：`.venv\Scripts\python.exe`，Python 3.11.9，`Windows-10-10.0.26300-SP0`；命令启用 `-X utf8` 和 `PYTHONDONTWRITEBYTECODE=1`。
- QA 所有权：本报告、`evaluation/f05/qa/`、`data/f05-qa-*`。产品修复由 Chat2 完成；未改 Chat1 的 feature/acceptance、生产库、raw 或开发测试，未安装依赖、提交、推送或发布。
- 最终独立用例共 **23 个**，以 **17 + 2 + 3 + 1** 四组取得最终绿色证据。不是一次联合 23 例运行。前三例 worker 用例属于第三组，由父代理在已批准的沙箱外环境执行同一 QA 编写的 harness；其余 20 例由 QA 执行。
- 四组命令均绑定相同的最终 39 个执行源码文件；每条命令前后源码与生产保护哈希一致。QA 的 13 个 Python 文件另有逐文件 SHA。

| 候选 | 执行源码数 | 源清单 SHA-256 |
|---|---:|---|
| candidate-1 | 38 | `8b98647782d04047f91c524e60091d7aa549b2f664dcdd74f2038723e50f7f44` |
| candidate-2 | 38 | `d586b4ab5a1e9bf67d1796cbf10e6da4c9b0fc74dd86d0a8c1500705291126b7` |
| candidate-3 | 39 | `f0616185efc8c675f4656b70e963e24f0f6fb9705d2c0c4ab5fdd868f225606c` |

清单哈希为排序后的紧凑 JSON `path → file SHA-256` 的 SHA-256。源码覆盖 `app/`、`evaluation/` 的执行 Python 文件，排除 QA；不是 Git commit 标识。完整路径、逐文件 SHA、环境版本、命令和前后保护信息见 `data/f05-qa-20261123-a/candidate-3-final-evidence.json`。candidate-2 原审计单独保留，文件 SHA 为 `c083998cda83ee4fe2477da2d91c1aaafcc194810a2c556a0591566f2765f659`。

candidate-2 相对 candidate-1 修改 `app/rag/candidates.py`、`app/rag/index.py`、`app/mcp_server.py`。candidate-3 相对 candidate-2 只修改 `app/rag/index.py`、`app/rag/schema.py`，新增 `app/rag/provenance.py`。历史失败没有被后续通过覆盖。

## 2. 实际执行的命令与结果

所有 recorder 命令形式为：

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:F05_QA_RUN='candidate-3'
.\.venv\Scripts\python.exe -X utf8 -m evaluation.f05.qa.record_run <label> <arguments>
```

`data/f05-qa-20261123-a/commands/<label>.json` 保存真实完整 argv、cwd、版本、退出码、耗时和前后指纹；同名 `.stdout.txt`、`.stderr.txt` 保留原始输出。

| 最终命令 label | arguments | 实际结果 |
|---|---|---|
| `candidate3-provenance-core` | `-m unittest -v evaluation.f05.qa.test_provenance evaluation.f05.qa.test_storage evaluation.f05.qa.test_ranking` | 17/17 PASS，exit 0；用例 3.756 s，recorder 4.663 s |
| `candidate3-evaluation` | `-m unittest -v evaluation.f05.qa.test_evaluation` | 2/2 PASS，exit 0；用例 3.994 s，recorder 4.983 s |
| `candidate3-worker-unsandboxed` | `-m unittest evaluation.f05.qa.test_worker -v` | 3/3 PASS，exit 0；用例 2.903 s，recorder 3.596 s；父代理批准环境执行 |
| `candidate3-mcp-isolated` | `-m unittest -v evaluation.f05.qa.test_mcp_surface` | 1/1 PASS，exit 0；用例 9.453 s，recorder 10.477 s；独立安静窗口 |
| `candidate3-evidence-audit` | `-m evaluation.f05.qa.summarize` | exit 0；独立重算题集/语料/源码绑定、质量指标、P95、吞吐和首提交选择；保留 candidate-2 审计 |
| `candidate3-qa-static-audit` | 编程 skill 的 `scripts/python/check-no-excuse-rules.py evaluation/f05/qa` | exit 0，`no violations in 13 file(s)` |

`ruff`、`basedpyright`、`pytest` 未安装，未执行这些工具，未为 QA 安装依赖；使用项目已有的 stdlib unittest。静态规则通过不等同于类型检查通过。

### 保留的历史命令

以下为真实记录，不计入最终 23 个独立用例的简单求和；同一用例在多个候选、故障排查或复测中可能重复执行。完整 argv 以各 label 的 JSON 为准。

| label | 实际退出/用例记录 | 说明 |
|---|---|---|
| `candidate1-storage-ranking` | exit 1，Ran 11 | 首版崩溃 harness 的 Windows 启动器/解释器终止问题；原失败保留 |
| `candidate1-storage-ranking-worker` | exit 1，Ran 14 | 包含沙箱 Windows Pipe 权限失败；原失败保留 |
| `candidate1-storage-ranking-evaluation` | exit 0，14 PASS | 修正 QA 崩溃 harness 后的存储/排名/评测证据 |
| `candidate1-worker-unsandboxed` | exit 0，3 PASS | 同一 QA worker harness 的批准环境验证 |
| `candidate1-mcp-surface` | exit 0，1 PASS | 首轮实际 MCP 链路 |
| `candidate1-rrf-conflict` | exit 1，1 FAIL | D-QA-01 的独立 RED |
| `candidate2-core-surface` | exit 1，17 例：15 PASS、1 FAIL、1 ERROR | QA 时间排序断言失败及 MCP 初始化超时；本次联合运行仍记失败 |
| `candidate2-evaluation-deterministic-retry1` | exit 0，2 PASS | 改为 Event 控制实际乱序，保留首错断言 |
| `candidate2-mcp-isolated-retry1` | exit 0，1 PASS | 相同 transport/deadline 的一次单独复跑 |
| `candidate2-worker-unsandboxed` | exit 0，3 PASS | 批准环境复测 |
| `candidate2-existing-regression` | exit 0，20 PASS | `-m unittest discover -s tests -v` |
| `candidate2-f00-regression` | exit 0，7 PASS | `-m unittest evaluation.test_f00_self -v` |
| `candidate2-evidence-audit` | exit 0 | 原 candidate-2 审计原件保留 |
| `candidate2-build-provenance-red` | exit 1，1 FAIL | D-QA-02 的独立 RED；保留真实 schema-v1 库和 snapshot |

父代理另报告 candidate-3 开发回归 20/20（exit 0，0.770 s）和 F00 7/7（exit 0，14.397 s），命令与上表两个回归命令相同。该轮完整输出只在 Chat2 tool transcript，未保存独立日志；本报告将其作为父方补充报告，不伪装成 QA 自行执行的原始证据，也未为补日志重复运行。

## 3. 验证行为与验收映射

PASS 限于下列实际验证行为；PARTIAL/NOT RUN 不因其他算法用例通过而升级。

| AC | 判定 | 独立证据及边界 |
|---|---|---|
| AC-01 迁移/回退 | PASS（功能范围） | 旧无 RAG 库显式迁移、重复幂等、未知版本拒绝；SQLite authorizer 注入真实建触发器失败后全部 RAG 对象回滚；真实 v1→v2 保留模型、向量、构建、active key 和代次；签名/表/触发器篡改拒绝且库 SHA 不变；ALTER 后状态更新故障完整回滚，后续可重试 |
| AC-02 真实 embedding | NOT RUN | 缺少真实模型文件和运行依赖，未生成真实语义向量；人工/恒定向量不替代模型验证 |
| AC-03 构建/恢复 | PASS（功能范围） | 35 条、批次 16，中间 16 条失败，attempts 持久为 2，重试只补缺口、无重复；第二批推理时真实子进程 `os._exit(77)`，首 16 条已提交；并发 writer 拒绝，OS 锁释放后补 19 条并把旧构建标 interrupted；新构建来源随数据库持久 |
| AC-04 变化/删除 | PASS（功能范围） | 推理时删文档及同 ID 替换正文，旧结果不写入；缺口拒绝发布；旧 FTS 文本不能召回已变更正文；未依赖 foreign_keys 自动开启 |
| AC-05 错配/损坏 | PASS（功能范围） | 修订、维度、chunk_signature 变化不复用；损坏 float32 BLOB 拒绝激活、保留旧 active；修复只重写 1 条后可切换/回切；模型资产修改/不完整、schema 不可用显式报错/降级 |
| AC-06 向量数学/持久化 | PARTIAL | 人工独立打包 float32 并在另一进程读取；期望顺序 `[3,5,4,2,6,1]`、cosine `[1,1,0.6,0,0,-1]`；并列/过滤通过。真实 embedding 召回 NOT RUN |
| AC-07 词法/中文 | PASS（功能范围） | P5-35/P5.35/P5-350/P5-36、引号/AND/危险 FTS 输入、中文/短中文、空/无结果；SQL 过滤先于 top1；普通 `usb3` 不被强制型号加权；旧回归及真实旧工具调用保留 |
| AC-08 融合 | PASS（功能范围） | 独立手算 RRF `1/(60+rank)`、稳定并列/去重/过滤、同源及跨源冲突版本拒绝；D-QA-01 RED→最终 GREEN |
| AC-09 重排/资源 | PARTIAL | 合成分数成功排序、top20 限制、输出数量/NaN/异常/timeout 保持融合顺序；实际 LocalModel spawn/Pipe supervisor 在故障 worker 下测试 timeout 回收、busy 拒绝和重启；真实中文 reranker、真实权重载入及其资源占用 NOT RUN |
| AC-10 HTTP/MCP | PASS（隔离功能范围） | 手写 JSON-RPC newline stdio 客户端→真实 MCP 进程→真实 uvicorn→隔离 SQLite；initialize、discover、新精确/中文/无命中/模型缺失/过滤，以及旧 list/search/get；缺 token 401，非法 mode/subject/limit/长度 422。reindex 只发现签名，未调用；保留一次历史初始化超时观察 |
| AC-11 来源/上下文 | PASS（功能范围） | chunk/document/正文 SHA 可核对；未知 source_info 保持 null，未补造页码；每段 4,000、总正文 16,000 字符上限并保留完整内容 SHA；非 local 上下文拒绝，不描述成已实现多用户授权 |
| AC-12 消融/R1/R2 | PARTIAL | 实际 CLI 运行 dev/holdout 四组；全部题集字节（包括未选 split）和 corpus/source/index 绑定；拒绝题集/语料漂移；Event 控制乱序首错后成，质量保留最小正式 submission_index，预热单列；重算 Recall/MRR/候选召回/P95/吞吐。三种语义请求全为词法降级，真实消融 NOT RUN |
| AC-13 独立 QA | PASS（本报告范围） | 独立身份、最终 39 源/13 QA 文件指纹、真实命令/退出码、隔离输入及失败/修复/复测俱全；没有本范围内未解决的阻断缺陷。未以此作完整 F05 验收 |
| AC-14 平台/隔离/文档 | PARTIAL | Windows 3.11.9 的隔离迁移/构建/查询/CLI 评测/备份/进程清理通过；生产保护通过。Linux、WSL、MSYS 上的实际产品运行，以及实际依赖安装/下载/真实模型 CLI index 未执行 |
| AC-15 业务质量/规模 | NOT RUN | 没有真实人工 dev/holdout、冻结质量阈值、机器预算和 SLA；未进行 20 GB 容量/资源验证。synthetic 结果不可外推 |

### 构建来源专项

candidate-2 的 `ModelSpec.chunk_signature` 只是调用者文本，未提供设计承诺的实际构建配置和解析/ingest 指纹。QA 在修复前运行真实构建并证明 `rag_builds` 缺少来源字段；candidate-3 用实际 schema-v1 原库升级验证，未用新实现的 schema 常量重新伪造旧库。

最终构建在相同 model_key 下分别读取实际加载的 settings `947/73` 和 `521/19`，source_generation 为 0/1；重新打开数据库和 SQLite backup 均读取相同的原始记录。`sources_sha256` 与 QA 独立读取的 `app/config.py`、`app/parsers.py`、`app/ingest.py` 文件 SHA 一致，不从 `chunk_signature` 推导。

来源明确限定为 `scope=build_runtime`、`chunk_origin=unknown`，不证明已有 chunks 的历史解析来源。历史 v1 构建升级后 `provenance_json` 为 null；新构建有 JSON。原始 v1 库 SHA `05cb1d5be671b32027a9d09eee3b16b01d27a9f543ab2b438899105f5db9f7dd` 保持不变，指针和原数据保存在 `data/f05-qa-20261123-a/provenance-v1-fixture.json`。

## 4. 缺陷、复测与保留的不确定性

### D-QA-01：P2，同源重复候选先去重而遗漏版本冲突（已修复）

- 位置：`app/rag/candidates.py:93` 的融合循环。旧实现先跳过同 source 内重复 chunk，导致同一 chunk_id、不同 content_sha 的第二条未触发冲突。
- 复现：`test_rrf_rejects_conflicting_versions_within_one_source_before_deduplication`；candidate-1 真实失败 `RagError not raised`，见 `commands/candidate1-rrf-conflict.stderr.txt`。
- 修复证据：先核对版本，再去重；candidate-2 和 candidate-3 同一独立回归通过。这是融合契约健壮性缺陷，不声称当前 SQL 快照曾生成冲突候选。

### D-QA-02：P2，构建未持久记录实际来源（已修复）

- 旧位置：candidate-2 `app/rag/index.py` 构建插入和 `app/rag/schema.py` 的 rag_builds 定义；当前关联位置 `app/rag/index.py:59`、`app/rag/schema.py:70`、`app/rag/provenance.py:28`。
- 复现：`candidate2-build-provenance-red`，真实完成两轮构建后断言失败：`provenance_json not found`；失败前已保存旧库、active key、构建、向量和 snapshot。
- 修复证据：candidate-3 的四项独立来源/升级/篡改/回滚用例全部通过；记录范围和历史 unknown 语义见上节。

### D-DEV-01：旧 FTS 与变更正文不一致（开发方发现并修复）

开发方曾保留初次自测失败；当前 `app/rag/candidates.py:47` 要求 FTS 正文等于当前正文。独立 source-race 用例及最终回归确认旧词不召回已更换内容。开发方最初的失败日志不在 QA 命令目录，本报告不冒称独立发现。

### O-QA-01：历史 MCP initialize 超时（P3 稳定性观察，根因未确认）

candidate-2 联合 17 例运行中，initialize 在既有 20 s deadline 内未收到响应，抛 `_queue.Empty`；服务 stderr 为空，API/MCP 都 exit 0，fixture SHA 不变。随后同一候选、同一 transport/deadline 的 **一次**单独复跑通过；最终 candidate-3 在安静窗口另一次通过。没有诊断证据确定是环境负载、启动成本或产品缺陷，也没有以通过复跑删除初始 ERROR；该观察不支持 SLA 结论。

### QA/环境故障的处理

1. 初版崩溃测试终止了 Windows venv 启动器而实际解释器短暂存活，锁仍 busy；taskkill/CIM 在沙箱内被拒。QA 改用子进程自行真实 `os._exit(77)`，保持并发 writer/已提交批次/恢复断言。最终正常测试所有子进程有界退出；未把原 harness 失败判为产品缺陷。
2. 沙箱内 `multiprocessing.Pipe()` 在 spawn 前出现 WinError 5，产品返回 `model_worker_failed`。父代理在已批准的沙箱外运行同一 QA harness，三个候选均通过。该证据验证实际 supervisor 与合成故障进程，不是实际模型推理。
3. candidate-2 R2 QA 曾依靠 0.15 s 延迟断言完成顺序，联合运行下发生时序失败。QA 改用有界 `threading.Event`，确保首次正式请求的错误等待后续请求完成，保留原首错/顺序断言；两例复测通过。原失败记录仍为 FAIL。

## 5. 评测观测与生产保护

最终合成 CLI 报告目录：`data/f05-qa-20261123-a/candidate-3/evaluation-cli-i7h1avzv/`，保留 `dev.json`、`holdout.json`、原 `demo.db`、完整 `queries.jsonl`、故意损坏的 `corpus-mismatch.db` 和 `verified-frozen-snapshot.db`。

- 冻结 corpus_id：`4e63105d45eab174dcbd61f8877cfbfbcf62a0f4f43e6ff61a939c9caecec6ed`；四组/两个 split 的 start=end。
- 完整题集 SHA：`a396744434da4dc48cdead52598ee8375f3b5c3f76b0dc1b17f3a79bf2006101`。
- 参数：K=3，candidate_limit=40，repeats=2，warmup=1，concurrency=2；dev 6 题、holdout 1 题。合成 holdout 不是实际业务 holdout。
- SQLite backup 的文件头可能与源文件不同。审计从保留原库重新执行同一 snapshot 方法，确认生成的 snapshot SHA 等于报告 corpus_id 后归档；没有把源文件 SHA 与 backup SHA 不等误报为缺陷。

| 请求模式 | dev Recall/MRR/候选 Recall | dev 无答案 FP | dev P95 ms | holdout Recall/MRR/候选 Recall | holdout P95 ms | 请求路径完成 |
|---|---|---:|---:|---|---:|---|
| lexical | 0.8 / 0.8 / 0.8 | 0 | 10.720 | 1 / 1 / 1 | 7.524 | true |
| vector | 0.8 / 0.8 / 0.8 | 0 | 8.190 | 1 / 1 / 1 | 9.253 | false，词法降级 |
| hybrid | 0.8 / 0.8 / 0.8 | 0 | 8.292 | 1 / 1 / 1 | 11.461 | false，词法降级 |
| rerank | 0.8 / 0.8 / 0.8 | 0 | 10.243 | 1 / 1 / 1 | 10.194 | false，词法降级 |

三种语义请求 dev 各 12/12、holdout 各 2/2 正式请求均降级；其分数是词法 fallback 的观测，不能写成真实语义消融通过。holdout 无无答案题，FP 指标为 null。以上 P95 是本地函数合成小样本的成功请求 P95，不是 MCP 端到端 P95 或 SLA；原始请求、错误率、吞吐、预热和资源 null/reason 在 JSON 中保留。独立审计按最小 submission_index 选质量样本、按成功延迟 nearest-rank 重算 P95，未挑后续成功覆盖首错。

各 recorder 的生产文件前后指纹，以及最终审计均一致：

| 受保护对象 | 大小 | SHA-256 |
|---|---:|---|
| 根 `knowledge.db` | 2,834,432 bytes | `a47be588b5568296bc815ffa028b1aa2dac964e13b420656ab187c1126eab22b` |
| 原 PDF `raw/DS5L1系列伺服驱动器用户手册_SC5_05_20250730_1.5.pdf` | 10,406,057 bytes | `ba2f84dff7483213799c6bc198ae1016f81a06073e30a3f58a817ba716f8def8` |
| 三个 raw 子目录 `.gitkeep` | 各 0 bytes | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |

实际 MCP 最终证据 `candidate-3/real-mcp-_mwcvg0d/surface-evidence.json`：API PID 15812、MCP PID 51676，均 exit 0；隔离数据库前后均 `f0615e135c03c1ebaf63872ce41d3c05fd94d78cfd600fb9411c5b9d721ce661`；隔离 raw 文件数 0，`reindex_called=false`。未执行生产迁移、ingest/reindex 或真实原件重建。

## 6. 文件修改、未覆盖项与交接结论

QA 新增/维护 `evaluation/f05/qa/` 下 13 个文件（support/recorder/child/fault-worker/API surface、六个独立测试模块及审计入口）、本报告和专用证据目录。来源专项新增 `test_provenance.py`，审计入口支持分别校验历史 candidate-2 与最终 candidate-3；未修改生产代码或开发测试。完整 QA 文件 SHA 见最终证据清单。

未覆盖/阻塞项：真实模型文件、精确修订/许可证/文件字节及 fastembed/numpy/onnxruntime 缺失；真实 embedding/reranker 及真实模型冷启动/内存/GPU 未执行；Linux/WSL/MSYS 产品运行、实际安装/下载命令未执行；生产重建不在授权范围；真实人工标签、20 GB 资料、质量阈值、预算和 SLA 未就绪。已加载代码和构建时源码不能证明历史 chunks 的解析来源，系统明确保留 unknown。历史 MCP 初始化超时仍有未确认根因。

**交接结论：在本次已执行的隔离功能验证范围内通过。** 两个独立发现有 RED→修复→最终 GREEN，最终 23 个独立用例四组同源通过；不把父方自测、手工向量、合成 reranker 或词法降级充作真实模型验收。AC-02/真实模型相关项及 AC-15 保持 NOT RUN/PARTIAL；请 Chat1 依 feature/acceptance 决定阶段接收，不签 F05 Done。

## 7. 2026-11-30 当前版本与真实模型续办

依据 `acceptance.md` 的 C-01 和 `artifacts/chat1-continuation-20261130.md` 继续原独立 QA 身份及所有权。保留已完成的多目录清单功能，不回退 `app/config.py`、`app/ingest.py` 或 `app/sources.py`。本轮证据根为 `data/f05-qa-20261130-a/`，不覆盖历史记录。当前执行源码自动盘点为 40 个 Python 文件，QA 文件为 21 个；完整逐文件指纹见 `continuation-final-evidence.json`。

父方冻结文件为 `data/f05-local/chat2-current-freeze-20261130.json`。QA 独立重算 40 源紧凑排序 JSON 的 SHA 为 `04906496932e424bf5492a9a925e4fb439a387b5b21911d030c40145ba4ffb19`，与父方冻结完全相同；冻结的 requirements、完整依赖清单及两个 model manifest 也逐字节相符。命令执行器原文部分返回 `D:\\repo\\mcp`，当前上下文为 `D:/repo/mcp`；动态 `__file__.resolve()` 和明确当前路径的 `samefile` 检查一致。没有以路径字面差异猜测另一份克隆，最终结论绑定实际源 SHA。

### 已执行命令与行为

命令使用 `.venv/Scripts/python.exe -X utf8 -m evaluation.f05.qa.continuation_record <label> <arguments>`；实际 argv、时间、依赖版本、退出码及前后源码/QA/生产保护指纹保存在本轮 `commands/<label>.json` 和同名 stdout/stderr 中。

| label | arguments/验证内容 | 结果 |
|---|---|---|
| `current-source-directory-rag` | `-m unittest -v evaluation.f05.qa.test_current_source` | 1/1 PASS，exit 0；用例 3.144 s，recorder 3.972 s |
| `build-sources-red` | `-m unittest -v evaluation.f05.qa.test_provenance.BuildProvenanceQA.test_actual_build_provenance_survives_reopen_and_sqlite_snapshot` | 1 FAIL，exit 1；实际持久来源缺少 `app/sources.py` |
| `build-sources-green` | 同一四源构建来源回归 | 1/1 PASS，exit 0；用例 0.057 s，recorder 0.531 s |
| `snapshot-roundtrip-v1` | 对隔离 GREEN 库执行实际 SQLite snapshot、复制、再 snapshot，比较完整文件 SHA | exit 0；两次 snapshot SHA 相同，原隔离源库 SHA 未变 |
| `prepared-harness-static-audit-v5` | 编程 skill 的 `scripts/python/check-no-excuse-rules.py evaluation/f05/qa` | exit 0，`no violations in 20 file(s)` |
| `real-model-probe-v1` | `-m evaluation.f05.qa.real_model_probe`，两个冻结 manifest，实际 LocalModel | exit 0，17.265 s；真实向量、中文分数、顺序、重启、回收通过 |
| `real-index-v1` | `-m evaluation.f05.qa.real_index --fixture .../real-fixture-v1 --embedding-manifest ...` | exit 0，4.851 s；实际 ingest/migrate/index/publish、8/8 向量、来源与快照通过 |
| `real-eval-dev-v1` | `-m evaluation.f05`，dev、两个真实 manifest、K=3、candidates=40、repeats=2、warmup=1、concurrency=1 | exit 0，23.095 s；每模式 10 次正式请求，无错误/降级 |
| `real-eval-holdout-v1` | 同配置，holdout | exit 0，19.926 s；每模式 6 次正式请求，无错误/降级 |
| `real-eval-independent-audit-v1` | `-m evaluation.f05.qa.real_evaluation_audit`，实际 dev/holdout JSON | exit 0，0.508 s；逐题/分组/最终与候选质量、首提交、P95、吞吐、绑定独立复算 |
| `real-surface-v1` | `-m evaluation.f05.qa.real_surface`，冻结隔离库与两个真实 manifest | exit 0，19.978 s；真实 HTTP/MCP、四模式、旧工具、来源/过滤/无命中和正常退出通过 |
| `current-dependency-regression` | `-m unittest discover -s tests -v` | 26/26 PASS，exit 0；用例 14.756 s，recorder 16.139 s |
| `current-f00-regression` | `-m unittest evaluation.test_f00_self -v` | 7/7 PASS，exit 0；用例 6.387 s，recorder 6.917 s |
| `current-final-static-audit` | 同一静态规则，最终 QA 目录 | exit 0，`no violations in 21 file(s)` |
| `continuation-final-audit-v1` | `-m evaluation.f05.qa.continuation_finalize` | exit 0，4.598 s；40 源、16 资产、59 包/4,163 文件、跨进程排序、保护指纹通过 |
| `current-independent-core` | `-m unittest -v evaluation.f05.qa.test_provenance evaluation.f05.qa.test_storage evaluation.f05.qa.test_ranking` | 17/17 PASS，exit 0；用例 2.041 s，recorder 2.518 s；在上述最终审计后补跑 |

目录专项调用实际 `python -m app.ingest`：两个被选根中的 8 份原创文件全部且仅索引一次，重复根被去重，未选 raw 文件被排除；执行实际 RAG migration 后，修改一份文件并取消外部根，再次实际 ingest。剩余 documents/chunks/旧 FTS/RAG lexical 各为 3，保留文档 ID；新 `ZX-77` 能召回替换正文，旧 chunk 不再返回，取消选择的编码器正文不再召回，外部原文件仍存在。不是只测试扫描器返回值。

本轮 26、7、17 是三组实际运行，不是一次联合 50 例；来源专项在 GREEN 和 core 中重复出现，不能叠加为独立新用例。core 覆盖真实崩溃/恢复、迁移升级/回滚、并发 writer、变化/删除、损坏/切换、排名/过滤、RRF 冲突和预算边界。历史 23 例保持历史归属；按后续停止追加重复验证的协调，本轮没有再启动旧 worker/evaluation/MCP 单元模块，当前真实模型流程与其历史模拟故障证据分别保留。

### D-QA-03：P2，当前目录扫描器未进入构建来源（已修复并专项复测）

父代理指出 `app/sources.py` 遗漏后，QA 扩展已有实际 build→fresh reopen→SQLite snapshot 场景的期望来源集合为四项，没有新增重复用例。`build-sources-red` 在 `test_provenance.py:59` 记录持久 JSON 仍只有 config/parsers/ingest 三项的真实失败。父代理只修正 `app/rag/provenance.py` 的模型字段和 capture 清单，未撤销目录功能；`build-sources-green` 同一测试通过。扫描器 SHA 为 `80cfca9c6b4a02759f564f49ed8906ec8df816574f175a420413fc9df410d23e`。

该测试仍使用历史合成向量 oracle 验证实际持久化，不构成真实 embedding。四源记录仍是 build runtime 来源，不证明历史 chunks 的解析来源。GREEN 命令前后 40 源及生产保护指纹一致；后续独立对照当时当前源与 GREEN 记录也一致。最终交付仍须对最终源版本重新绑定本轮真实模型结果。

### 真实模型、资产及依赖验证

原创 `real-fixture-v1` 含 8 份中文/编号/相似编号/无关资料及 8 道题（dev 5、holdout 3），标签在检索前按原创文件事实撰写；即使后续使用真实权重，资料及题集来源仍为 synthetic。不会改称真实业务 gold。

QA 对真实模型目录全量重算 16 个文件的 bytes/SHA，要求与 manifest 的完整清单相等；最终审计再次验证，并对非 LFS 文件重算 Git blob SHA-1。没有使用替代 worker、人工向量或模拟 reranker 运行本节真实流程。

| 项目 | embedding | reranker |
|---|---|---|
| FastEmbed 名称 | `BAAI/bge-small-zh-v1.5` | `BAAI/bge-reranker-base` |
| 资产仓库/修订 | `Qdrant/bge-small-zh-v1.5` / `46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59` | `BAAI/bge-reranker-base` / `2cfc18c9415c912f9d8155881c133215df768a70` |
| manifest | `data/f05-local/embedding-real-20261130.json` | `data/f05-local/reranker-real-20261130.json` |
| manifest SHA-256 | `6b80df4e041dfbe6deaf1b51a51392242eab7c1ec7f6174fa388884301fdd84f` | `c7b63091ed32fbfa0d5f73921a681094bd650d16e18f1bb692becde63a5cec8d` |
| model_key | `fcc966975d834795cb1ebba0ca5910135720002b10e0cd87a2e6e8fa2f61612b` | `8edbca03906acca2a9237d6e5b8c544c109f3da77ce94ddd677553fe11bec7ce` |
| ONNX bytes | 94,781,076 | 1,112,459,588 |
| ONNX SHA-256 | `1294ea4b6331115a353d81f96b85e8c8d7fdcc284453d5b2fab5b016230aad38` | `15b9a8c3da82eddf263df571281166e00e9308fe19d077084b642ebfcaf06d2b` |

依赖由父代理安装；QA 独立核对当前全部 59 个 installed distribution 的版本和 `dependency-inventory-20261130.json` 中 4,163 个实际文件的大小/SHA，没有安装任何依赖。真实运行使用 Python 3.11.9、FastEmbed 0.9.1、ONNX Runtime 1.32.0、CPU 后端。完整资产来源、修订和实际传输记录见父方 `model-acquisition-assets-20261130.json`，最终 QA 清单绑定其修正后的文件 SHA；不把已有文件校验耗时当作下载耗时。QA 没有亲自下载模型或取得直连 Hugging Face 成功证据；资产经 HF 镜像/ModelScope 获取，精确字节与冻结元数据相符，这个来源限制保留。

模型卡标记 MIT，伴随许可证为官方 FlagEmbedding 仓库 commit `c086741f5e117b7b8ce1745ea00b6c262f281a01` 的 `FlagEmbedding-MIT-LICENSE`；QA 确认实际文件 1,065 bytes、SHA `587a673933425dbc36ec61268d3b954051b2d3ef3c9b322ede357976055ffdd5`。原两个 HF 模型树没有独立 LICENSE 文件，未将此伴随文件冒称为从 HF LICENSE 下载。

实际 probe 产生两个非恒定、非零、全部有限的 512 维文档向量；embedding 第一调用 2.586 s，实际关闭 PID 42164、重新启动 PID 13636 后查询向量在容差内一致。中文 query 的输入 `[travel, fan]` 得分为 `[-10.195001602172852, 5.295962810516357]`；反转输入得分严格反转，相关风扇段高于无关出差段。reranker 第一调用含启动为 9.245 s；关闭后 owned children 为空。

实际 8 份原文 ingest→migrate→index→publish 后，构建 `complete`、written=8、failed=stale=0，active key 正确；重新打开库独立解包 512 维 little-endian float32 BLOB，正文 SHA、维度、有限性、L2 和 8/8 路径覆盖均通过。构建保存实际 `800/100`、generation=0 和四源 SHA。所有查询读取实际 SQLite 冻结快照，未借用生产向量或正文。

### 四组非降级消融与质量观察

冻结库 `real-fixture-v1/frozen.db` 的 corpus_id 为 `cdb33c9e5fc705f5bcf18932b24692a78dde07a6aecf202cfba71eb5ef0abeca`，完整 `queries.jsonl` SHA 为 `4f4064a38a1dae429475349cc6a5d6def29ee1b0aa54f07cf4e30e3cd69ad792`。两个 split、四模式、每次请求均绑定同一库/题集/模型/40 源；独立审计复算逐题及分组分母、候选与最终排序、最小正式 submission_index、P95 和吞吐，不调用产品评分函数。

配置：K=3、candidate_limit=40、repeats=2、warmup=1、concurrency=1。共 64 次正式请求和 8 次单列预热；八组均 requested=effective、reasons=[]、error=degraded=0。全部正式重复排序稳定。三种语义模式有真实模型调用与覆盖，不再是历史词法 fallback。

| split/模式 | Recall@3 | MRR@3 | 候选 Recall | 无答案 FP | 正式成功 | 成功 P95 ms | 成功 queries/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| dev lexical | 1 | 0.875 | 1 | 1 | 10/10 | 3.575 | 315.829 |
| dev vector | 1 | 1 | 1 | 1 | 10/10 | 30.331 | 44.020 |
| dev hybrid | 1 | 1 | 1 | 1 | 10/10 | 22.589 | 46.040 |
| dev rerank | 1 | 1 | 1 | 1 | 10/10 | 1,036.364 | 1.086 |
| holdout lexical | 0.5 | 0.5 | 0.5 | 0 | 6/6 | 3.242 | 334.653 |
| holdout vector | 1 | 1 | 1 | 1 | 6/6 | 22.115 | 46.573 |
| holdout hybrid | 1 | 1 | 1 | 1 | 6/6 | 23.109 | 46.179 |
| holdout rerank | 1 | 1 | 1 | 1 | 6/6 | 1,174.931 | 1.002 |

O-QA-02（质量观察，未冻结验收阈值）：dev 的“火星采矿机器人核聚变”无答案题在四模式均返回片段；holdout 的“海底潜艇声呐校准”在三种语义模式返回片段，词法为空。故 FP 如表，不能宣称具备可靠拒答或业务质量改善。没有为了通过而调整标签、删除无答案题或临时添加阈值；这不是已确认违反现有 top-k 接口契约的缺陷。两 split 各仅 1 道无答案题，不能外推实际误报率。P95/吞吐是小型合成库的本地 retrieve 函数时域，预热单列；不是 API/MCP 端到端 P95 或 SLA，模型子进程 RSS 仍为未采样。

### 真实 HTTP/MCP 与重启证据

实际 stdio 客户端→新 MCP 进程→实际隔离 uvicorn→冻结 SQLite/真实模型完成 initialize、发现五工具、旧 list/search/get、新四模式、实际 document/category 过滤、来源正文/SHA 及词法无命中。未调用 reindex。冷 HTTP vector 为 2.653 s、rerank 为 9.992 s；随后暖 MCP lexical/vector/hybrid/rerank 单次为 0.264/0.241/0.256/1.009 s。冷 HTTP 与暖 MCP 分开记录，没有将模型冷启动算作 MCP 热路径，也没有把单次观测称 P95。

API 与 MCP 均正常 exit 0，无强制 kill 标记；库前后 SHA 均等于 corpus_id。CLI 已退出后，新 API 模型进程中相同风扇 query 的 vector/rerank 排名均为 `[6,4,7]`，与 CLI 报告逐项相同，分数最大差为 0，验证了跨进程重新加载与快照重开后的稳定性。完整 transcript、HTTP body、stdout/stderr 和耗时保存在 `real-surface-v1/`。

### 本轮验收映射与边界

| 范围 | 本轮独立结论 |
|---|---|
| AC-02/06 真实 embedding/向量 | PASS（实际本地模型集成范围）；512 维、正文绑定、持久化/L2、真实召回和重启通过 |
| AC-03/04/05 当前索引与一致性 | PASS（已测范围）；实际 8/8 构建激活及当前 17 例来源/存储/排名回归 |
| AC-09 中文 reranker | PASS（实际本地 CPU 功能范围）；中文相关性控制、输入对齐、分数和正常回收通过；子进程内存/容量预算未测 |
| AC-10/11 隔离 MCP/来源 | PASS（本轮实际路径）；新四模式无降级、旧工具、来源、过滤、无命中和正常退出 |
| AC-12/13 四组/独立 QA | PASS（真实集成及 synthetic 评测工具范围）；冻结输入、首提交、数值复算、40 源/21 QA 文件与失败历史齐全 |
| AC-14 平台 | PARTIAL；本机 Windows Python 实测，未作 Linux/WSL 产品运行结论 |
| AC-15 业务/规模 | NOT RUN；无真实人工 gold、冻结业务阈值、20 GB 或 SLA，不以 synthetic 指标替代 |

Chat1 的亲自复核由其独立记录并签收；父方转述其另一次 surface 通过没有计入 QA 自行执行的命令或用例数。QA 不改 Chat1 验收文件。

### 保留的 QA 工具故障与保护边界

静态审查按实际版本保留：初次 18 文件通过，v2 因 QA readiness 的 `except: pass` 失败，v3 修正为记录实际连接错误后 19 文件通过；v4 因新审计入口的裸 `dict` 返回注解失败，v5 改为 `TypedDict` 后 20 文件通过；最终 21 文件审查通过。没有把 QA 自身静态问题归为产品缺陷。basedpyright 未安装且既有指令拒绝安装，LSP 未执行；没有声称 ruff/pytest/类型检查通过。

本轮所有已记录命令的源码前后及生产保护快照相等，保护扩展包含根 `.env`；QA 没有修改产品代码、开发测试、Chat1 文档、生产数据库或 raw，也没有生产 ingest/reindex、Git 写操作或其他 App 聊天消息。新增/维护文件只在 QA 所有权：本报告、QA harness 与 `data/f05-qa-*`。`continuation-final-evidence.json` 是真实流程完成后的审计；随后补跑的 core 17 例保存在独立 command 记录，并由报告交付清单补充绑定，不覆盖首次最终审计。

当前结论：**当前冻结 40 源在本轮已执行的真实本地模型、索引、四模式评测、隔离 MCP 和回归范围内通过。** 保留 D-QA-03 的实际 RED→修复→GREEN 和 O-QA-02 无答案误报观察；F05 整体保持 PARTIAL，真实人工业务题集、质量阈值、20 GB、未测平台、模型子进程 RSS 和 SLA 继续 NOT RUN。Chat1 保留最终验收权。
