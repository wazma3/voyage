# 6.5.1 天气Agent（独立服务）
#
# 最简单的 A2A Agent 示例：不依赖 MCP，不依赖 LLM，直接返回模拟数据
# 用于演示 A2A 协议的基本结构
#
# 与 05_a2a_agent_server.py 的区别：
#   - 本文件：纯模拟数据，无外部依赖，适合快速理解 A2A 结构
#   - 05 文件：MCP工具 + LLM推理，是完整的智能 Agent
#
# 运行：uvicorn 启动在 5008 端口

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


# ---- AgentCard 名片 ----
# 告诉客户端"我是谁、能干什么"
agent_card = AgentCard(
    name="WeatherAgent",                        # Agent 名称（路由时用来匹配）
    description="天气查询智能体",                 # 描述
    capabilities=AgentCapabilities(streaming=False),  # 不支持流式
    skills=[AgentSkill(
        id="query_weather",                     # 技能 ID
        name="query weather",                   # 技能名称
        description="查询指定城市的天气",          # 技能描述
        examples=["查询北京的天气"],               # 示例（帮助客户端理解能力）
    )],
    default_input_modes=["text/plain"],         # 输入格式
    default_output_modes=["text/plain"],        # 输出格式
    supported_interfaces=[AgentInterface(       # 通信接口
        url="http://127.0.0.1:5008/",           # 服务地址（5008 端口）
        protocol_binding="JSONRPC",             # JSON-RPC 协议
    )],
)


# ---- AgentExecutor 执行器 ----
# 实际干活的类：接收查询 → 处理 → 返回结果
class WeatherAgentExecutor(AgentExecutor):
    async def execute(self, context, event_queue):
        """处理用户查询：根据城市返回模拟天气数据"""
        query = context.get_user_input()          # 提取用户输入
        print(f"[WeatherAgent] 收到查询: {query}")
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)

        # 模拟天气查询结果（根据城市关键词匹配）
        if "北京" in query:
            weather_result = "北京：晴天，25°C，湿度40%"
        elif "上海" in query:
            weather_result = "上海：多云，28°C，湿度65%"
        elif "郑州" in query:
            weather_result = "郑州：晴转多云，30°C，湿度55%"
        else:
            weather_result = f"抱歉，暂无{query}的天气数据"

        # 发布结果并标记完成
        await updater.add_artifact(parts=[Part(text=weather_result)])
        await updater.complete()

    async def cancel(self, context, event_queue):
        """取消任务时的处理"""
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.cancel()


# ---- 组装 & 启动 ----
# 实例化执行器
executor = WeatherAgentExecutor()

# 创建 FastAPI 应用
app = FastAPI(title="WeatherAgent")

# 挂载 A2A 标准路由（完成后有两个端点：
#   GET  /.well-known/agent.json → 返回 AgentCard
#   POST /                       → JSON-RPC 入口）
add_a2a_routes_to_fastapi(
    app,
    agent_card_routes=create_agent_card_routes(agent_card),  # 名片路由
    jsonrpc_routes=create_jsonrpc_routes(
        request_handler=DefaultRequestHandler(               # 请求处理器
            agent_executor=executor,                         # 绑定执行器
            task_store=InMemoryTaskStore(),                  # 内存任务存储
            agent_card=agent_card,                           # 绑定名片
        ),
        rpc_url="/",                                         # JSON-RPC 端点
        enable_v0_3_compat=True,                             # 兼容 v0.3 协议
    ),
)

# 启动服务：监听 5008 端口
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=5008)
