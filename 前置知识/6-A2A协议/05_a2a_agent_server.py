# 6.4.2 A2A Agent Server - 天气Agent（MCP工具 + LLM推理）
#
# 架构：A2A Executor + MCP Client + LLM Agent
#
# 完整请求流程：
#
#   客户端 ──JSON-RPC──→ A2A Server(8005)
#                              │
#                              ▼
#                     WeatherAgentExecutor.execute()
#                              │
#                    ┌─────────┴─────────┐
#                    ▼                   ▼
#              连接 MCP Server      创建 Agent
#              (6005) 获取工具      (LLM + 工具)
#                    │                   │
#                    └─────────┬─────────┘
#                              ▼
#                     Agent.ainvoke() 执行
#                              │
#                    ┌─────────┴─────────┐
#                    ▼                   ▼
#              LLM 决定调用工具    LLM 整理结果
#              → MCP工具执行       → 返回最终回复
#                    │                   │
#                    └─────────┬─────────┘
#                              ▼
#                     TaskUpdater 发布结果
#                              │
#                              ▼
#                        客户端收到响应

from a2a.types import (
    AgentCard, AgentSkill, AgentCapabilities, AgentInterface,
    Role, Message, Part,
)
from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,
    create_agent_card_routes,
    create_jsonrpc_routes,
)
from fastapi import FastAPI

# LLM & Agent
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent
from langchain_mcp_adapters.client import MultiServerMCPClient

import os

# ---- MCP 服务配置 ----
# 告诉 Executor 去哪里获取工具
MCP_SERVER_CFG = {
    "weather_mcp": {                           # 服务标识（可自定义）
        "url": "http://127.0.0.1:6005/mcp",    # MCP Server 地址（必须加 /mcp 后缀）
        "transport": "streamable-http",         # 传输协议：Streamable HTTP
        # MCP 连接超时配置（可选）：如果 MCP Server 响应慢，可以加 timeout
        # "timeout": 30,  # 单位：秒
    }
}

# ---- LLM 初始化 ----
# 使用阿里云 DashScope 的 OpenAI 兼容接口
llm = ChatOpenAI(
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",  # API 地址
    api_key=os.environ.get("AliApiKey"),        # 从环境变量读取 API Key
    model="qwen3.7-flash-2026-07-15",           # 模型名称
    temperature=0.1,                            # 温度：越低越确定，越高越随机
    timeout=60,                                 # 超时时间（秒），工具调用链路可能需要较长时间
)


# ---- AgentCard 名片 ----
# 告诉客户端"我是谁、能干什么"
agent_card = AgentCard(
    name="WeatherAgent",                        # Agent 名称
    description="查询天气的智能体",               # 描述，用于客户端匹配
    capabilities=AgentCapabilities(streaming=False),  # 能力声明：不支持流式
    skills=[AgentSkill(
        id="query_weather",                     # 技能 ID
        name="query weather",                   # 技能名称
        description="查询指定城市的天气",          # 技能描述，客户端用来匹配意图
    )],
    default_input_modes=["text/plain"],         # 输入格式：纯文本
    default_output_modes=["text/plain"],        # 输出格式：纯文本
    supported_interfaces=[AgentInterface(       # 通信接口
        url="http://127.0.0.1:8005/",           # 服务地址
        protocol_binding="JSONRPC",             # 协议：JSON-RPC
    )],
)


# ---- AgentExecutor 执行器 ----
# 核心：实际干活的类，必须继承 AgentExecutor 并实现 execute() 和 cancel()
class WeatherAgentExecutor(AgentExecutor):
    """天气Agent执行器：通过MCP获取工具，用LLM推理"""

    async def execute(self, context, event_queue):
        """
        核心业务逻辑
        :param context: 请求上下文，包含用户输入、任务ID等
        :param event_queue: 事件队列，通过 TaskUpdater 往里写结果
        """
        # 从上下文提取用户输入
        query = context.get_user_input()
        print(f"[WeatherAgent] 收到查询: {query}")

        # TaskUpdater 是用来往 event_queue 写结果的工具
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)

        try:
            # ========== 步骤1：连接 MCP 服务，获取工具 ==========
            # MultiServerMCPClient 会连接到配置的 MCP Server，拉取工具列表
            mcp_client = MultiServerMCPClient(MCP_SERVER_CFG)
            tools = await mcp_client.get_tools()  # 获取到 [get_weather] 工具

            # ========== 步骤2：创建 Agent（LLM + MCP工具）==========
            # create_agent 把 LLM 和工具绑定，让 LLM 能调用工具
            agent = create_agent(
                model=llm,
                tools=tools,
                system_prompt="你是天气查询助手，使用工具查询天气，不要编造数据。",
            )

            # ========== 步骤3：调用 Agent 处理用户请求 ==========
            # Agent 会自动执行：LLM推理 → 调用工具 → LLM整理 → 返回结果
            result = await agent.ainvoke({
                "messages": [{"role": "user", "content": query}]
            })
            # 提取最后一条消息作为回复
            reply = result["messages"][-1].content

            # ========== 步骤4：发布结果 ==========
            # 把结果作为 artifact（产物）写入事件队列
            await updater.add_artifact(parts=[Part(text=reply)])
            # 标记任务完成
            await updater.complete()

        except Exception as e:
            # 异常情况：标记任务失败，把错误信息返回给客户端
            await updater.failed(
                message=Message(role=Role.ROLE_AGENT, parts=[Part(text=str(e))])
            )

    async def cancel(self, context, event_queue):
        """取消任务时的处理逻辑"""
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.cancel()


# ---- 组装 FastAPI 应用 ----
# 把三个核心组件实例化并串联
executor = WeatherAgentExecutor()    # 执行器：实际干活的
task_store = InMemoryTaskStore()     # 任务存储：内存版，记录任务状态

# RequestHandler 是中枢：接收请求 → 调执行器 → 更新任务状态
request_handler = DefaultRequestHandler(
    agent_executor=executor,         # 绑定执行器
    task_store=task_store,           # 绑定任务存储
    agent_card=agent_card,           # 绑定名片（响应客户端查询）
)

# 创建 FastAPI 应用
app = FastAPI(title="WeatherAgent")

# 挂载 A2A 标准路由到 FastAPI
# 完成后 FastAPI 有两个端点：
#   GET  /.well-known/agent.json → 返回 AgentCard
#   POST /                       → JSON-RPC 入口
add_a2a_routes_to_fastapi(
    app,
    agent_card_routes=create_agent_card_routes(agent_card),  # 名片路由
    jsonrpc_routes=create_jsonrpc_routes(
        request_handler=request_handler,  # 请求处理器
        rpc_url="/",                      # JSON-RPC 端点路径
        enable_v0_3_compat=True,          # 兼容 A2A v0.3 协议
    ),
)


# ---- 启动 ----
# 用 uvicorn 启动 FastAPI 应用，监听 8005 端口
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8005)
