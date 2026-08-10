"""
基于A2A的天气查询agent服务
MCP Streamable HTTP

PS: 已天气查询为例 、 生产提示词参考：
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
            分别为
            _ensure_connection
                确认连接存活、不活就重连
            _need_refresh
                判断是否需要更新 参数：
                    last_dt 是_get_last_update_time的返回结果
                        如果last_dt是None就返回True
                        如果last_dt距离当前事件大于UPDATE_INTERVAL_MINUTE，就返回True
                    force=False 否认不进行强制更新，True就让函数返回True
            _get_last_update_time
                参数city_name是城市名字，对应weather_data表中的city字段
                查 weather_data表中该城市的 update_time字段的最大值 并返回
                如果查不到就返回 None
        g. save_weather 函数，参数city城市名字，ret_dict是 前边c.步骤函数的返回的数据
            存入数据库voyage的weather_data表中
        h. run_once函数，执行一轮指定城市的全量天气预报数据的采集
            CITY_LOC_DICT是在初始化函数中定义的城市名字和location_id的映射字典
            基于CITY_LOC_DICT、调用前边实现的函数进行一轮全量采集
                包括是否更新的判断，需要更新才进行采集，采集后入库保存
            force_update默认为False，需要进行更新的判断，如果为True就强制更新
        i. start_scheduler函数，使用schedule包
            每经过UPDATE_INTERVAL_MINUTE，就调用一次run_once
            定时任务的心跳检测间隔是 SCHEDULER_CHECK_SECONDS=300秒（放初始化函数中）
        j. 实现__del__函数，关闭数据库连接、静默处理

    1.1. 获取天气预报 工具函数
        入参：城市，起始日期，终止日期
        返回：该城市起始日期到终止日期的天气预报数据（查询数据库获取）

    1.2. 获取实时天气 工具函数
        入参：城市
        返回：该城市当前实时天气情况（调用和风天气API获取）

2. mcp server 专用调用 执行tool工具函数
    2.0. 在 mcp_server/mcp_weather.py 中实现，在必要的时候读取源码：
    2.1. 用 fastmcp 的 FastMCP 实现 mcp server
    2.2. 导入 工具函数，并用装饰器进行注册
    2.3. 创建 mcp server 的 app对象，使用streamable-http的方式
    2.4. 使用拦截+透传的方式，增加 /health 服务健康检测接口
    2.5. 在代码中用uvicorn启动 mcp server 的 app
    2.6. mcp server的对外ip是 127.0.0.1，端口是5001

3. a2a server
    子Agent，含有mcp_client的功能，向mcp server发请求：
        通知 mcp server 执行相应的 工具函数
    使用langchain的MultiServerMCPClient作为mcp client，获取tools
    使用langchain的ChatOpenAI和create_agent分别构建llm和agent
    要求agent要绑定tools工具函数
    使用python_a2a的A2AServer来实现agent server，不开启流式、不开启记忆功能
    从配置中获取A2A_WEATHER_NAME作为该子agent的名字
    实现父类A2AServer的 handle_message 和 hanld_task 两个核心函数
        俩函数都调用 query_weather函数
    query_weather函数是核心：
        agent基于用户的输入，识别用哪个工具函数、相应参数
        agent基于绑定的工具函数，利用对应的mcp client向mcp server发起调用请求
        获取结果并返回
    基于python_a2a.server.http的create_flask_app方法，构建agent server app对象
    基于agent server app对象 添加自定义的GET /health 健康检查接口
    基于waitress包的serve函数，启动服务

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
# 改动原因：waitress threads>1 时多个线程共用 _run_async() 会每次新建/销毁事件循环，
# MCP 客户端/HTTP 会话绑定在一次性 loop 上，循环销毁后未完成任务报 "Task was destroyed"。
# 改为每线程复用一个 loop，避免重复创建和任务泄漏。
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
            query_result = _run_async(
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
            query_result = _run_async(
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
        threads=4  # 问题#6：4个线程并行处理请求，配合#2的线程局部事件循环
    )
    # waitress是生产级WSGI服务器，适合部署

    # 2. docker部署启动方式
    '''
    1.  Dockerfile中
    CMD ["waitress-serve", "--host=0.0.0.0", "--port=6001", "--threads=1", "a2a_weather:app"]
    # --threads=1 ➡️ 开启1个线程处理请求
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