# RAG 使用说明

## 启动与模式

使用 Python 3.11+，将资料放入 `raw/` 或配置 `RAW_DIR` / `RAW_DIRS_FILE`。执行：

```bash
bash start.sh rag
```

脚本准备依赖、在导入前检查模型，更新文档、迁移派生表、补建过时或缺失向量，覆盖完整后发布并启动 API。任一步失败即停止。默认使用随库 BGE small zh；进阶 BGE base zh 通过 Git LFS 拉取并生成本地清单，通过 `.env` 的 `RAG_EMBEDDING_MANIFEST` 选择，base 权重由 Git LFS 保存，本机生成的清单不提交 Git。首次准备、模型配置、自定义路径及离线部署见 [模型指南](rag-model-setup.md)。

`bash start.sh` / `bash start.sh reindex` 明确使用关键词模式；只更新索引用 `bash scripts/reindex.sh` 或 `bash scripts/reindex.sh rag`。Windows PowerShell 对应 `scripts/reindex.ps1` 和 `scripts/reindex.ps1 -Mode rag`。直接 `python -m app.ingest` 只更新文档，不补建向量。

修改配置或切换模式后停止旧服务再启动。systemd 或直接启动 `python -m app.main` / `scripts/start_api.sh` 时明确设置 `RAG_ENABLED`，仅更新索引不会改变运行中 API 的模式。HTTP/MCP 重新索引使用 API 启动时模式。

## 查询与结果解释

| MCP 工具 | HTTP 接口 | 用途 |
|---|---|---|
| `list_documents` | GET /api/documents | 文档列表 |
| `search_documents` | POST /api/search | 原关键词检索 |
| `search_knowledge` | POST /api/retrieve | lexical/vector/hybrid/rerank，默认 hybrid |
| `get_document` | GET /api/documents/{document_id} | 文档全文与片段 |
| `reindex_documents` | POST /api/reindex | 写入索引，full=True 会清空重建 |

用资料中真实存在的问题调用 `search_knowledge`：

```json
{"query":"资料中真实存在的问题","mode":"hybrid","limit":3}
```

同时核对实际片段和以下元数据：

- `requested_mode` / `effective_mode`：请求与实际模式。
- `reasons`：缺模型、覆盖不全、超扫描量、繁忙、超时等降级原因。
- `covered_chunks` / `total_chunks`：当前过滤范围的向量覆盖。
- 模型 key、source_generation、阶段耗时及 source_path/content_sha256：模型、索引和来源是否匹配。

在资料存在、索引完整的正常 hybrid 场景，应返回 hybrid、空 reasons 和完整覆盖。关键词模式会返回 lexical 与 rag_disabled；健康检查、HTTP 200 或非空命中本身不能证明语义路径和答案正确。短于三字的中文只做有限字面召回；相似型号需核对原文。

默认没有 reranker，rerank 请求会明确降级。配置好重排模型也需检查实际路径与延迟，真实资料曾全部超时，见 [评测结果](evaluation-results.md)。

## 显式 CLI 与隔离样例

Linux 设置 `PY=./.venv/bin/python`；Windows Git Bash 设置 `PY=./.venv/Scripts/python.exe`。以下创建新的合成库，不附带预计算向量：

```bash
"$PY" -m evaluation.retrieval.prepare_demo --output-directory data/retrieval-demo/example
"$PY" -m app.rag search 'P5-35' --database data/retrieval-demo/example/demo.db --mode lexical
"$PY" -m evaluation.retrieval \
  --database data/retrieval-demo/example/demo.db \
  --queries data/retrieval-demo/example/queries.jsonl \
  --k 3 --warmup 1 --repeats 3 \
  --output data/retrieval-evaluation/example.json
```

每次用新目录和输出文件名，工具拒绝覆盖。未传模型时的消融仅验证降级路径；`requested_path_complete=false` 不算向量或重排集成通过。真实/合成和 dev/holdout 分开解释。

已有隔离库可显式迁移及构建：

```bash
"$PY" -m app.rag migrate --database data/retrieval-demo/example/demo.db
"$PY" -m app.rag index \
  --database data/retrieval-demo/example/demo.db \
  --manifest configs/rag/bge-small-zh-v1.5.json --publish
```

索引会改变数据库，原样例题集的 corpus_id 随之失效。先取得构建后 SQLite 一致快照，逐条核对标签与片段，再创建绑定该快照的新题集；不能仅替换哈希绕过校验。真实四模式评测通过 `--embedding-manifest` / `--reranker-manifest` 显式传入完整本地清单，使用同一快照、完整题集 SHA、K 和过滤条件。详见 [评测工具](../evaluation/README.md)。

## 更新、恢复与认证

当前来源清单必须包含全部需保留目录；移除目录再索引会移除对应数据库记录。正文变化立即使旧向量失效，下次 RAG 索引补齐。批次失败可重跑，已经完成且内容一致的向量复用；不要删除活跃写锁强行并行索引。

备份采用 SQLite backup 包含 WAL；正文、向量与活动模型保存在同一库，模型文件及清单需另外配套保存。恢复后核对文件、模型 key 和当前内容覆盖再启用语义查询。迁移、故障测试及重建实验使用隔离库，先确认实际 DB_PATH。

`API_TOKEN` 是知识库共享密钥。API/MCP 在进程启动时加载配置，环境变量优先；改动配置后重启两端对应进程。不要输出 .env 全文或认证头。若新连接成功但旧会话失败，先检查客户端配置位置和实际会话是否重建，不把换 Token 当固定解决办法。

[架构](architecture.md)说明数据不变量；[测试指南](testing.md)提供回归入口。
