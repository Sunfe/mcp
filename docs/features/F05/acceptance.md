# F05 验收与设计决定

- 当前结论：**A-02 基础 RAG 功能验收通过，按用户收窄后的范围完成（2026-12-01）**。用户明确以“RAG能正常工作了就可以认为验收通过”为本轮标准。已有资料导入、真实向量索引、词法/向量/混合检索返回及 HTTP/MCP 集成证据满足此标准。这里验收的是检索能力，未包含大模型自动生成答案或生产部署。

- 真实资料证据：ArmPi mini 209文档/719片段已完成隔离导入，词法/向量/混合模式18次正式请求零错误、零降级，机械臂原理问题召回相关材料。重排6次全部超时后返回混合结果，复合问题召回不足，均为已知问题，未被改记为测试通过。见 [ArmPi真实资料评测](armpi-real-evaluation-20261201.md)。
- A-02 范围决定：答案准确率、可靠拒答、重排性能、20 GB、资源/SLA 和其他平台验证保留为后续事项，不阻塞本轮基础功能验收。第一题仍按“从源码编译系统镜像”理解，其资料缺口不再作为本轮验收前置条件。下方 A-01 及原矩阵的 PARTIAL/NOT RUN 保留历史含义，不能解读为这些项目已通过；本次仅更新验收口径，没有重跑或改写冻结评测。
- 范围：F05-scope-1，2026-11-23；本轮验收边界由上述 A-02 于2026-12-01收窄，见 feature.md。
- 设计：D-01 接受的原 F05-design-1，SHA-256 `2f018528331e625235326dd54b51ae79ffa902e3cfb8846a8aaab632959b878f`；实际实现与 QA 的阶段验收以本文件 A-01 和冻结源码为准。
- 验收人：F05 Chat1，`01a205fe-fb39-7c53-9f5a-4818c5f7652a`。

## S-01 范围及前置任务决定（2026-11-23）

接受最新 RAG 开发方向：Embedding、向量召回、混合检索、重排序与现有 MCP 集成。F05 内纳入 P01 最小片段身份/版本、P02 向量一致发布/恢复、P03 确定排序的词法候选、P04 兼容 MCP 接入。完整 F01/F02/F04/F06 保持未交付；F00 仅工具阶段 PASS，真实容量/质量出口保留。

已读 README、操作说明、总台账、feature 模板、F00 acceptance、evaluation/README，及 app/db.py、search.py、ingest.py、schemas.py、main.py、mcp_server.py、config.py 和现有搜索/MCP 测试；旧交接仅作历史背景。本轮只读产品代码，没有运行索引、迁移、模型或 QA。

源码证据对设计的具体要求：

- db.py 的外键声明不能代替实际向量删除保障；连接未开启 foreign_keys，ingest 显式删除 chunks/FTS。新索引必须覆盖现有更新、删除及 full 重建路径。
- ingest 更新会生成新 chunk_id；不接受只按 document_id 或旧 chunk_id 缓存而不校验内容/代次。source_info 当前空，现有解析不能提供的页码不得补造。
- search.py 的 MATCH+LIMIT 无 ORDER BY；需要词法排名接口与稳定并列规则，而不能把已有结果序列当 BM25 质量基线。
- F00 benchmark 在副本中只替换 app.search.get_conn；新增模块若自行连接库或读旁路向量文件，必须提供显式快照/索引绑定，防止评测误查生产。
- F00 provenance 不覆盖新增 RAG 文件，QA/消融必须补全模型、索引及新源码指纹。R1 完整题集/语料绑定和 R2 最小正式提交口径不可削弱。

## D-00 待 Chat2 提交具体设计

当前没有可据以接受/退回的 design.md。Chat2 提交后直接核对：真实官方来源及本机条件、候选选型理由、模型许可/体积/资源、身份/发布协议、具体 API/MCP 契约、超时与资源回收、迁移回退、评测隔离和完整验收映射。Chat1 将在此记录被评设计版本/哈希、逐项接受或可执行修正；不能用本节“待评审”当许可。

本轮完成范围建档后，先注册 Windows FileSystemWatcher，再检查 design.md；以 50,000 ms 上限等待一次 Created/Changed/Renamed/Deleted 事件，结果 `BOUNDED_WAIT_TIMEOUT: design.md not observed`，命令 exit 0。当前交接为待具体设计，没有把等待超时判为 Chat2 失败，也没有签占位批准。

若模型资源缺失，可批准不依赖资源的实现范围并列明真实集成缺口，不能把 fake/mock 的通过计作 AC-02/AC-09。业务质量和 20 GB 验收不阻止独立功能推进，未确认阈值不临时发明。

## 验收证据账本

以下账本为首次范围建档时的状态；设计和编码启动以 D-01 为准，运行验收仍待实际证据。

| 项目 | 现有证据 | 判定/下一动作 |
|---|---|---|
| 范围/依赖 | feature.md 的 P01–P04、AC-01–AC-15；总台账 F05 调整 | 范围已登记；等具体设计 |
| 模型与存储选型 | 尚无 F05 当前官方/本机实测选型记录 | 待 Chat2；不预选后端 |
| 真实 embedding/重排 | 尚无运行证据 | NOT RUN |
| 实现/迁移/兼容 | 尚无 F05 实现交付 | NOT RUN |
| 四组消融 | 尚无冻结输入和报告 | NOT RUN；须保留 R1/R2 |
| 独立 QA | 尚无已核实 Chat2 内 QA 身份、报告和版本 | NOT RUN；Chat1 不创建替代 QA |
| 真实 MCP | 旧文档已有历史记录，未做本次 F05 调用 | NOT RUN；历史自检不替代新模式 |
| 真实质量/规模 | 资料未整理、目标未冻结 | 待就绪；不宣称 20 GB 或业务改善通过 |

## 协调记录与文件交接

本次实际 cwd 为 `D:/repo/mcp`，README 与源码匹配。未发现本工作区 docs/.omo 下的 AGENTS.md；源码调查使用 Git Bash MCP，宿主 rg 不能执行（Exec format error），已用 find/直接文件读取替代。

现有 guide 和 team.json 成员绑定均给出本 Chat1 和 Chat2 的真实 ID、C 盘 cwd；team.json 的 paths/worktree.root 仍写旧 `D:\\repo\\mcp`，leader.sessionId 是 `team-98228bc3`，并非父 chat 的真实 ID。Chat1 不手写脚本管理的 team.json；请父 chat 用团队脚本校正登记，实际交接均写当前工作区的 artifacts。没有因旧路径跳到另一份代码。

父 chat 的启动消息不构成用户直接授权 Chat1 给其他 chat 发消息；本轮只通过共享文件交接，未发送跨聊天消息、未重复创建 Chat2、未创建测试 subagent。Chat2 可读取本文件和 artifacts/chat1-scope-handoff.md；父 chat 可直接读取当前范围和后续设计决定。

## 最终验收方法（待执行）

QA 到达后直接核对其实际身份、命令/退出码、输入样本、源码/模型/索引哈希、缺陷失败历史和最终复测，并使用隔离库复核真实 MCP 链路。逐项对照 feature.md；任何 NOT RUN 不写成 PASS。签工具/集成结论时单列真实模型缺失、平台和业务出口；只有全部所要求行为和最终集成证据齐全才登记对应完成状态。

## 本轮文档检查

使用 `.venv/Scripts/python.exe -X utf8 -c` 只读检查 cwd、所有父目录 AGENTS.md、四份本轮文档的可读性/哈希和 Markdown 相对文件链接，exit 0；未发现父级 AGENTS.md 或断链。仅完成文档交付检查，未运行产品测试、模型、迁移或真实 MCP，不计作任何检索验收通过。完整交接摘要见团队 artifacts/chat1-startup-report.md。

## D-01 接受设计并启动编码（2026-11-23）

直接用户指令：“开始启动设计编码”。本指令授权 Chat1 启动既有设计编码 Chat2；本次仅发送工作启动指令，不将它推导为 Chat2 任意回发或对其他聊天发送消息的授权。设计与证据仍经共享文件交付。

已直接阅读完整 design.md 和 artifacts/chat2-design-handoff.md，并核对 design.md SHA-256 为 `2f018528331e625235326dd54b51ae79ffa902e3cfb8846a8aaab632959b878f`。App 状态核对 Chat2 前一轮已完成、处于 idle；因此启动既有 Chat2，不创建副本。

决定：**接受 F05-design-1 架构，批准 Chat2 立即实施下面的所有权范围**。以下为实现必须落实的细化约束，无需再等待占位审批；实现偏离发布协议、隐私、资源边界或所有权时再提交变更。

| 评审面 | 接受的设计及执行约束 |
|---|---|
| 身份/一致性 | 同库派生向量、触发器失效、内容哈希复核、批次提交与活动 model_key 可接受。迁移必须先验证触发器/表结构版本；查询同一快照联接当前正文并验证实际 content_sha，不能仅靠模型 key/行数。未覆盖新片段时允许词法补充并明确 coverage/degraded，不得称完整向量覆盖 |
| 发布/恢复 | activate 在事务中核对当前全库内容和模型兼容；失败保持原 active key。构建有代次/内容处理签名、可持久恢复的进度或可证明的缺口枚举、失败计数与终态；崩溃/重启/重复迁移/回切须用隔离库实测。旧 active key 在正文变化后也必须执行覆盖检查 |
| 词法/融合 | BM25 + trigram 中文候选、RRF=1/(60+rank)、chunk_id 稳定并列和去重可接受。旧 search 不改默认行为；新模式公开中文短查询限制及准确型号匹配策略，用 P5-35/P5-350/P5-36 与非编号词独立验证，不能将任意字母数字词都强制当型号 |
| 资源 | 50,000 过滤后向量扫描上限、512 分页、批次16、有限模型进程槽可作为首版保护值，不是规模/SLA 承诺。扫描上限必须统计全部合格候选后明确降级，不能截前 N。编码时冻结总正文输出字符上限、候选上限、单片段/模型 token 截断和工作进程终止/回收时限；记录在 design/使用说明并验证实际边界 |
| 模型 | 批准适配器及不依赖资源的持久化/融合/接口开发。FastEmbed/具体模型仅为候选，官方支持表、许可、精确文件大小/修订/校验和本机兼容证据齐全后才锁定安装/下载；按工具审批执行，不向第三方发送真实文档。不为此停止独立开发。缺模型时真实 embedding/中文重排仍 NOT RUN，不能替换成 mock 后宣称完成 |
| MCP/来源 | 新 /api/retrieve 与 search_knowledge 保留旧工具的方案接受；旧 list/search/get/reindex 不因导入可选依赖失败而不可用。返回模式、降级、内容版本和可核实来源；未知页码不补造。实际 stdio→HTTP→检索正常/无命中/故障路径必须实测 |
| 评测/QA | evaluation/f05 独立 runner 可以复用 F00 评分和首提交选择；必须绑定同一冻结 DB/题集/模型/配置和全部新增执行源码，不从生产旁路取向量。四模式记录 requested/effective，降级结果不能算该模型消融成功。Chat2 完成可运行切片后在其内部创建独立 QA，最终版本指纹及失败复测齐全后交 Chat1 验收 |

### 实现文件所有权

Chat2 可新增 `app/rag/`、`requirements-rag.txt`、`tests/test_rag*.py`、`evaluation/f05/`（排除 qa 子目录）、`docs/features/F05/usage.md`；拥有 `design.md` 和 artifacts/chat2-*。可最小修改 `app/main.py`、`app/schemas.py`、`app/mcp_server.py`、`.env.example`、README 与操作说明的 F05 使用入口。保持旧 app/search.py 和 F00 核心算法；确需改动其他共享文件时先在设计交接写明原因，由 Chat1 复核。

QA 必须由 Chat2 内创建，独占 `docs/features/F05/qa-report.md`、`evaluation/f05/qa/` 和专用 `data/f05-qa-*` 证据；默认只读产品代码。Chat1 继续独占 feature.md、acceptance.md、总台账 F05 和 artifacts/chat1-*。迁移/故障只操作隔离库，不改生产 knowledge.db/raw，不 commit/push/发布。

执行顺序：保存设计细化与当前回归基线，开发可运行的存储/索引/检索/MCP 切片并自测，同时补核模型资源；具备冻结可运行产物后在 Chat2 内创建 QA，保留未就绪真实模型/业务规模缺口。Chat1 下一次依据实际实现与独立 QA 做证据审查，不以本次设计接受签 F05 Done。

## C-01 当前版本续办（2026-11-30）

用户在进展报告后直接要求“那你继续”。Chat1 已恢复既有 Chat2，继续真实本地 embedding、中文重排、非降级四组消融、隔离真实 MCP 及 Chat2 内独立 QA；无需重复批准已授予的实现所有权。公开模型资源和必要可选依赖在核对官方许可/修订/完整 bytes/hash 后可按本次任务下载安装，不发送真实正文/查询、不调用付费服务。

candidate3 QA 报告有最终 23 用例分组证据；Chat1 只读核对 39 份原执行源码发现 app/config.py、app/ingest.py 两处与旧 QA 指纹不同，其余原记录源码及 13 份 QA 源码匹配，生产库/raw 保护指纹匹配。进一步核对 Git 证明两处为当前提交 `5fb18d9fb7f076266ef6a218609f8e3663efe058` 的目录清单功能，不能回退；新增 app/sources.py 等实际执行模块须进入最终回归及来源指纹。旧 QA 不直接签当前版本通过。

当前续办证据与工作项见 artifacts/chat1-continuation-20261130.md。Chat1 在最终实现/模型/独立 QA 交接后复核实际原始证据并亲自验证隔离 MCP；真实业务质量、20 GB 和未测平台继续按实际资料/环境登记，不发明阈值或因缺资料停止独立工作。

## A-01 接受真实模型集成阶段（2026-11-30 续办）

决定：**接受本轮当前版本的真实本地 embedding、中文 reranker、索引发布/重启、非降级四模式评测工具及现有 HTTP/MCP 集成。F05 进入 Acceptance，整体仍为 PARTIAL，不签 20 GB 或真实业务质量 Done。**

Chat1 直接阅读最终实现交接、QA 报告第 7 节、真实命令/退出码和失败复测，并亲自运行实际 MCP。独立 QA 仍为 Chat2 内原 `/root/f05_independent_qa`；未由 Chat1 新建替代 QA。本轮运行归属、完整绑定和测量范围如下。

| 验收面 | 直接证据与判定 |
|---|---|
| 当前源码 | 40 份 app/evaluation Python 源文件，清单 SHA `04906496932e424bf5492a9a925e4fb439a387b5b21911d030c40145ba4ffb19`。Chat1 逐文件复算零不符，五份冻结依赖/manifest artifact 也匹配；保留已提交的多目录功能 |
| 真实模型与许可 | BGE small zh 512 维 embedding 与 BGE reranker base，FastEmbed 0.9.1/CPU。16 项完整运行资产合计 1,229,996,127 bytes；Chat1 重算完整目录/bytes/SHA，并核对上游 LFS/Git blob，零不符。HF 元数据来自镜像，模型通过不可变 ModelScope 副本交叉校验；没有直连 HF 成功声明。实际配套 MIT 原文与官方 FlagEmbedding 固定 Git blob 相符，不冒称 HF 库内 LICENSE |
| 安装与依赖 | 实际 Windows Python 3.11.9；59 个 installed distributions、4,163 文件由 QA 与 Chat1 分别重算均匹配。兼容检查通过；requirements.txt + requirements-rag.txt 联合 dry-run 无变更。不能据此签 Linux 依赖兼容 |
| embedding/向量/重排 | 独立实际模型 probe：非恒定有限 512 维文档/查询向量、关闭重启一致；中文相关风扇段高于无关出差段，输入反转得分对应反转。实际 ingest→migrate→index/publish，8/8 float32/L2/当前正文向量、800/100 分块运行设置和四源来源记录通过；跨进程 CLI/API 排名一致 |
| 当前回归与缺陷 | 独立 QA 26/26 开发及旧兼容回归、7/7 F00、17/17 来源/迁移/存储/排名专项分别通过，均有原始 stderr/argv/退出码。不是一次联合 50 例。D-QA-03 缺少 app/sources.py 的 RED 与同一测试 GREEN 均保留；历史 D-QA-01/02 及环境/工具失败保留，旧 23 例不冒称本轮全量重跑 |
| 四组消融 | 独立原创 synthetic 8 文档/8 问题（dev 5、holdout 3），K3/candidates40/repeats2/warmup1/concurrency1。共 64 正式请求，四模式两 split 均 requested=effective、reasons 空、errors=degraded=0。同一冻结 corpus 和完整题集 SHA，最早正式提交决定质量；独立复算候选/最终指标、P95 和吞吐，不调用产品评分函数 |
| 真实 MCP | QA 实际 stdio→HTTP→SQLite/双模型通过；Chat1 另在自有独立目录亲自复跑 exit0、passed=true。新四模式无降级，旧 list/search/get、来源/过滤/词法无命中通过；API/MCP 正常 exit0，隔离库 SHA 前后相同。冷 HTTP 与暖 MCP 分列，单次耗时不称 P95 |
| 隔离与平台 | Chat1 复算生产 knowledge.db、raw PDF/三个占位文件和 .env 均与续办前指纹相同。实际验证仅为 Windows 解释器；未迁移/激活生产库，没有 commit/push/发布 |

### 最终证据定位

- 实现交接：`.omo/teams/team-98228bc3/artifacts/chat2-real-model-handoff-20261130.md`。
- 独立 QA：`docs/features/F05/qa-report.md` 第 7 节；交付清单 `data/f05-qa-20261130-a/qa-report-delivery.json`，报告 SHA `3ad5f7c7c902ee8876f15aebcb441fc4e7a1b9371de4f56b6516ca08e4c07a58`。21 份 QA 源码由 Chat1 重算匹配；后补 core17 的当前源码及生产保护前后相同。
- 独立最终审计：`data/f05-qa-20261130-a/continuation-final-evidence.json`，SHA `bdb84b9ba802e286062f38b063c977038bae18ccd453335c0f7c983d916c5c96`。后补 core17 单独保存在 commands/current-independent-core.*，不覆盖首次审计。
- Chat1 直接审计：`.omo/teams/team-98228bc3/artifacts/chat1-final-audit-20261130.md`；亲自实际调用原件在 `artifacts/chat1-real-mcp-20261130/`，包括 JSON、transcript 和服务日志。
- 冻结 corpus：`cdb33c9e5fc705f5bcf18932b24692a78dde07a6aecf202cfba71eb5ef0abeca`；完整题集 SHA：`4f4064a38a1dae429475349cc6a5d6def29ee1b0aa54f07cf4e30e3cd69ad792`。模型精确修订、文件清单、key 和 manifest SHA 见以上审计与使用说明。

### 质量观察与未关闭出口

本轮 synthetic dev 的 Recall@3 四模式均为 1，MRR 词法 0.875、语义三模式 1；holdout 词法 Recall/MRR 为 0.5/0.5，语义三模式为 1/1。样本很小，不签普遍改善。两 split 各一题无答案，三种语义模式都返回非空；词法 dev 也误报，holdout 为空。**重排未提供可靠无答案拒答能力**，保留 O-QA-02；不临时改标签或补阈值把它变成通过。

AC-02/06 的真实向量部分、AC-09 的本地中文重排功能、AC-10/11 真实 MCP/来源、AC-12/13 的真实集成与 synthetic 工具证据已补齐；当前 core17 另支持已测迁移、恢复、更新删除、错配和排名行为。历史模拟超时/busy/R2 故障证据仍按其原执行版本/环境解释，不签本轮全部故障模块重跑。AC-14 保持 PARTIAL：原生 Linux/WSL、类型/ruff 工具未测；实际模型子进程 RSS/整体内存预算未采集。历史 O-QA-01 初始化超时根因未确认，当前通过不能删除该观察。

AC-15 保持 NOT RUN：真实资料与人工 dev/holdout、质量/退化阈值、20 GB、预算和 SLA 未就绪。50,000 向量扫描保护上限不是 20 GB 容量证明；本阶段也未发布生产索引。后续业务验收从整理真实资料、冻结人工题集/目标和对应规模资源验证进入，不能用本次 synthetic 分数替代。
