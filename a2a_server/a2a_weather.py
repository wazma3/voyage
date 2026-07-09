"""
基于A2A的天气查询agent服务
MCP Streamable HTTP
"""
import asyncio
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

# ===================== 全局配置
# MCP天气服务：Streamable HTTP
MCP_WEATHER_SERVER_CFG = {
    "weather_mcp": {
        # 关键：加上/mcp ➡️ 标准MCP Streamable HTTP端点
        "url": f"http://{CONFIG.MCP_WEATHER_HOST}:{CONFIG.MCP_WEATHER_PORT}/mcp",
        "transport": "streamable-http",  # 使用Streamable HTTP传输协议
    }
}
# 当前A2A天气服务地址
A2A_SELF_URL = f"http://{CONFIG.A2A_WEATHER_HOST}:{CONFIG.A2A_WEATHER_PORT}"

# 初始化大模型
llm = ChatOpenAI(
    model=CONFIG.LLM_MODEL,  # 模型名称
    base_url=CONFIG.LLM_BASE_URL,  # API基础URL
    api_key=CONFIG.LLM_API_KEY,  # API密钥
    temperature=CONFIG.LLM_TEMPERATURE  # 温度参数，控制随机性
)

# ===================== Agent技能名片
weather_agent_card = AgentCard(
    name=CONFIG.A2A_WEATHER_NAME,  # 代理名称
    description="基于LangChain+MCP(Streamable HTTP)提供自然语言天气查询的独立子代理",  # 代理描述
    url=A2A_SELF_URL,  # 代理服务地址
    # 声明：不支持流式输出和记忆功能
    capabilities={"streaming": False, "memory": False},
    skills=[  # 技能列表
        AgentSkill(
            name="query weather",  # 技能名称
            description="解析自然语言查询天气（历史预报+实时天气），支持单日/多日范围，信息缺失时主动追问用户",  # 技能描述
            examples=["郑州今天天气", "北京未来5天天气", "上海现在实时天气", "2026-06-27上海气温"]  # 示例查询
        )
    ],
)

# ===================== 核心天气查询异步逻辑
async def query_weather(conversation: str) -> dict:
    """
    接收用户自然语言，调用MCP天气工具获取结果
    返回统一格式 {status: success/error, message: 文本}

    参数:
        conversation: 用户的自然语言查询
    返回:
        dict: 包含status和message的字典
    """
    # 实例化MCP客户端，连接到天气服务
    mcp_client = MultiServerMCPClient(
        MCP_WEATHER_SERVER_CFG
    )
    # 直接await获取工具列表（异步获取MCP提供的工具）
    tools = await mcp_client.get_tools()

    # 获取上海时区当前日期，用于解析相对时间（明天/后天等）
    # 格式化为YYYY-MM-DD
    now_cn = datetime.now(pytz.timezone("Asia/Shanghai"))
    today_str = now_cn.strftime("%Y-%m-%d")

    # 构建Agent的系统提示词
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
class WeatherQueryA2AServer(A2AServer):
    """天气查询A2A服务类，继承自A2AServer"""
    def __init__(self):
        # 初始化父类，传入agent名片
        super().__init__(agent_card=weather_agent_card)

    def handle_message(self, message):
        """处理直接消息请求 —— 适配 客户端.ask()
        参数:
            message: A2A消息对象
        返回:
            Message: A2A响应消息
        """
        query = message.content.text  # 从消息中提取查询文本
        logger.info(f"收到用户天气查询（message）：{query}")
        try: # 天气查询
            # 使用asyncio.run在同步环境中运行异步函数）
            query_result = asyncio.run(
                query_weather(query)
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
        """ A2A框架固定回调：接收并处理天气查询任务
        参数:
            task: 接收到的任务对象
        返回:
            task: 处理后的任务对象
        """
        # 从任务消息中获取查询输入
        query = task.message['content']['text']
        try: # 执行异步天气查询（同步方式）
            query_result = asyncio.run(
                query_weather(query)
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
server = WeatherQueryA2AServer()

# 构建flask app对象（用于HTTP服务）
from python_a2a.server.http import create_flask_app
app = create_flask_app(server)

# 添加健康检查接口
@app.route('/health', methods=['GET'])
def check_health():
    '''健康检查 ← 自定义新的路由接口
    python-a2a的flask app内置了健康检查接口
    在 python_a2a.server.http.create_flask_app 源码第475行
    它的路由是 /a2a/health ，返回的结果是 {"status": "ok"}
    @app.route("/a2a/health", methods=["GET"])
    def health_check() -> Response:
        """Health check endpoint"""
        return jsonify({"status": "ok"})
    如果想自定义新的路由接口，像本函数一样实现
    但要注意函数名不能和源码中的函数名重复
    '''
    return {'status': 'healthy'}, 200

# ===================== 程序启动入口 =====================
if __name__ == "__main__":
    # 1. 本地直接部署启动方式
    from waitress import serve
    serve(
        app,
        host=CONFIG.A2A_WEATHER_HOST,
        port=CONFIG.A2A_WEATHER_PORT,
        threads=4  # 4个线程并发处理，避免多请求排队
    )
    # waitress是生产级WSGI服务器，适合部署

    # 2. docker部署启动方式
    '''
    1.  Dockerfile中
    CMD ["waitress-serve", "--host=0.0.0.0", "--port=6001", "--threads=4", "a2a_weather:app"]
    # --threads=4 ➡️ 开启4个线程处理请求
    # a2a_weather ➡️ a2a_weather.py 文件名
    # app ➡️ create_flask_app(server)返回的对象名

    2.  构建镜像后、启动容器
    docker run -d -p xxxx:6001 --name 自定义容器名 镜像名
    # xxxx:6001 ➡️ 外部端口:容器端口
    '''

    # 3. 本地开发调试启动方式（已注释）
    # run_server(
    #     server, # 不需要flask app，直接运行A2A服务器
    #     host=CONFIG.A2A_WEATHER_HOST,
    #     port=CONFIG.A2A_WEATHER_PORT,
    #     debug=True
    # )  写注释