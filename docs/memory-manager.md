# ConversationMemory 业务说明

## 模块定位

`core/memory_manager.py` 中的 `ConversationMemory` 按 `user_id` 管理单个用户的记忆状态，负责在内存和 MySQL 之间读写记忆，并将部分记忆转换为主 Agent 提示词可用的文本。它是记忆存储组件；意图识别、任务规划和 Agent 路由由 `VoyageChatCore` 编排。

## 记忆类型

| 类型 | 内存结构 | 行为 | 持久化 |
|---|---|---|---|
| 短期对话 | `short_term_messages` | 保存用户和助手消息，默认上限为 10 条；超限时删除数据库中较早的消息。`get_short_term_text()` 将消息转成 `User:` / `Assistant:` 文本供提示词使用。 | MySQL `short_term_messages` 表；启动时按 `message_order` 加载 |
| 用户偏好 | `user_profile` | 字典合并更新；`get_profile_text()` 将偏好格式化为文本供提示词使用。 | MySQL `user_profiles` 表，以用户和偏好键为基础更新 |
| 当前任务上下文 | `current_task` | 字典合并更新，主流程会记录当前意图类型和改写后的查询；意图识别提示词会读取它。 | 只保存在当前 `ConversationMemory` 实例中；现有数据库加载流程不会恢复它 |
| 长期提问历史 | `entity_history` | 记录意图类型、原始/改写后的查询和时间；内存中最多保留最近 20 条。加载时读取最近记录，再按时间正序排列。 | MySQL `query_history` 表；写入时不会在该方法内删除旧数据库记录 |

> `update_entities()` 的名称容易让人以为这里会抽取实体。实际实现只记录查询文本、意图类型和时间，没有执行实体抽取。

## 主调用流程

1. `VoyageChatCore.__init__()` 创建 `ConversationMemory(user_id)`，随后从 MySQL 依次加载偏好、长期提问历史和短期对话。
2. 每次进入 `VoyageChatCore.chat()`，先将用户输入写入短期记忆。
3. `_intent_agent()` 构造意图识别提示词时，读取短期对话文本、用户偏好文本和 `current_task`，辅助理解当前请求。
4. 对单意图请求，`_run_single_intent()` 先调用 `update_entities()` 记录本次意图和查询，再调用 `update_task_context()` 更新任务上下文，然后把请求路由到本地处理或远程 A2A 子 Agent。
5. 正常回复或追问会作为助手消息写入短期记忆。记忆写入数据库的失败会记录日志；短期消息写入异常不会直接抛出并中断对话。
6. 对外 API 通过 `ChatService` 提供读取记忆状态、更新用户偏好和清空记忆的入口。清空接口还会清理该用户的缓存。

## 持久化边界

- `short_term_messages`、`user_profiles` 和 `query_history` 是本模块使用的三张 MySQL 表。
- `current_task` 不写入 MySQL；服务实例重新创建后不会从该模块的加载流程中恢复。
- `to_dict()` 只序列化最近 5 条长期历史，并包含短期消息、用户偏好和任务上下文。
- `from_dict()` 根据传入的 `user_id` 新建一个 `ConversationMemory` 对象，再赋值恢复字段。它不是从 MySQL 加载记忆的入口，也不会从字典恢复数据库中的历史全集。
- `query_history` 的“最近 20 条”限制作用于内存列表和默认加载数量；`update_entities()` 本身只插入记录，没有清理数据库里的旧行。

## GitNexus 索引状态与 LadybugDB

本仓库为 GitNexus 索引仓库 `smartvoyage`。本次执行 `node .gitnexus/run.cjs analyze --index-only` 后，索引重建成功，MCP 随后也能重新读取图数据：

- 索引时间：2026-11-26
- 记录规模：1,059 个节点、1,830 条关系、67 个聚类、61 条执行流
- `ConversationMemory` 的 `context` 可正常返回；`impact` 查询返回风险 `LOW`、直接上游 1 个、两层内共 2 个受影响符号，结果为 `epistemic: exact`
- `_load_memory_from_db` 图谱上下文显示其由 `VoyageChatCore.__init__()` 调用，继而调用偏好、提问历史、短期消息三个加载方法；该方法还关联到 GitNexus 记录的 `_load_memory_from_db → Close`、`→ _connect` 和 `→ Is_alive` 执行流

LadybugDB 是 GitNexus 内部保存代码符号、关系和执行流的图数据库，位于 `.gitnexus/lbug`。它与应用使用的 MySQL、Milvus、Redis 是不同组件；之前出现的 `Couldn't replay shadow pages under read-only mode` 不表示 `ConversationMemory` 的 MySQL 数据库损坏。该错误意味着打开索引时需要恢复/重放数据库 shadow pages，但只读连接不能完成恢复。可能原因包括上次写索引未正常完成或索引当时处于不可读写状态；初次错误信息虽提示“可能有另一个进程正在重建”，但无法单凭该信息确认根因。

这次通过重新运行分析解决了图数据库读取问题，没有删除索引。结论是：GitNexus 已重新生成并可读取，不是“索引每次打开都必然不可读”。如果之后再次出现该错误，先确认没有并发的 GitNexus 分析任务，再在仓库根目录运行：

```bash
node .gitnexus/run.cjs analyze --index-only
```

本次重建还报告 **FTS 扩展不可用**：扩展下载地址返回 404，因此 GitNexus 的全文/BM25 关键词搜索暂时降级。这个警告与图数据库打开失败不同；`context`、`impact` 和执行流资源在重建后可用，但 `query` 结果提示关键词检索降级。需要恢复 FTS 时，可在网络可用后按 CLI 提示安装扩展，再执行 `gitnexus analyze --repair-fts`。

索引记录的 Git 提交仍为 `9480127`。索引统计含 119 个文件；工作区未提交的修改是否纳入各类分析，应结合对应文件是否被解析以及索引内容核实，不能仅凭 `lastCommit` 判断全部图数据都来自该提交。

## 主要源码位置

- `core/memory_manager.py`：`ConversationMemory` 实现
- `core/chat_service_core.py`：记忆加载、提示词注入、对话写入与单意图更新
- `main.py`：服务层记忆状态、偏好更新和清空封装
- `main_http_api.py`：记忆相关 HTTP API
- `docs/diagrams/03-chat-sequence.mmd`：对话主链路时序图
- `docs/diagrams/04-data-model.mmd`：数据表及读写模块关系图
