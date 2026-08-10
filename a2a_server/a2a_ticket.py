"""
基于A2A的票务查询与预定agent服务
MCP Streamable HTTP
"""
import asyncio
import threading
from datetime import datetime
import pytz

# A2A 协议相关导入
from python_a2a import (
    A2AServer, run_server, AgentCard, AgentSkill,
    TaskStatus, TaskState, Message, TextContent,
    MessageRole
)

# LLM & Agent 相关
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent
# langchain MCP适配器
from langchain_mcp_adapters.client import MultiServerMCPClient

# 项目公共工具
from utils import logger
from utils import CONFIG

# ===================== 线程局部事件循环（问题#2）=====================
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

# ===================== Agent技能名片
ticket_agent_card = AgentCard(
    name=CONFIG.A2A_TICKET_NAME,  # 代理名称
    description="基于LangChain+MCP(Streamable HTTP)提供火车票/机票/演唱会票查询与预定的独立子代理",  # 代理描述
    url=A2A_SELF_URL,  # 代理服务地址
    capabilities={"streaming": False, "memory": False},  # 声明：不支持流式输出和记忆功能
    skills=[  # 技能列表
        AgentSkill(
            name="query train tickets",  # 技能名称
            description="查询火车票信息，支持按出发/到达城市、日期、座位类型筛选",  # 技能描述
            examples=["北京到上海的高铁 2026-05-01", "帮我查成都到北京的火车票 5月1日"]  # 示例查询
        ),
        AgentSkill(
            name="query flight tickets",
            description="查询航班机票信息，支持按出发/到达城市、日期、舱位筛选",
            examples=["上海到北京的机票 5月1日", "查成都飞三亚的航班"]
        ),
        AgentSkill(
            name="query concert tickets",
            description="查询演唱会门票信息，支持按城市、艺人、日期、票型筛选",
            examples=["薛之谦成都演唱会", "周杰伦5月1日演唱会门票"]
        ),
        AgentSkill(
            name="order train tickets",
            description="预定火车票",
            examples=["帮我订一张G351二等座 5月1日"]
        ),
        AgentSkill(
            name="order flight tickets",
            description="预定机票",
            examples=["订一张CA4116商务舱 5月1日"]
        ),
        AgentSkill(
            name="order concert tickets",
            description="预定演唱会票",
            examples=["买2张薛之谦VIP内场 5月1日"]
        )
    ]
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
    # 格式化为YYYY-MM-DD
    now_cn = datetime.now(pytz.timezone("Asia/Shanghai"))
    today_str = now_cn.strftime("%Y-%m-%d")

    # 构建Agent的系统提示词
    agent_system_prompt = f"""你是专业票务查询与预定助手，
    仅能调用提供的票务工具（火车票/机票/演唱会票），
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
            ]  # 构造用户消息
        })

        # 提取最终回复文本消息列表
        msg_list = agent_resp.get("messages", [])

        # 检查最后一条消息是否有content属性
        if msg_list and hasattr(msg_list[-1], "content"):
            final_text = msg_list[-1].content  # 提取文本内容
            status = "success"
        else:
            final_text = ""
            status = "error"

        return {
            "status": status,  # 状态标识
            "message": final_text  # 回复文本
        }

    except Exception as e:
        logger.exception('A2Aserver执行异常')
        return {
            "status": "error",  # 状态标识
            "message": str(e)  # 回复文本
        }

# ===================== A2A服务主类，处理主助手下发任务
class TicketQueryA2AServer(A2AServer):
    """票务查询与预定A2A服务类，继承自A2AServer"""
    def __init__(self):
        # 初始化父类，传入agent名片
        super().__init__(agent_card=ticket_agent_card)

    def handle_message(self, message):
        """处理直接消息请求 —— 适配 客户端.ask()
        参数:
            message: A2A消息对象
        返回:
            Message: A2A响应消息
        """
        query = message.content.text  # 从消息中提取查询文本
        logger.info(f"收到用户票务查询（message）：{query}")
        try: # 票务查询
            # 使用asyncio.run在同步环境中运行异步函数
            query_result = _run_async(
                query_tickets(query)
            )
            logger.info(f"MCP工具返回结果：{query_result}")
            reply = query_result.get(
                "message", "未知查询异常，请重试"
            )  # 获取回复或默认消息

            # 构造并返回A2A响应消息
            return Message(
                content=TextContent(text=reply),  # 文本内容
                role=MessageRole.AGENT,  # 角色为Agent
                parent_message_id=message.message_id,  # 父消息ID
                conversation_id=message.conversation_id  # 会话ID
            )
        except Exception as e:
            # 捕获所有异常，返回错误信息
            logger.error(f"消息处理全局异常：{e}")
            return Message(
                content=TextContent(text=f"服务处理失败：{e}"),
                role=MessageRole.AGENT,
                parent_message_id=message.message_id,
                conversation_id=message.conversation_id
            )

    def handle_task(self, task):
        """ A2A框架固定回调：接收并处理票务查询任务
        参数:
            task: 接收到的任务对象
        返回:
            task: 处理后的任务对象
        """
        # 从任务消息中获取查询输入
        query = task.message['content']['text']
        logger.info(f"收到用户票务查询：{query}")
        try: # 执行异步票务查询（同步方式）
            query_result = _run_async(
                query_tickets(query)
            )
            logger.info(f"MCP工具返回结果：{query_result}")
            # 提取mcp工具执行结果的回复消息
            reply = query_result["message"]

            # 根据查询结果状态处理任务
            if query_result["status"] == "success":
                # 判断是否需要追问用户补充信息
                # 检查回复中是否包含"请提供"
                if "请提供" in reply:
                    # 需要用户补充信息，状态为INPUT_REQUIRED
                    task.status = TaskStatus(
                        state=TaskState.INPUT_REQUIRED,
                        message={
                            "role": "agent",
                            "content": {"text": reply}
                        }
                    )
                else: # 查询完成，设置任务状态为COMPLETED
                    task.artifacts = [{
                        "parts": [{
                            "type": "text",
                            "text": reply
                        }]
                    }]  # 添加结果
                    task.status = TaskStatus(
                        state=TaskState.COMPLETED
                    ) # 添加状态

            elif query_result["status"] == "error":
                # 查询失败，设置状态为FAILED
                task.status = TaskStatus(
                    state=TaskState.FAILED,
                    message={
                        "role": "agent",
                        "content": {"text": reply}
                    }
                )
            else:
                # 未知状态，也设置为FAILED
                task.status = TaskStatus(
                    state=TaskState.FAILED,
                    message={
                        "role": "agent",
                        "content": {
                            "text": "未知查询异常，请重试"
                        }
                    }
                )
            return task  # 返回处理后的任务

        except Exception as e:
            # 捕获所有异常，设置任务为FAILED状态
            logger.error(f"任务处理全局异常：{e}")
            task.status = TaskStatus(
                state=TaskState.FAILED,
                message={
                    "role": "agent",
                    "content": {
                        "text": f"服务处理失败：{e}"
                    }
                }
            )
            return task


# 实例化a2a服务对象
server = TicketQueryA2AServer()

# 构建flask app对象（用于HTTP服务）
from python_a2a.server.http import create_flask_app
app = create_flask_app(server)

# ===================== 程序启动入口 =====================
if __name__ == "__main__":
    # 1. 本地直接部署启动方式
    from waitress import serve
    serve(
        app,
        host=CONFIG.A2A_TICKET_HOST,
        port=CONFIG.A2A_TICKET_PORT,
        threads=4  # 问题#6：4线程并行处理请求
    )
    # waitress是生产级WSGI服务器，适合部署

    # 2. docker部署启动方式
    '''
    1.  Dockerfile中
    CMD ["waitress-serve", "--host=0.0.0.0", "--port=6002", "--threads=1", "a2a_ticket:app"]
    # --threads=1 ➡️ 开启1个线程处理请求
    # a2a_ticket ➡️ a2a_ticket.py 文件名
    # app ➡️ create_flask_app(server)返回的对象名

    2.  构建镜像后、启动容器
    docker run -d -p xxxx:6002 --name 自定义容器名 镜像名
    # xxxx:6002 ➡️ 外部端口:容器端口
    '''

    # 3. 本地开发调试启动方式（已注释）
    # run_server(
    #     server, # 不需要flask app，直接运行A2A服务器
    #     host=CONFIG.A2A_TICKET_HOST,
    #     port=CONFIG.A2A_TICKET_PORT,
    #     debug=True
    # )
