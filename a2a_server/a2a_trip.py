"""
基于A2A的行程管家agent服务
MCP Streamable HTTP

迭代改进：python-a2a(Flask) → a2a-sdk(FastAPI)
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
from a2a.server.routes.fastapi_routes import add_a2a_routes_to_fastapi
from a2a.server.routes.agent_card_routes import create_agent_card_routes
from a2a.server.routes.jsonrpc_routes import create_jsonrpc_routes

# FastAPI 替代 Flask
from fastapi import FastAPI

# LLM & Agent 相关
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent
# langchain MCP客户端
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
# MCP行程服务：Streamable HTTP
MCP_TRIP_SERVER_CFG = {
    "trip_mcp": {
        "url": f"http://{CONFIG.MCP_TRIP_HOST}:{CONFIG.MCP_TRIP_PORT}/mcp",
        "transport": "streamable-http",
    }
}
# 当前A2A行程服务地址
A2A_SELF_URL = f"http://{CONFIG.A2A_TRIP_HOST}:{CONFIG.A2A_TRIP_PORT}"

# 初始化大模型
llm = ChatOpenAI(
    model=CONFIG.LLM_MODEL,
    base_url=CONFIG.LLM_BASE_URL,
    api_key=CONFIG.LLM_API_KEY,
    temperature=CONFIG.LLM_TEMPERATURE
)

# ===================== Agent技能名片（a2a-sdk protobuf格式）
trip_agent_card = AgentCard(
    name=CONFIG.A2A_TRIP_NAME,
    description="基于LangChain+MCP(Streamable HTTP)提供租车/旅游团/保险查询与预定的独立子代理",
    capabilities=AgentCapabilities(streaming=False, push_notifications=False),
    skills=[
        AgentSkill(
            id="query_car_rental",
            name="query car rental",
            description="查询租车信息，支持按取还车城市、日期、车型筛选",
            examples=["租车 成都 5月1日", "成都租SUV 2026-05-01"],
        ),
        AgentSkill(
            id="query_tour_group",
            name="query tour group",
            description="通过语义搜索查询旅游团信息",
            examples=["想看雪山的短途旅行", "成都熊猫主题一日游"],
        ),
        AgentSkill(
            id="query_insurance",
            name="query insurance",
            description="查询旅行保险产品",
            examples=["有什么旅行保险", "境外旅游保险"],
        ),
        AgentSkill(
            id="order_car_rental",
            name="order car rental",
            description="预订租车服务",
            examples=["帮我租车", "预订租车", "5月1日成都租SUV 2辆", "租了"],
        ),
        AgentSkill(
            id="order_tour_group",
            name="order tour group",
            description="报名旅游团",
            examples=["报名川西小环线三日游 3人"],
        ),
        AgentSkill(
            id="order_insurance",
            name="order insurance",
            description="购买旅行保险",
            examples=["买一份综合型保险 6月1日生效"],
        ),
    ],
    default_input_modes=["text/plain"],
    default_output_modes=["text/plain"],
)


# ===================== 核心行程查询异步逻辑
async def query_trip(conversation: str) -> dict:
    """接收用户自然语言，调用MCP行程工具获取结果
    返回统一格式 {status: success/error, message: 文本}
    """
    mcp_client = MultiServerMCPClient(
        MCP_TRIP_SERVER_CFG
    )
    tools = await mcp_client.get_tools()

    now_cn = datetime.now(pytz.timezone("Asia/Shanghai"))
    today_str = now_cn.strftime("%Y-%m-%d")

    agent_system_prompt = f"""你是专业行程管家助手，
    仅能调用提供的行程工具（租车/旅游团/保险），或帮助用户进行预定（租车/旅游团/保险），
    禁止编造行程数据。
    规则：
    1. 用户说的明天、后天、未来N天，
        基于今日{today_str}转换为标准YYYY-MM-DD日期；
    2. 仔细分析用户问题，提取必要参数：
        - 租车：取车城市、还车城市、日期、车型；
        - 旅游团：使用语义搜索，query_text 是用户的自然语言描述；
        - 保险：可不传类型参数（返回全部保险）；
    3. 用户提问缺少必要参数，
        直接反问用户补齐（请提供取车城市、请提供日期），不能自行填充；
    4. 参数齐全后调用对应的行程工具查询数据库；
    5. 查询结果用通顺中文整理展示；
    6. 预定操作需确认后再执行；
    7. 无匹配行程数据时统一回复：
        未找到相关行程数据，请确认或修改查询条件。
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
class TripAgentExecutor(AgentExecutor):
    """行程管家 Agent 执行器"""

    async def execute(self, context, event_queue):
        query = context.get_user_input()
        logger.info(f"收到用户行程查询（execute）：{query}")

        try:
            query_result = await query_trip(query)
            logger.info(f"MCP工具返回结果：{query_result}")
            reply = query_result.get("message", "未知查询异常，请重试")

            if query_result["status"] == "success":
                if "请提供" in reply:
                    await event_queue.enqueue_event(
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
executor = TripAgentExecutor()
task_store = InMemoryTaskStore()
request_handler = LegacyRequestHandler(
    agent_executor=executor,
    task_store=task_store,
    agent_card=trip_agent_card,
)

app = FastAPI(title=CONFIG.A2A_TRIP_NAME)

add_a2a_routes_to_fastapi(
    app,
    agent_card_routes=create_agent_card_routes(trip_agent_card),
    jsonrpc_routes=create_jsonrpc_routes(
        request_handler=request_handler,
        rpc_url="/",
        enable_v0_3_compat=True,
    ),
)


# ===================== 程序启动入口 =====================
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "a2a_server.a2a_trip:app",
        host=CONFIG.A2A_TRIP_HOST,
        port=CONFIG.A2A_TRIP_PORT,
        log_level="info",
    )
