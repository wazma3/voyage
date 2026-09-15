"""
基于A2A的票务查询与预定agent服务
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
# MCP票务服务：Streamable HTTP
MCP_TICKET_SERVER_CFG = {
    "ticket_mcp": {
        # 关键：加上/mcp ➡️ 标准MCP Streamable HTTP端点
        "url": f"http://{CONFIG.MCP_TICKET_HOST}:{CONFIG.MCP_TICKET_PORT}/mcp",
        "transport": "streamable-http",  # 使用Streamable HTTP传输协议
    }
}
# 当前A2A票务服务地址
A2A_SELF_URL = f"http://{CONFIG.A2A_TICKET_HOST}:{CONFIG.A2A_TICKET_PORT}"

# 初始化大模型
llm = ChatOpenAI(
    model=CONFIG.LLM_MODEL,  # 模型名称
    base_url=CONFIG.LLM_BASE_URL,  # API基础URL
    api_key=CONFIG.LLM_API_KEY,  # API密钥
    temperature=CONFIG.LLM_TEMPERATURE  # 温度参数，控制随机性
)

# ===================== Agent技能名片（a2a-sdk protobuf格式）
ticket_agent_card = AgentCard(
    name=CONFIG.A2A_TICKET_NAME,
    description="基于LangChain+MCP(Streamable HTTP)提供火车票/演唱会票查询与预定的独立子代理",
    capabilities=AgentCapabilities(streaming=False, push_notifications=False),
    skills=[
        AgentSkill(
            id="query_train_tickets",
            name="query train tickets",
            description="查询火车票信息，支持按出发/到达城市、日期、座位类型筛选",
            examples=["北京到上海的高铁 2026-05-01", "帮我查成都到北京的火车票 5月1日"],
        ),
        AgentSkill(
            id="query_concert_tickets",
            name="query concert tickets",
            description="查询演唱会门票信息，支持按城市、艺人、日期、票型筛选",
            examples=["薛之谦成都演唱会", "周杰伦5月1日演唱会门票"],
        ),
        AgentSkill(
            id="order_train_tickets",
            name="order train tickets",
            description="预定火车票",
            examples=["帮我订一张G351二等座 5月1日"],
        ),
        AgentSkill(
            id="order_concert_tickets",
            name="order concert tickets",
            description="预定演唱会票",
            examples=["买2张薛之谦VIP内场 5月1日"],
        ),
    ],
    default_input_modes=["text/plain"],
    default_output_modes=["text/plain"],
)


# ===================== 核心票务查询异步逻辑
async def query_tickets(conversation: str) -> dict:
    """
    接收用户自然语言，调用MCP票务工具获取结果
    返回统一格式 {status: success/error, message: 文本}

    参数:
        conversation: 用户的自然语言查询
    返回:
        dict: 包含status和message的字典
    """
    # 实例化MCP客户端，连接到票务服务
    mcp_client = MultiServerMCPClient(
        MCP_TICKET_SERVER_CFG
    )
    # 直接await获取工具列表（异步获取MCP提供的工具）
    tools = await mcp_client.get_tools()

    # 获取上海时区当前日期，用于解析相对时间（明天/后天等）
    now_cn = datetime.now(pytz.timezone("Asia/Shanghai"))
    today_str = now_cn.strftime("%Y-%m-%d")

    # 构建Agent的系统提示词
    agent_system_prompt = f"""你是专业票务查询与预定助手，
    仅能调用提供的票务工具（火车票/演唱会票），
    禁止编造票务数据。
    规则：
    1. 用户说的明天、后天、未来N天，
        基于今日{today_str}转换为标准YYYY-MM-DD日期；
    2. 仔细分析用户问题，提取必要参数：
        出发城市、到达城市、日期、座位类型/舱位/票型；
    3. 用户提问缺少必要参数，
        直接反问用户补齐（请提供出发城市、请提供到达城市、请提供日期），不能自行填充；
    4. 参数齐全后调用对应的票务工具查询数据库；
    5. 查询结果用通顺中文整理展示：车次/航班/艺人、日期、座位/舱位/票型、价格；
    6. 预定操作需确认后再执行；
    7. 无匹配票务数据时统一回复：
        未找到相关票务数据，请确认或修改查询条件。
    """
    # 创建工具调用Agent（将LLM和MCP工具绑定）
    agent = create_agent(
        model=llm,
        tools=tools,
        system_prompt=agent_system_prompt,
    )

    try:
        # 异步调用Agent处理用户查询
        agent_resp = await agent.ainvoke({
            "messages": [
                {"role": "user", "content": conversation}
            ]
        })

        # 提取最终回复文本消息列表
        msg_list = agent_resp.get("messages", [])

        # 检查最后一条消息是否有content属性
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
class TicketAgentExecutor(AgentExecutor):
    """票务查询与预定 Agent 执行器
    
    迭代改进说明：
    - 旧版：继承 python_a2a.A2AServer，实现 handle_message + handle_task
    - 新版：继承 a2a_sdk.AgentExecutor，实现 execute + cancel
    - 业务逻辑（query_tickets）完全不变，只改协议适配层
    """

    async def execute(self, context, event_queue):
        """处理用户请求
        
        参数:
            context: RequestContext，包含用户消息、任务ID等
            event_queue: EventQueue，用于发布事件给框架
        """
        # 提取用户输入文本（a2a-sdk 提供的便捷方法）
        query = context.get_user_input()
        logger.info(f"收到用户票务查询（execute）：{query}")

        try:
            # 复用当前线程的事件循环（和原来一样）
            query_result = await query_tickets(query)
            logger.info(f"MCP工具返回结果：{query_result}")
            reply = query_result.get("message", "未知查询异常，请重试")

            if query_result["status"] == "success":
                if "请提供" in reply:
                    # 需要用户补充信息 → INPUT_REQUIRED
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
                    # 查询完成 → COMPLETED + 结果放入 artifact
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
                # 查询失败 → FAILED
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
        """取消正在执行的任务"""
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
executor = TicketAgentExecutor()
task_store = InMemoryTaskStore()
request_handler = LegacyRequestHandler(
    agent_executor=executor,
    task_store=task_store,
    agent_card=ticket_agent_card,
)

# 创建 FastAPI 应用
app = FastAPI(title=CONFIG.A2A_TICKET_NAME)

# 挂载 A2A 路由（自动注册 agent-card + jsonrpc 端点）
add_a2a_routes_to_fastapi(
    app,
    agent_card_routes=create_agent_card_routes(ticket_agent_card),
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
        "a2a_server.a2a_ticket:app",
        host=CONFIG.A2A_TICKET_HOST,
        port=CONFIG.A2A_TICKET_PORT,
        log_level="info",
    )

    # 2. Docker部署启动方式
    '''
    Dockerfile中：
    CMD ["uvicorn", "a2a_server.a2a_ticket:app", "--host", "0.0.0.0", "--port", "6002"]
    
    构建镜像后、启动容器
    docker run -d -p xxxx:6002 --name 自定义容器名 镜像名
    '''
