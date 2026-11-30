# `chat_service_core.py` 整体流程说明

## 1. 文件定位

`core/chat_service_core.py` 是 SmartVoyage 的主 Agent 核心编排层，核心类是 `VoyageChatCore`。

它不直接实现天气、票务或行程数据查询，而是负责把一次用户请求串联起来：

```text
初始化主 Agent
  -> 注册 A2A 子 Agent
  -> 构建意图路由
  -> 加载用户记忆
  -> 接收用户输入
  -> LLM 意图识别与查询改写
  -> 单意图路由，或多意图规划/ReAct
  -> 调用本地 LLM 或远程 A2A Agent
  -> 整理最终回复
  -> 写回对话记忆并返回
```

主要职责可以概括为：

- 主 Agent 生命周期管理
- A2A 子 Agent 注册和发现
- 用户意图识别
- 查询改写
- 本地 LLM 与远程 A2A Agent 路由
- 多意图任务规划和执行
- 任务依赖管理与并行执行
- 结果汇总
- 用户记忆同步
- 超时、追问和异常处理

## 2. 全局 LLM 初始化

模块加载时创建全局 `_llm` 单例，模型配置来自项目配置对象 `CONFIG`：

- 模型名称
- API Key
- Base URL
- Temperature

`VoyageChatCore` 默认复用这个 LLM 实例，避免每次创建主 Agent 时重复初始化模型连接。

## 3. `VoyageChatCore` 初始化流程

创建 `VoyageChatCore(user_id)` 时，初始化流程如下：

### 3.1 绑定用户和基础对象

保存当前用户的 `user_id` 和 LLM，同时创建 A2A Agent 注册表：

```python
self._agent_registry = {}
```

注册表保存每个子 Agent 的：

- Agent 名称
- 服务 URL
- A2A 客户端
- 已获取的 Agent Card 缓存

### 3.2 读取 `config.yaml`

从项目根目录读取 `config.yaml`，获取：

- A2A 子 Agent 配置
- 子 Agent 名称
- 服务地址
- 技能描述
- 结果总结提示词

配置文件无法读取时，初始化直接失败。

### 3.3 注册 A2A 子 Agent

`_add_a2aserver()` 遍历配置中的 `a2a_servers`，为天气、票务、行程等服务创建 A2A 客户端。

该阶段主要完成客户端对象创建，不立即请求远程服务。服务 URL 会优先使用 `CONFIG` 中的 Host 和 Port，以支持 Docker 环境变量覆盖。

每个 Agent 会先放入一个本地构造的最小 Agent Card，真正的远程名片在后续需要时由 `_ensure_agent_card()` 通过 HTTP 获取并缓存。

### 3.4 加载子 Agent 总结提示词

`_get_a2aprompt()` 生成：

```text
Agent 名称 -> summary_prompt
```

这类提示词用于远程 Agent 返回原始结果后，由主 Agent 的本地 LLM 进行二次整理。

子 Agent 负责获取数据，主 Agent 负责将数据组织成最终面向用户的回复。

### 3.5 构建意图路由映射

`_load_intent_info()` 获取每个远程 Agent 的 Agent Card，并从技能列表中构建：

```text
技能名称 / 意图名称 -> Agent 名称
技能名称 / 意图名称 -> 技能描述
```

另外固定添加本地意图：

```text
attraction -> __local__
```

因此后续可以根据 LLM 识别出的意图，找到具体处理者。

### 3.6 生成可用工具描述

`_get_available_tools()` 将当前所有 Agent 及其技能拼接成文本，供意图识别 Prompt 使用。

格式大致为：

```text
- Agent: WeatherAssistant -> 天气查询
  Skill: query weather: 查询天气
```

如果获取 Agent 信息失败，则使用兜底文本 `当前无可用agent及工具`。

### 3.7 初始化并加载用户记忆

创建 `ConversationMemory` 后，初始化以下运行时状态：

- `self.memory`：持久化记忆管理器
- `self.messages`：当前实例使用的消息列表
- `self.conversation_history`：拼接式对话文本

随后 `_load_memory_from_db()` 从 MySQL 加载：

1. 用户偏好
2. 长期提问历史
3. 短期对话消息

短期消息还会同步到 `self.messages`，供多意图规划和其他 Prompt 使用。

## 4. 一次 `chat()` 请求的主流程

`chat()` 是文件的核心异步入口，接口形式为：

```python
async def chat(user_input: str) -> tuple[str, bool]
```

返回值为：

```text
(回复文本, 是否允许缓存)
```

### 4.1 先记录用户消息

用户输入进入主流程后，先进行三处同步：

1. `self.memory.add_message("user", user_input)`：写入短期记忆和 MySQL
2. `self.messages.append(...)`：加入当前实例消息列表
3. `self.conversation_history += ...`：追加到拼接式历史文本

### 4.2 调用 `_intent_agent()` 识别意图

意图识别使用本地 LLM，并将以下上下文注入 Prompt：

- 当前可用 Agent 和工具
- 意图名称及描述
- 短期对话历史
- 当前用户输入
- 当前日期
- 用户偏好
- 当前任务上下文

LLM 需要返回 JSON，主要结构为：

```json
{
  "intents": ["query weather"],
  "user_queries": {
    "query weather": "查询北京今天的天气"
  },
  "follow_up_message": ""
}
```

方法会清理 LLM 可能返回的 ````json` 代码块标记，然后用 `json.loads()` 解析，得到：

- `intents`：意图列表
- `user_queries`：每个意图对应的查询改写
- `follow_up_message`：需要向用户补充询问时的内容

### 4.3 根据识别结果分支

#### 分支一：追问或超出范围

满足以下任一条件时进入该分支：

- `intents` 包含 `out_of_scope`
- `follow_up_message` 非空

处理方式：

1. 将追问写入助手短期记忆
2. 更新当前实例的消息和对话历史
3. 返回追问内容
4. 返回 `False`，不缓存该回复

追问依赖当前上下文，直接缓存可能导致后续请求复用不合适的内容。

#### 分支二：没有识别到意图

如果 `intents` 为空且没有追问，返回：

```text
暂无结果
```

同时标记为不可缓存。

#### 分支三：单意图

当 `intents` 只有一个元素时：

```text
chat()
  -> _run_single_intent()
```

方法从 `user_queries` 中取出该意图对应的查询改写，然后执行单意图路由。

#### 分支四：多意图

当识别出多个意图时：

```text
chat()
  -> _plan_or_reflect()
  -> _react_loop()
```

先由 LLM 生成执行计划，再进入多步骤执行和反思流程。

## 5. 单意图执行流程

`_run_single_intent()` 是统一的单任务执行入口。

### 5.1 更新长期记忆和任务上下文

执行前先：

- 调用 `memory.update_entities(intent, query_str)` 保存意图和查询
- 调用 `memory.update_task_context(...)` 更新当前任务

### 5.2 查找目标 Agent

根据 `intent_agentname_dict` 查找意图对应的 Agent：

```text
意图 -> Agent 名称
```

如果意图不存在，返回：

```text
暂不支持此意图。
```

### 5.3 本地意图处理

如果目标 Agent 是 `__local__`，直接调用 `_local_agent()`。

当前本地处理主要用于 `attraction` 景点推荐：

```text
用户查询
  -> attraction_prompt
  -> 本地 LLM
  -> 景点推荐文本
```

### 5.4 远程 A2A Agent 处理

其他意图通过 A2A 客户端发送给远程子 Agent：

1. 构造 `SendMessageRequest`
2. 创建用户角色的 A2A Message
3. 通过客户端异步发送消息
4. 收集流式响应中的 Message 或 Task
5. 设置 150 秒客户端超时

远程返回可能是：

- 直接消息：直接提取文本
- `TASK_STATE_COMPLETED`：从 artifacts 提取结果
- `TASK_STATE_INPUT_REQUIRED`：提取远程 Agent 的追问
- 其他状态：返回不支持提示

### 5.5 本地二次总结

拿到远程 Agent 原始结果后，使用配置中的 `summary_prompt` 调用本地 LLM 二次整理。

如果配置中没有对应的总结提示词，则使用通用兜底模板：

```text
请把子代理返回的原始结果整理成通顺、专业的中文回复。
```

因此单意图远程调用的完整链路是：

```text
主 Agent
  -> A2A 子 Agent
  -> 子 Agent 内部 MCP 工具 / LLM
  -> 原始结果
  -> 主 Agent 本地 LLM 总结
  -> 最终回复
```

A2A 超时会返回：

```text
处理超时，请稍后重试。
```

其他远程调用异常通常返回：

```text
暂不支持此意图。
```

## 6. 多意图规划与 ReAct 流程

### 6.1 首次规划

`_plan_or_reflect()` 的 `observations` 为空时表示首次规划。

它向 LLM 提供：

- 短期对话历史
- 当前用户问题
- 意图列表
- 查询改写结果
- 已完成步骤结果（首次为空）

LLM 返回步骤列表，例如：

```json
[
  {
    "step": 1,
    "action": "查询北京天气",
    "intent": "query weather",
    "depends_on": 0
  },
  {
    "step": 2,
    "action": "查询北京到上海的机票",
    "intent": "query flight tickets",
    "depends_on": 0
  }
]
```

### 6.2 按依赖分组执行

`_execute_all_stepgroups()` 根据 `depends_on` 对步骤分组：

```text
同一依赖组：asyncio.gather 并行执行
不同依赖组：按依赖编号顺序串行执行
```

例如：

```text
第 1 组：查询天气、查询机票，并行
第 2 组：根据天气结果推荐景点，等待第 1 组完成
```

每一个步骤最终调用 `_execute_step()`，而 `_execute_step()` 又会调用 `_run_single_intent()`。

如果某个并行步骤抛出异常，`asyncio.gather(..., return_exceptions=True)` 会把异常转换为该步骤的结果文本，不会直接中断同组其他步骤。

### 6.3 反思与追加规划

`_react_loop()` 最多执行 3 轮：

1. 执行当前步骤组
2. 保存所有步骤结果
3. 将结果拼接为观察文本
4. 调用 `_plan_or_reflect()` 反思是否需要补充步骤
5. 如果返回新步骤，继续下一轮
6. 如果返回空列表，结束循环

如果当前所有步骤的 `depends_on` 都是 0，说明它们互相独立，第一轮全部完成后会跳过反思，直接进入结果汇总。

### 6.4 多结果汇总

ReAct 结束后根据结果数量处理：

- 无结果：返回 `暂无结果`
- 一个结果：直接返回该结果
- 多个结果：调用 `react_summary_prompt`，由本地 LLM 汇总成最终回复

## 7. 正常收尾

单意图或多意图得到最终结果后，`chat()` 会：

1. 将助手回复写入短期记忆
2. 同步到 `self.messages`
3. 更新 `conversation_history`
4. 记录日志
5. 返回：

```python
(response, True)
```

`True` 表示这是正常 AI 回复，上层可以将其写入缓存。

## 8. 异常收尾

`chat()` 使用统一的 `try/except` 包裹意图识别和后续执行流程。

发生异常时：

1. 生成失败消息：

   ```text
   [AI response][user_id=...] ：FAIL
   ```

2. 将失败消息写入助手短期记忆
3. 记录完整异常堆栈
4. 返回：

   ```python
   (err_msg, False)
   ```

异常结果不缓存，避免临时故障被上层缓存并反复返回。

## 9. 主要方法关系

```text
VoyageChatCore.__init__
  ├─ _add_a2aserver
  ├─ _get_a2aprompt
  ├─ _load_intent_info
  │    └─ _ensure_agent_card / _run_async
  ├─ _get_available_tools
  └─ _load_memory_from_db
       └─ ConversationMemory 的三个加载方法

VoyageChatCore.chat
  ├─ ConversationMemory.add_message(user)
  ├─ _intent_agent
  │    ├─ ConversationMemory.get_short_term_text
  │    ├─ ConversationMemory.get_profile_text
  │    └─ intent_prompt + LLM
  ├─ 单意图：_run_single_intent
  │    ├─ update_entities
  │    ├─ update_task_context
  │    ├─ _local_agent，或
  │    └─ A2A 子 Agent + 本地 LLM 总结
  ├─ 多意图：_plan_or_reflect
  │    └─ _react_loop
  │         ├─ _execute_all_stepgroups
  │         │    └─ _execute_step
  │         │         └─ _run_single_intent
  │         └─ react_summary_prompt + LLM
  └─ ConversationMemory.add_message(assistant)
```

## 10. 一句话总结

`chat_service_core.py` 是 SmartVoyage 的主控文件：它先加载 Agent 能力和用户记忆，再让 LLM 识别意图；简单请求直接路由到本地或远程 Agent，复杂请求经过规划、并行执行和反思，最后统一汇总回复并写回记忆。

## 11. GitNexus 分析依据

本仓库 GitNexus 索引为 `smartvoyage`，当前记录：

- 1,059 个节点
- 1,830 条关系
- 67 个聚类
- 61 条执行流

GitNexus 对 `VoyageChatCore`、`chat`、`_intent_agent`、`_run_single_intent`、`_plan_or_reflect`、`_react_loop` 和 `_execute_all_stepgroups` 的上下游关系已用于核对本文档。

当前 GitNexus 的 FTS 扩展未安装，关键词搜索处于降级状态，但符号上下文和影响分析可以正常读取。

## 12. 相关文件

- `core/chat_service_core.py`：主 Agent 核心编排
- `core/memory_manager.py`：用户记忆管理
- `core/prompts.py`：意图识别、规划、反思和汇总 Prompt
- `main.py`：对外服务层 `ChatService`
- `main_http_api.py`：HTTP API 网关
- `config.yaml`：A2A Agent、技能和总结提示词配置
- `docs/memory-manager.md`：`ConversationMemory` 业务说明
