# 架构与数据约束

## 数据流与模块

```text
raw/ 或外部资料目录
  → 解析、分块 → SQLite 文档及 FTS5
  → 可选：本地 embedding → 同库向量、构建与发布
  → FastAPI → MCP stdio → Codex 等客户端
```

服务返回片段与检索元数据，客户端模型组织答案。默认 CPU ONNX embedding 通过 FastEmbed 运行；向量存于 SQLite BLOB，分页精确 cosine 扫描，未部署 ANN 或生成模型服务。

| 模块 | 职责 |
|---|---|
| `app/sources.py`、`ingest.py`、`parsers.py` | 资料目录、导入、解析与分块 |
| `app/db.py`、`search.py` | 文档/片段、旧 FTS5 关键词入口 |
| `app/rag/schema.py`、`index.py`、`locking.py` | 派生表、迁移、构建、发布及写锁 |
| `app/rag/assets.py`、`models.py`、`provenance.py` | 模型文件、契约与构建来源 |
| `app/rag/candidates.py`、`retrieve.py` | 召回、融合、重排与降级 |
| `app/rag/inference.py`、`runtime.py` | 有限槽本地模型进程及超时回收 |
| `app/main.py`、`mcp_server.py` | HTTP 与 MCP 接口 |
| `evaluation/`、`evaluation/retrieval/` | 清单、评分、基准与四模式消融 |

## 身份、索引与一致性

保留现有整数 `document_id` / `chunk_id`。文档更新可能重建片段，因此这些 ID 不承诺跨路径、跨版本稳定。向量绑定模型 key、chunk ID 和内容 SHA-256；内容变化即使没有改变 ID，也不能复用旧向量。

模型 key 包含完整运行文件列表及 SHA、包版本、维度、前缀、截断/归一化和处理格式。同维度不代表兼容；模型目录不能运行时原地替换。向量使用 little-endian float32、L2 归一化，发布前拒绝维度/长度错误、NaN、Inf 和零向量。

`rag_models` 保存模型规格；`rag_vectors` 保存版本绑定的向量；`rag_state` 保存 schema 与活动模型；`rag_failures` 保存错误类别/次数；`rag_builds` 保存构建状态与来源。片段正文更新/删除和文档删除触发向量失效，不能依赖旧连接未启用的外键级联。查询联接当前文档和片段并核对内容，拒绝孤儿向量及旧 FTS 正文残留。

索引按 ID 分页，每批 16 条，在写事务外推理；提交前重读内容摘要，只写仍一致的片段。批次独立提交，中断保留已完成项，重跑补缺并重试失败；操作系统文件锁防止并行写入，遗留锁文件本身不等于活跃锁。旧 running 构建恢复时标为 interrupted。

新模型独立构建；`index --publish` 或 `activate` 在事务内逐块验证当前全库覆盖及向量有效性后才切换活动 key。失败保留旧活动 key，但源内容变化也可能令旧 key 覆盖不全，查询必须披露该状态。

schema v2 的 `provenance_json` 记录实际加载的分块配置、config/parser/ingest/sources 四个源码 SHA 和 source_generation，语义为 `scope=build_runtime`、`chunk_origin=unknown`。它不证明旧片段最初如何解析，手填的 chunk_signature 也不能替代实际构建来源。已知旧 schema 仅在完整签名与表/触发器结构匹配时事务升级；历史来源保持 null，未知或篡改 schema 拒绝。查询不自动迁移数据库。

备份使用 SQLite backup 保持正文、向量、活动模型和构建记录一致，另备份模型目录与清单。恢复先核对模型 key、文件和内容覆盖。迁移、故障和回退验证使用隔离数据库。

## 检索与接口契约

旧 `POST /api/search` 和 MCP `search_documents` 保持关键词行为。`POST /api/retrieve` 和 MCP `search_knowledge` 支持 lexical、vector、hybrid、rerank，默认 hybrid。查询最长 2,000 字符，limit 为 1–20，每路候选为 1–100；category/document_id 在候选 LIMIT 前过滤。subject/domain 仅接受 local，不表示已经实现多用户授权。

1. 词法候选使用转义查询、FTS5 BM25 与稳定 chunk ID 排序。独立 trigram 表同步中文片段；连续中文拆为至多 64 个去重三字片段，OR 召回。短于三字的中文仅保留字面策略并标记限制。
2. 向量查询必须匹配活动模型，按页解码并做精确 cosine top K；过滤后超过 50,000 条时明确降级，不截取前一部分伪装完整召回。
3. 混合检索按 chunk ID 去重，以 RRF 累加 `1 / (60 + rank)`，并列按 chunk ID 排序。融合前核对内容版本；不直接相加 BM25 与 cosine。
4. 型号/参数 token 归一化大小写与标点；完整匹配组优先，防止 P5-35 与 P5-350/P5-36 混淆。这不保证所有相似型号问题正确。
5. 重排最多处理 20 个融合候选，校验数量与有限分数，再应用编号保护；缺模型、繁忙、错误或超时保持融合顺序并返回原因。

响应含 requested/effective mode、降级原因、模型 key、覆盖数、source_generation 和耗时。来源包括 path、source_info、chunk/document/index 和完整内容 SHA；未知页码/章节不编造。正文每块最多 4,000 字符、总计 16,000 字符，截断显式标记，SHA 仍针对完整片段。向量非空不等于问题有答案。

## 资源与隐私

每类模型一个进程、一个槽，繁忙立即降级。默认 CPU 两线程、向量分页 512；冷启动 60 秒、在线 embedding 10 秒、重排 5 秒、索引批次 60 秒为防护预算。超时终止并回收工作进程，必要时 kill 后重建。这些值不是端到端 SLA，真实重排异常见 [评测结果](evaluation-results.md)。

模型仅从明确本地目录离线加载，请求不下载权重或外传正文。API 使用共享 Bearer 密钥；配置在进程启动时加载，环境变量优先于 .env。改配置后需重启对应 API/MCP 进程；不要记录密钥或认证头。单用户共享密钥不提供资料域隔离。

## 评测契约

排名必须绑定完整题集原字节 SHA-256 与 SQLite 一致快照 corpus_id，任何题文、标签、未选 split 或语料变化都要重新核对。每题最早正式 submission_index 决定质量，后续成功不能覆盖首次错误；预热单列，全部正式重复计性能。真实/合成、dev/holdout、完整/部分/未判标签分别报告，错误保留分母，无法测量的资源为 null 并说明原因。详情见 [评测工具](../evaluation/README.md)。
