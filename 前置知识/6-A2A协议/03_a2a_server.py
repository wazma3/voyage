# 6.3.3 服务端组装与启动
# a2a-sdk: 用 FastAPI + add_a2a_routes_to_fastapi 组装 A2A 服务
# 四步：定义名片 → 定义执行器 → 组装 → 启动
#
# 整体流程：
#   客户端 → JSON-RPC POST / → RequestHandler 分发 → AgentExecutor.execute() 执行业务
#   AgentExecutor 通过 TaskUpdater 把结果写入 event_queue → 客户端拿到响应
#
# 核心组件关系：
#   AgentCard（名片）  → 告诉别人"我是谁、能干什么"
#   AgentExecutor（执行器）→ 实际干活的逻辑（查天气、查票务等）
#   TaskStore（任务存储）→ 记录任务状态（进行中/已完成/失败）
#   RequestHandler（请求处理器）→ 把三者串起来，接收请求 → 调执行器 → 更新任务状态
#   FastAPI + add_a2a_routes_to_fastapi → 把 RequestHandler 挂到 HTTP 路由上

from a2a.types import AgentCard, AgentSkill, AgentCapabilities, AgentInterface, Part
from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,   # 一键挂载 A2A 所有标准路由到 FastAPI
    create_agent_card_routes,    # 创建 AgentCard 路由（GET /.well-known/agent.json）
    create_jsonrpc_routes,       # 创建 JSON-RPC 路由（POST /）
)
from fastapi import FastAPI


# ---- 1. 定义 AgentCard（名片） ----
# AgentCard 就是 Agent 的"身份证"，客户端通过它发现这个 Agent、了解它能做什么
agent_card = AgentCard(
    name="WeatherAgent",                          # Agent 名称
    description="天气查询智能体",                   # 描述，客户端用来判断是否匹配
    capabilities=AgentCapabilities(streaming=False),  # 能力声明：False=不支持流式输出
    skills=[AgentSkill(
        id="query_weather",                       # 技能唯一标识
        name="query weather",                     # 技能名称
        description="查询指定城市的天气",            # 技能描述，客户端用来匹配意图
    )],
    default_input_modes=["text/plain"],           # 支持的输入格式（纯文本）
    default_output_modes=["text/plain"],          # 支持的输出格式（纯文本）
    supported_interfaces=[AgentInterface(         # 支持的通信接口
        url="http://127.0.0.1:5008/",             # 服务地址
        protocol_binding="JSONRPC",               # 协议绑定：JSON-RPC
    )],
)


# ---- 2. 定义 AgentExecutor（执行器） ----
# AgentExecutor 是实际干活的类，必须实现 execute() 和 cancel() 两个方法
class WeatherAgentExecutor(AgentExecutor):
    async def execute(self, context, event_queue):
        """
        核心业务逻辑入口
        参数:
            context: 请求上下文，包含用户输入、任务ID等信息
            event_queue: 事件队列，通过 TaskUpdater 往里写结果
        """
        # 从上下文中提取用户输入的文本
        query = context.get_user_input()

        # TaskUpdater 是用来往 event_queue 里写结果的工具类
        # 需要传入：事件队列、任务ID、上下文ID
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)

        # 模拟业务处理：拼接结果（实际项目中这里会调数据库/API）
        result = f"{query} -> 晴天 25°C"

        # 把结果作为 artifact（产物）写入事件队列
        # Part(text=...) 表示纯文本内容
        await updater.add_artifact(parts=[Part(text=result)])

        # 标记任务完成，客户端会收到完成通知
        await updater.complete()

    async def cancel(self, context, event_queue):
        """
        取消任务时的处理逻辑
        当客户端主动取消任务时，会调用这个方法
        """
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.cancel()


# ---- 3. 组装：Executor + TaskStore + Card → RequestHandler → FastAPI ----
# 把三个核心组件实例化
executor = WeatherAgentExecutor()    # 执行器：实际干活的
task_store = InMemoryTaskStore()     # 任务存储：内存版，记录任务状态（生产环境可换数据库版）

# RequestHandler 是中枢：接收 JSON-RPC 请求 → 调 executor 执行 → 用 task_store 记录状态
request_handler = DefaultRequestHandler(
    agent_executor=executor,         # 绑定执行器
    task_store=task_store,           # 绑定任务存储
    agent_card=agent_card,           # 绑定名片（用于响应客户端的名片查询）
)

# 创建 FastAPI 应用
app = FastAPI(title="WeatherAgent")

# 挂载 A2A 标准路由到 FastAPI
# 这一步完成后，FastAPI 就有了两个标准端点：
#   GET  /.well-known/agent.json → 返回 AgentCard（名片）
#   POST /                       → JSON-RPC 入口（处理任务请求）
add_a2a_routes_to_fastapi(
    app,
    agent_card_routes=create_agent_card_routes(agent_card),  # 名片路由
    jsonrpc_routes=create_jsonrpc_routes(
        request_handler=request_handler,  # 请求处理器
        rpc_url="/",                      # JSON-RPC 端点路径
        enable_v0_3_compat=True,          # 兼容 A2A 协议 v0.3 版本
        # A2A v0.3 支持 http json(restful api) 和 Json rpc
        # A2A v1.0 仅支持 Json rpc(仅支持 POST 请求)
    ),
)


# ---- 4. 启动 ----
# 用 uvicorn 启动 FastAPI 应用，监听 5008 端口
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=5008)
