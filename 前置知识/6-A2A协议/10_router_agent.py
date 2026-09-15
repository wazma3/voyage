# 6.5.4 路由Agent服务端 - 用LLM自动识别意图并分发
#
# 功能：接收用户查询 → LLM识别意图 → 返回对应的 Agent 名称
#
# 执行流程：
#   用户查询 ──→ RouterAgent(5555)
#                    │
#                    ├─→ LLM 意图识别
#                    │   "查天气" → "WeatherAgent"
#                    │   "订票"   → "TicketAgent"
#                    │
#                    └─→ 返回 Agent 名称给客户端
#
# 与 07/08 的区别：
#   - 07/08：直接返回模拟数据（天气/票务）
#   - 本文件：用 LLM 判断意图，返回应该交给哪个 Agent
#
# 运行：uvicorn 启动在 5555 端口

import os
from a2a.types import AgentCard, AgentSkill, AgentCapabilities, AgentInterface, Part
from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,
    create_agent_card_routes,
    create_jsonrpc_routes,
)
from fastapi import FastAPI
from langchain_openai import ChatOpenAI


# ---- LLM 初始化 ----
# 使用阿里云 DashScope 的 OpenAI 兼容接口
# 这里用 LLM 来做意图识别：判断用户想查天气还是订票
llm = ChatOpenAI(
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",  # API 地址
    api_key=os.environ.get("AliApiKey"),        # 从环境变量读取 API Key
    model="qwen3.7-flash-2026-07-15",           # 模型名称
    temperature=0.1,                            # 温度：越低越确定，意图识别需要稳定输出
)

# ---- AgentCard 名片 ----
# 告诉客户端"我是谁、能干什么"
router_card = AgentCard(
    name="RouterAgent",                         # Agent 名称
    description="大模型路由智能体，识别用户意图分发任务",  # 描述
    capabilities=AgentCapabilities(streaming=False),  # 不支持流式
    skills=[AgentSkill(
        id="route_query",                       # 技能 ID
        name="route query",                     # 技能名称
        description="识别用户查询意图并输出路由指令",  # 技能描述
    )],
    default_input_modes=["text/plain"],         # 输入格式
    default_output_modes=["text/plain"],        # 输出格式
    supported_interfaces=[AgentInterface(       # 通信接口
        url="http://127.0.0.1:5555/",           # 服务地址（5555 端口）
        protocol_binding="JSONRPC",             # JSON-RPC 协议
    )],
)


# ---- AgentExecutor 执行器 ----
# 核心逻辑：用 LLM 判断用户意图，返回目标 Agent 名称
class RouterAgentExecutor(AgentExecutor):
    async def execute(self, context, event_queue):
        """处理用户查询：用 LLM 识别意图，返回 Agent 名称"""
        query = context.get_user_input()          # 提取用户输入
        print(f"[RouterAgent] 收到查询: {query}")
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)

        # ========== 用 LLM 做意图识别 ==========
        # 提示词：让 LLM 判断意图，只输出 Agent 名称
        resp = await llm.ainvoke(f"""
        判断用户需求是【天气查询】还是【车票预订】，只输出对应关键词：
        WeatherAgent 或 TicketAgent
        用户问题：{query}
        """)
        # 提取 LLM 输出并清理空白字符
        agent_name = resp.content.strip()
        print(f"[RouterAgent] 路由结果: {agent_name}")

        # 返回目标 Agent 名称给客户端
        await updater.add_artifact(parts=[Part(text=agent_name)])
        await updater.complete()

    async def cancel(self, context, event_queue):
        """取消任务时的处理"""
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.cancel()


# ---- 组装 & 启动 ----
# 实例化执行器
executor = RouterAgentExecutor()

# 创建 FastAPI 应用
app = FastAPI(title="RouterAgent")

# 挂载 A2A 标准路由（完成后有两个端点：
#   GET  /.well-known/agent.json → 返回 AgentCard
#   POST /                       → JSON-RPC 入口）
add_a2a_routes_to_fastapi(
    app,
    agent_card_routes=create_agent_card_routes(router_card),  # 名片路由
    jsonrpc_routes=create_jsonrpc_routes(
        request_handler=DefaultRequestHandler(                # 请求处理器
            agent_executor=executor,                          # 绑定执行器
            task_store=InMemoryTaskStore(),                   # 内存任务存储
            agent_card=router_card,                           # 绑定名片
        ),
        rpc_url="/",                                          # JSON-RPC 端点
        enable_v0_3_compat=True,                              # 兼容 v0.3 协议
    ),
)

# 启动服务：监听 5555 端口
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=5555)
