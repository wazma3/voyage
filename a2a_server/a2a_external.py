"""
基于A2A的外部数据源agent服务（飞常准/博查/高德）
MCP Streamable HTTP

迭代改进：将外部数据源统一封装为A2A Agent，使意图识别可路由
"""
import asyncio
import threading
from datetime import datetime
import pytz

# ===================== a2a-sdk 导入 =====================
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

from fastapi import FastAPI

from langchain_openai import ChatOpenAI
from langchain.agents import create_agent
from langchain_mcp_adapters.client import MultiServerMCPClient

from utils import logger
from utils import CONFIG

# ===================== 线程局部事件循环 =====================
_loop_local = threading.local()


def _run_async(coro):
    """复用当前线程的事件循环执行协程"""
    loop = getattr(_loop_local, "loop", None)
    if loop is None or loop.is_closed():
        loop = asyncio.new_event_loop()
        _loop_local.loop = loop
    return loop.run_until_complete(coro)


# ===================== 全局配置
# MCP外部数据源服务：Streamable HTTP
MCP_EXTERNAL_SERVER_CFG = {
    "external_mcp": {
        "url": f"http://{CONFIG.MCP_EXTERNAL_HOST}:{CONFIG.MCP_EXTERNAL_PORT}/mcp",
        "transport": "streamable-http",
    }
}

# 初始化大模型
llm = ChatOpenAI(
    model=CONFIG.LLM_MODEL,
    base_url=CONFIG.LLM_BASE_URL,
    api_key=CONFIG.LLM_API_KEY,
    temperature=CONFIG.LLM_TEMPERATURE
)

# ===================== Agent技能名片
external_agent_card = AgentCard(
    name=CONFIG.A2A_EXTERNAL_NAME,
    description="基于LangChain+MCP提供全国航班查询/旅行攻略搜索/地图导航的独立子代理（飞常准/博查/高德）",
    capabilities=AgentCapabilities(streaming=False, push_notifications=False),
    skills=[
        AgentSkill(
            id="search_flights",
            name="search flights",
            description="全国实时航班搜索、机票价格查询、航班动态、舒适度、中转方案（飞常准实时数据，覆盖全国所有城市航线）",
            examples=[
                "郑州飞普陀山10月2日有哪些航班",
                "查一下CA1234航班的动态",
                "北京飞上海今天有哪些航班",
                "MU5101航班舒适度怎么样",
            ],
        ),
        AgentSkill(
            id="search_travel_guides",
            name="search travel guides",
            description="搜索旅行攻略、目的地信息、旅游知识（博查搜索引擎）",
            examples=[
                "帮我搜索一下2026年中秋节放假安排",
                "成都旅游攻略",
                "三亚自由行注意事项",
            ],
        ),
        AgentSkill(
            id="search_nearby",
            name="search nearby",
            description="地图服务：周边POI搜索、地址查询、路径规划（高德地图，支持同城和跨城——含自驾/公交/步行/骑行路线规划）",
            examples=[
                "北京故宫附近有什么好吃的餐厅",
                "上海虹桥站附近的停车场",
                "从天安门到颐和园怎么走",
                "郑州自驾到普陀山怎么走",
                "从成都骑行到都江堰的路线",
            ],
        ),
    ],
    default_input_modes=["text/plain"],
    default_output_modes=["text/plain"],
)


# ===================== 核心查询异步逻辑
async def query_external(conversation: str) -> dict:
    """接收用户自然语言，调用MCP外部数据源工具获取结果"""
    mcp_client = MultiServerMCPClient(MCP_EXTERNAL_SERVER_CFG)
    tools = await mcp_client.get_tools()

    now_cn = datetime.now(pytz.timezone("Asia/Shanghai"))
    today_str = now_cn.strftime("%Y-%m-%d")

    agent_system_prompt = f"""你是专业的外部数据源助手，可以调用以下工具：
    - 航班搜索（飞常准）：全国实时航班搜索、机票价格、航班动态、舒适度、中转方案
    - 旅行搜索（博查）：搜索旅行攻略、目的地信息、旅游知识
    - 地图服务（高德）：周边POI搜索、地址查询、路径规划（含跨城自驾/公交/步行/骑行路线）
    
    规则：
    1. 基于今日{today_str}处理日期相关查询；
    2. 仔细分析用户问题，选择合适的工具调用；
    3. 缺少必要参数时主动追问用户；
    4. 查到数据后用通顺中文整理展示；
    5. 无匹配数据时回复：未找到相关数据，请确认或修改查询条件。
    禁止编造数据。
    """
    agent = create_agent(
        model=llm,
        tools=tools,
        system_prompt=agent_system_prompt,
    )

    try:
        agent_resp = await agent.ainvoke({
            "messages": [{"role": "user", "content": conversation}]
        })
        msg_list = agent_resp.get("messages", [])
        if msg_list and hasattr(msg_list[-1], "content"):
            final_text = msg_list[-1].content
            status = "success"
        else:
            final_text = ""
            status = "error"
        return {"status": status, "message": final_text}
    except Exception as e:
        logger.exception('A2Aserver执行异常')
        return {"status": "error", "message": str(e)}


# ===================== AgentExecutor 实现 =====================
class ExternalAgentExecutor(AgentExecutor):
    """外部数据源 Agent 执行器"""

    async def execute(self, context, event_queue):
        query = context.get_user_input()
        logger.info(f"收到用户外部数据查询（execute）：{query}")

        try:
            query_result = await query_external(query)
            logger.info(f"MCP工具返回结果：{query_result}")
            reply = query_result.get("message", "未知查询异常，请重试")

            if query_result["status"] == "success":
                if "请提供" in reply or "请问" in reply:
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


# ===================== 组装 FastAPI 应用 =====================
executor = ExternalAgentExecutor()
task_store = InMemoryTaskStore()
request_handler = LegacyRequestHandler(
    agent_executor=executor,
    task_store=task_store,
    agent_card=external_agent_card,
)

app = FastAPI(title=CONFIG.A2A_EXTERNAL_NAME)


@app.get("/health")
async def health_check():
    return {"status": "healthy"}


add_a2a_routes_to_fastapi(
    app,
    agent_card_routes=create_agent_card_routes(external_agent_card),
    jsonrpc_routes=create_jsonrpc_routes(
        request_handler=request_handler,
        rpc_url="/",
        enable_v0_3_compat=True,
    ),
)


# ===================== 启动入口 =====================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "a2a_server.a2a_external:app",
        host=CONFIG.A2A_EXTERNAL_HOST,
        port=CONFIG.A2A_EXTERNAL_PORT,
        log_level="info",
    )
