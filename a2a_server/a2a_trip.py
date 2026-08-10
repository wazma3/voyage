"""
基于A2A的行程管家agent服务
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
# langchain MCP客户端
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
# MCP行程服务：Streamable HTTP
MCP_TRIP_SERVER_CFG = {
    "trip_mcp": {
        # 关键：加上/mcp ➡️ 标准MCP Streamable HTTP端点
        "url": f"http://{CONFIG.MCP_TRIP_HOST}:{CONFIG.MCP_TRIP_PORT}/mcp",
        "transport": "streamable-http",  # 使用Streamable HTTP传输协议
    }
}
# 当前A2A行程服务地址
A2A_SELF_URL = f"http://{CONFIG.A2A_TRIP_HOST}:{CONFIG.A2A_TRIP_PORT}"

# 初始化大模型
llm = ChatOpenAI(
    model=CONFIG.LLM_MODEL,  # 模型名称
    base_url=CONFIG.LLM_BASE_URL,  # API基础URL
    api_key=CONFIG.LLM_API_KEY,  # API密钥
    temperature=CONFIG.LLM_TEMPERATURE  # 温度参数，控制随机性
)

# ===================== Agent技能名片
trip_agent_card = AgentCard(
    name=CONFIG.A2A_TRIP_NAME,  # 代理名称
    description="基于LangChain+MCP(Streamable HTTP)提供租车/旅游团/保险查询与预定的独立子代理",  # 代理描述
    url=A2A_SELF_URL,  # 代理服务地址
    capabilities={"streaming": False, "memory": False},  # 声明：不支持流式输出和记忆功能
    skills=[  # 技能列表
        AgentSkill(
            name="query car rental",  # 技能名称
            description="查询租车信息，支持按取还车城市、日期、车型筛选",
            examples=["租车 成都 5月1日", "成都租SUV 2026-05-01"]
        ),
        AgentSkill(
            name="query tour group",
            description="通过语义搜索查询旅游团信息",
            examples=["想看雪山的短途旅行", "成都熊猫主题一日游"]
        ),
        AgentSkill(
            name="query insurance",
            description="查询旅行保险产品",
            examples=["有什么旅行保险", "境外旅游保险"]
        ),
        AgentSkill(
            name="order car rental",
            description="预订租车服务",
            examples=["帮我租车", "预订租车", "5月1日成都租SUV 2辆", "租了"]
        ),
        AgentSkill(
            name="order tour group",
            description="报名旅游团",
            examples=["报名川西小环线三日游 3人"]
        ),
        AgentSkill(
            name="order insurance",
            description="购买旅行保险",
            examples=["买一份综合型保险 6月1日生效"]
        )
    ]
)


# ===================== 核心行程查询异步逻辑
async def query_trip(conversation: str) -> dict:
    """接收用户自然语言，调用MCP行程工具获取结果
    返回统一格式 {status: success/error, message: 文本}
    参数:
        conversation: 用户的自然语言查询
    返回:
        dict: 包含status和message的字典
    """
    # 实例化MCP客户端，连接到行程服务
    mcp_client = MultiServerMCPClient(
        MCP_TRIP_SERVER_CFG
    )
    # 直接await获取工具列表（异步获取MCP提供的工具）
    tools = await mcp_client.get_tools()

    # 获取上海时区当前日期，用于解析相对时间（明天/后天等）
    # 格式化为YYYY-MM-DD
    now_cn = datetime.now(pytz.timezone("Asia/Shanghai"))
    today_str = now_cn.strftime("%Y-%m-%d")

    # 构建Agent的系统提示词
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
    # 创建工具调用Agent（将LLM和MCP工具绑定）
    agent = create_agent(
        model=llm,
        tools=tools,
        system_prompt=agent_system_prompt)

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
class TripQueryA2AServer(A2AServer):
    """行程管家A2A服务类，继承自A2AServer"""
    def __init__(self):
        # 初始化父类，传入agent名片
        super().__init__(agent_card=trip_agent_card)

    def handle_message(self, message):
        """处理直接消息请求 —— 适配 客户端.ask()
        参数:
            message: A2A消息对象
        返回:
            Message: A2A响应消息
        """
        query = message.content.text  # 从消息中提取查询文本
        logger.info(f"收到用户行程查询（message）：{query}")
        try: # 行程查询
            # 使用asyncio.run在同步环境中运行异步函数
            query_result = _run_async(
                query_trip(query)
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
        """ A2A框架固定回调：接收并处理行程查询任务
        参数:
            task: 接收到的任务对象
        返回:
            task: 处理后的任务对象
        """
        # 从任务消息中获取查询输入
        query = task.message['content']['text']
        logger.info(f"收到用户行程查询：{query}")
        try: # 执行异步行查查询（同步方式）
            query_result = _run_async(
                query_trip(query)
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
server = TripQueryA2AServer()

# 构建flask app对象（用于HTTP服务）
from python_a2a.server.http import create_flask_app
app = create_flask_app(server)

# ===================== 程序启动入口 =====================
if __name__ == "__main__":
    # 1. 本地直接部署启动方式
    from waitress import serve
    serve(
        app,
        host=CONFIG.A2A_TRIP_HOST,
        port=CONFIG.A2A_TRIP_PORT,
        threads=4  # 问题#6：4线程并行处理请求
    )
    # waitress是生产级WSGI服务器，适合部署

    # 2. docker部署启动方式
    '''
    1.  Dockerfile中
    CMD ["waitress-serve", "--host=0.0.0.0", "--port=6003", "--threads=1", "a2a_trip:app"]
    # --threads=1 ➡️ 开启1个线程处理请求
    # a2a_trip ➡️ a2a_trip.py 文件名
    # app ➡️ create_flask_app(server)返回的对象名

    2.  构建镜像后、启动容器
    docker run -d -p xxxx:6003 --name 自定义容器名 镜像名
    # xxxx:6003 ➡️ 外部端口:容器端口
    '''

    # 3. 本地开发调试启动方式（已注释）
    # run_server(
    #     server, # 不需要flask app，直接运行A2A服务器
    #     host=CONFIG.A2A_TRIP_HOST,
    #     port=CONFIG.A2A_TRIP_PORT,
    #     debug=True
    # )
