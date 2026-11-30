# ChatService 源码阅读顺序

本文按“请求入口 → 服务初始化 → 对话分流 → 任务执行 → 记忆与配置”的顺序，整理理解 SmartVoyage 对话主链路所需阅读的源码和重点。

## 总体链路

```text
前端
  → main_http_api.py：认证、缓存、创建 ChatService
  → main.py：ChatService 对外封装
  → core/chat_service_core.py：VoyageChatCore 主流程
      → 意图识别和查询改写
      → 单意图：本地 LLM 或远程 A2A Agent
      → 多意图：规划、分组执行、反思和结果汇总
      → 对话记忆写回
  → HTTP 层按返回标记决定是否缓存
```

## 推荐阅读顺序

### 1. 先看对话时序图

[03-chat-sequence.mmd](diagrams/03-chat-sequence.mmd)

先了解 API 网关、缓存、ChatService、记忆、LLM、A2A Agent 和 MCP 工具之间的关系。时序图展示的是主链路；之后遇到实现细节时再回到源码核对。

### 2. 看 HTTP API 入口

[main_http_api.py](../main_http_api.py)，从 `/api/chat`（约第 137 行）开始。

重点看：

- 请求认证以及缓存命中/未命中的分支。
- 缓存未命中时如何创建 `ChatService` 并调用 `svc.chat()`。
- `asyncio.to_thread(ChatService, user_id)` 如何将同步构造过程放到线程中。
- `/api/chat/stream` 如何调用对话服务；当前实现是在拿到完整回复后逐字发送，是模拟流式输出。
- `/api/memory`、`/api/memory/clear`、`/api/memory/profile` 和 `/api/agents` 等配套接口。

这一层还负责根据 `chat()` 返回的 `cacheable` 标记决定是否写入缓存。

### 3. 快速浏览 `ChatService` 外壳

[main.py](../main.py)，从 `ChatService`（约第 17 行）开始。

`ChatService` 继承 `VoyageChatCore`。它主要把记忆状态、偏好更新、清空记忆、Agent 卡片和 `chat()` 暴露为服务接口；核心编排逻辑在父类中，因此不需要在这个文件停留太久。

### 4. 看 `VoyageChatCore` 初始化

[core/chat_service_core.py](../core/chat_service_core.py)，从 `VoyageChatCore.__init__()`（约第 58 行）开始。

沿着以下顺序读：

```text
__init__
  → _add_a2aserver
  → _get_a2aprompt
  → _load_intent_info
      → _ensure_agent_card
      → _run_async
  → _get_available_tools
  → _load_memory_from_db
```

需要弄清楚：子 Agent 如何注册、技能如何映射为意图、意图提示词中的可用能力文本如何生成，以及用户记忆何时加载。

配合查看 [config.yaml](../config.yaml) 的 `a2a_servers` 配置，关注 Agent 名称、服务地址和主 Agent 用于整理子 Agent 结果的提示词。

### 5. 读 `chat()` 主入口和分支

[core/chat_service_core.py](../core/chat_service_core.py)，`VoyageChatCore.chat()` 约在第 834 行。

先看控制流程，不必立即深入所有被调用方法：

```text
记录用户消息
  → _intent_agent
  → 追问 / 超出范围：返回，不缓存
  → 无意图：返回暂无结果
  → 单意图：_run_single_intent
  → 多意图：_plan_or_reflect → _react_loop
  → 写入助手回复并返回 (response, cacheable)
```

`chat()` 返回 `(回复文本, 是否允许缓存)`。追问、空结果或异常路径与正常回复的缓存标记不同。

### 6. 看意图识别及 Prompt

先读 `_intent_agent()`（约第 378 行），再读 [core/prompts.py](../core/prompts.py) 中的 `intent_prompt()`（约第 36 行）。

意图识别会结合可用 Agent、技能、短期对话、用户偏好、当前任务和用户输入，让 LLM 返回：

```json
{
  "intents": ["query weather"],
  "user_queries": {"query weather": "查询北京今天的天气"},
  "follow_up_message": ""
}
```

理解这三个输出字段，就能看懂主流程如何选择追问、单意图或多意图路径。

### 7. 跑通单意图执行

读 `_run_single_intent()`（约第 484 行），再看它调用的 `_local_agent()`（约第 363 行）。

本地处理路径：

```text
attraction → _local_agent → attraction_prompt → 主 Agent 的 LLM
```

远程处理路径：

```text
意图 → Agent 映射 → A2A client.send_message()
  → 子 Agent 调用 MCP 工具并整理结果
  → 主 Agent 根据 config.yaml 中的总结提示词再次整理
```

重点关注 A2A 请求的构造、异步响应和任务状态解析、超时处理，以及远程追问结果的处理。

### 8. 再读多意图规划和 ReAct

按以下顺序阅读：

1. `_plan_or_reflect()`（约第 443 行）：生成首次执行计划，或根据已完成结果反思是否需要追加步骤。
2. `_execute_step()`（约第 618 行）：把一个计划步骤转换为单意图执行。
3. `_execute_all_stepgroups()`（约第 641 行）：同一依赖组内用 `asyncio.gather` 并行，不同依赖组按顺序执行。
4. `_react_loop()`（约第 744 行）：执行步骤、反思并可能追加步骤，最多进行 3 轮，之后汇总结果。

配合查看 [core/prompts.py](../core/prompts.py) 中的 `reflect_plan_prompt()` 和 `react_summary_prompt()`，了解计划 JSON 的字段和最终汇总所需输入。

### 9. 最后看记忆管理

阅读 [core/memory_manager.py](../core/memory_manager.py) 中的 `ConversationMemory`，配合 [memory-manager.md](memory-manager.md)。

按主流程中实际使用的顺序关注：

```text
初始化：load_profile_from_db → load_entities_from_db → load_messages_from_db
对话中：add_message(user) → get_short_term_text / get_profile_text
执行中：update_entities → update_task_context
收尾时：add_message(assistant)
```

注意：`current_task` 是当前实例内的上下文；文档所描述的现有加载流程不会从数据库恢复它。记忆组件自身还负责短期消息、用户偏好和提问历史的 MySQL 持久化。

## 最短有效路线

如果只想快速理解一次请求怎么完成，依次看：

1. [docs/diagrams/03-chat-sequence.mmd](diagrams/03-chat-sequence.mmd)
2. [main_http_api.py：`/api/chat`](../main_http_api.py)（约第 137 行）
3. [main.py：`ChatService`](../main.py)（约第 17 行）
4. [core/chat_service_core.py：`VoyageChatCore.__init__()`](../core/chat_service_core.py)（约第 58 行）
5. [core/chat_service_core.py：`chat()`](../core/chat_service_core.py)（约第 834 行）
6. [core/chat_service_core.py：`_intent_agent()`](../core/chat_service_core.py)（约第 378 行）
7. [core/chat_service_core.py：`_run_single_intent()`](../core/chat_service_core.py)（约第 484 行）
8. [core/chat_service_core.py：`_react_loop()`](../core/chat_service_core.py)（约第 744 行）

读完这条路线后，再按实际兴趣深入 A2A/MCP 调用、多意图规划、提示词或 MySQL 记忆实现。
