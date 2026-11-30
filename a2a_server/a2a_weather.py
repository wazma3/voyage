"""
基于A2A的天气查询agent服务
MCP Streamable HTTP

迭代改进：python-a2a(Flask) → a2a-sdk(FastAPI)

PS: 以天气查询为例 、 生产提示词参考：
1. 工具函数 mcp tool
    1.0. 在 mcp_tools/weather_tools.py 中实现 WeatherCollector 类：
        a. 和风天气API、动态获取城市location_id：
            API url 是...
            官方文档地址是...
            API KEY是...
            API HOST是...
            使用requests包实现、函数名是...、入参city是城市名字
        b. 和风天气API、基于location_id获取指定城市实时的天气：
            API url 是...
            API KEY是...
            API HOST是...
            官方文档地址是...
            使用requests包实现、函数名是...、入参location_id
        c. 和风天气API、基于location_id获取指定城市FORECAST_DAYS天的天气预报数据：
            API url 是...
            API KEY是...
            API HOST是...
            官方文档地址是...
            使用requests包实现、函数名是...、入参location_id
            FORECAST_DAYS是具体的天数，7天，该值放到初始化函数中
        d. _create_db函数，没库就创建库，有库就跳过，库名是voyage
            有没有该库，都 use voyage，在初始化函数中初始化数据库连接对象
            数据库连接需要 ip、port、username、pwd、charset
                都从配置utils/config.py中获取
                数据库连接对象 设置为 自动提交
        e. _create_table函数，没表就创建表，有表就跳过，表名是weather_data
            weather_data这个表和data_init/mysql_init.py中的同名表是一个表
        f. _ensure_connection、_need_refresh、_get_last_update_time三个函数
        g. save_weather 函数
        h. run_once函数
        i. start_scheduler函数
        j. 实现__del__函数

2. mcp server
    2.1. 用 fastmcp 的 FastMCP 实现 mcp server
    2.2. 导入 工具函数，并用装饰器进行注册
    2.3. 创建 mcp server 的 app对象，使用streamable-http的方式
    2.4. 使用拦截+透传的方式，增加 /health 服务健康检测接口
    2.5. 在代码中用uvicorn启动 mcp server 的 app

3. a2a server（迭代后：a2a-sdk + FastAPI）
    使用langchain的MultiServerMCPClient作为mcp client，获取tools
    使用langchain的ChatOpenAI和create_agent分别构建llm和agent
    使用a2a_sdk的AgentExecutor实现agent executor
    使用FastAPI + add_a2a_routes_to_fastapi构建HTTP服务
    使用uvicorn启动（替代waitress）
"""
import asyncio
import threading
from datetime import datetime
import pytz

# ===================== a2a-sdk 导入（替代 python-a2a）=====================
from a2a.types import (
    AgentCard, AgentSkill, AgentCapabilities,
    Role, TaskState,
    Message, Part, TaskStatus, Artifact,
    TaskStatusUpdateEvent, TaskArtifactUpdateEvent,
)
from a2a.server.agent_execution.agent_executor import AgentExecutor
from a2a.server.request_handlers.default_request_handler import LegacyRequestHandler
from a2a.server.tasks.inmemory_task_store import InMemoryTaskStore
from a2a.server.routes.fastapi_routes import add_a2a_routes_to_fastapi # todo 创建a2a的路由到fastapi
from a2a.server.routes.agent_card_routes import create_agent_card_routes
from a2a.server.routes.jsonrpc_routes import create_jsonrpc_routes

# FastAPI 替代 Flask
from fastapi import FastAPI

# LLM & Agent 相关
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent
# langchain MCP适配器
from langchain_mcp_adapters.client import MultiServerMCPClient

# 项目公共工具
from utils import logger
from utils import CONFIG

# ===================== 线程局部事件循环=====================
_loop_local = threading.local()


def _run_async(coro):
    """复用当前线程的事件循环执行协程，避免 asyncio.run() 每次新建 loop"""
    loop = getattr(_loop_local, "loop", None)
    if loop is None or loop.is_closed():
        loop = asyncio.new_event_loop()
        _loop_local.loop = loop
    return loop.run_until_complete(coro)


# ===================== 全局配置
# MCP天气服务：Streamable HTTP
MCP_WEATHER_SERVER_CFG = {
    "weather_mcp": {
        "url": f"http://{CONFIG.MCP_WEATHER_HOST}:{CONFIG.MCP_WEATHER_PORT}/mcp",
        "transport": "streamable-http",
    }
}
# 当前A2A天气服务地址
A2A_SELF_URL = f"http://{CONFIG.A2A_WEATHER_HOST}:{CONFIG.A2A_WEATHER_PORT}"

# 初始化大模型
llm = ChatOpenAI(
    model=CONFIG.LLM_MODEL,
    base_url=CONFIG.LLM_BASE_URL,
    api_key=CONFIG.LLM_API_KEY,
    temperature=CONFIG.LLM_TEMPERATURE
)

# ===================== Agent技能名片（a2a-sdk protobuf格式）
weather_agent_card = AgentCard(
    name=CONFIG.A2A_WEATHER_NAME,
    description="基于LangChain+MCP(Streamable HTTP)提供自然语言天气查询的独立子代理",
    capabilities=AgentCapabilities(streaming=False, push_notifications=False),
    skills=[
        AgentSkill(
            id="query_weather",
            name="query weather",
            description="解析自然语言查询天气（历史预报+实时天气），支持单日/多日范围，信息缺失时主动追问用户",
            examples=["郑州今天天气", "北京未来5天天气", "上海现在实时天气", "2026-06-27上海气温"],
        ),
    ],
    default_input_modes=["text/plain"],
    default_output_modes=["text/plain"],
)


# ===================== 核心天气查询异步逻辑
async def query_weather(conversation: str) -> dict:
    """
    接收用户自然语言，调用MCP天气工具获取结果
    返回统一格式 {status: success/error, message: 文本}
    """
    mcp_client = MultiServerMCPClient(
        MCP_WEATHER_SERVER_CFG
    )
    tools = await mcp_client.get_tools()

    now_cn = datetime.now(pytz.timezone("Asia/Shanghai"))
    today_str = now_cn.strftime("%Y-%m-%d")

    agent_system_prompt = f"""你是专业天气查询助手，
    仅能调用提供的天气工具（query_weather 查历史/预报，query_weather_now 查实时），
    禁止编造天气数据。
    规则：
    1. 用户说"现在""当前""实时""今天"，或未指定日期时，调用 query_weather_now；
        用户说"明天""后天"或指定日期时，调用 query_weather；
    2. 用户说的明天、后天、未来N天，
        基于今日{today_str}转换为标准YYYY-MM-DD日期；
    3. 用户提问缺少城市，直接反问用户补齐(请提供城市)，不能自行填充；
    4. 参数齐全后调用对应天气工具；
    5. 查到数据后用通顺中文整理：
        城市、日期/实时、气温、湿度、风向、降水量全部展示；
    6. 无匹配天气数据时统一回复：
        未找到相关天气数据，请确认或修改查询条件。
    """
    agent = create_agent(
        model=llm,
        tools=tools,
        system_prompt=agent_system_prompt)

    try:
        agent_resp = await agent.ainvoke({
            "messages": [
                {"role": "user", "content": conversation}
            ]
        })

        msg_list = agent_resp.get("messages", [])

        if msg_list and hasattr(msg_list[-1], "content"):
            final_text = msg_list[-1].content
            status = "success"
        else:
            final_text = ""
            status = "error"

        return {
            "status": status,
            "message": final_text
        }

    except Exception as e:
        logger.exception('A2Aserver执行异常')
        return {
            "status": "error",
            "message": str(e)
        }


# ===================== AgentExecutor 实现（替代原 A2AServer）=====================
class WeatherAgentExecutor(AgentExecutor):
    """天气查询 Agent 执行器"""

    async def execute(self, context, event_queue):
        query = context.get_user_input()
        logger.info(f"收到用户天气查询（execute）：{query}")

        try:
            query_result = await query_weather(query)
            logger.info(f"MCP工具返回结果：{query_result}")
            reply = query_result.get("message", "未知查询异常，请重试")

            if query_result["status"] == "success":
                if "请提供" in reply:
                    await event_queue.enqueue_event(
                        # todo 加上任务状态更新事件
                        TaskStatusUpdateEvent(
                            task_id=context.task_id,
                            context_id=context.context_id,
                            status=TaskStatus(
                                state=TaskState.TASK_STATE_INPUT_REQUIRED,
                                message=Message(
                                    role=Role.ROLE_AGENT,
                                    parts=[Part(text=reply)],
                                ),
                            ),
                        )
                    )
                else:
                    await event_queue.enqueue_event(
                        TaskArtifactUpdateEvent(
                            task_id=context.task_id,
                            context_id=context.context_id,
                            artifact=Artifact(
                                artifact_id="result",
                                parts=[Part(text=reply)],
                            ),
                            last_chunk=True,
                        )
                    )
                    await event_queue.enqueue_event(
                        TaskStatusUpdateEvent(
                            task_id=context.task_id,
                            context_id=context.context_id,
                            status=TaskStatus(
                                state=TaskState.TASK_STATE_COMPLETED,
                            ),
                        )
                    )
            else:
                await event_queue.enqueue_event(
                    TaskStatusUpdateEvent(
                        task_id=context.task_id,
                        context_id=context.context_id,
                        status=TaskStatus(
                            state=TaskState.TASK_STATE_FAILED,
                            message=Message(
                                role=Role.ROLE_AGENT,
                                parts=[Part(text=reply)],
                            ),
                        ),
                    )
                )

        except Exception as e:
            logger.error(f"执行异常：{e}")
            await event_queue.enqueue_event(
                TaskStatusUpdateEvent(
                    task_id=context.task_id,
                    context_id=context.context_id,
                    status=TaskStatus(
                        state=TaskState.TASK_STATE_FAILED,
                        message=Message(
                            role=Role.ROLE_AGENT,
                            parts=[Part(text=f"服务处理失败：{e}")],
                        ),
                    ),
                )
            )

    async def cancel(self, context, event_queue):
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                task_id=context.task_id,
                context_id=context.context_id,
                status=TaskStatus(
                    state=TaskState.TASK_STATE_CANCELED,
                ),
            )
        )


# ===================== 组装 FastAPI 应用（替代 Flask）=====================
executor = WeatherAgentExecutor()
task_store = InMemoryTaskStore()
request_handler = LegacyRequestHandler(
    agent_executor=executor,
    task_store=task_store,
    agent_card=weather_agent_card,
)

app = FastAPI(title=CONFIG.A2A_WEATHER_NAME)


# 自定义健康检查接口（保留原来的设计）
@app.get("/health")
async def health_check():
    """健康检查端点"""
    return {"status": "healthy"}


# 挂载 A2A 路由
add_a2a_routes_to_fastapi(
    app,
    agent_card_routes=create_agent_card_routes(weather_agent_card),
    jsonrpc_routes=create_jsonrpc_routes(
        request_handler=request_handler,
        rpc_url="/",
        enable_v0_3_compat=True,
    ),
)


# ===================== 程序启动入口 =====================
if __name__ == "__main__":
    import uvicorn

    # 1. 本地开发调试启动方式
    uvicorn.run(
        "a2a_server.a2a_weather:app",
        host=CONFIG.A2A_WEATHER_HOST,
        port=CONFIG.A2A_WEATHER_PORT,
        log_level="info",
    )

    # 2. Docker部署启动方式
    '''
    Dockerfile中：
    CMD ["uvicorn", "a2a_server.a2a_weather:app", "--host", "0.0.0.0", "--port", "6001"]
    
    构建镜像后、启动容器
    docker run -d -p xxxx:6001 --name 自定义容器名 镜像名
    '''
