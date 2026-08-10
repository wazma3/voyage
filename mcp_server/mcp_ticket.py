"""票务查询/预定 MCP(streamable) 服务 —— 纯协议层
只负责：FastMCP 实例化 + 工具注册 + ASGI app 导出 + 启动入口
业务逻辑全部在 mcp_tools.ticket_tools 中"""

from fastmcp import FastMCP

from utils import CONFIG
from utils import logger
from mcp_tools.ticket_tools import (
    query_train,
    query_flight,
    query_concert,
    order_train,
    order_flight,
    order_concert,
)

# ==================== FastMCP 实例化 ====================
ticket_mcp = FastMCP(
    name=CONFIG.MCP_TICKET_NAME,
    instructions="票务工具，支持火车票、机票、演唱会票的查询与预定",
)

# ==================== 工具注册 ====================
ticket_mcp.tool(
    name="query_train",
    description="查询火车票，参数："
                "departure_city(出发城市), "
                "arrival_city(到达城市), "
                "date(日期YYYY-MM-DD), "
                "seat_type(座位类型，可选)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池
)(query_train)
'''装饰器的两种形态：
1. 原生写法
    ticket_mcp.tool(...)(query_train) 
2. 语法糖形态
    @ticket_mcp.tool(...)
    def query_train(...):
        ...
⬆️二者一致，都是装饰器效果！
'''

ticket_mcp.tool(
    name="query_flight",
    description="查询机票，参数："
                "departure_city(出发城市), "
                "arrival_city(到达城市), "
                "date(日期YYYY-MM-DD), "
                "cabin_type(舱位类型，可选)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池
)(query_flight)

ticket_mcp.tool(
    name="query_concert",
    description="查询演唱会票，参数："
                "city(城市), "
                "artist(艺人), "
                "date(日期YYYY-MM-DD), "
                "ticket_type(票类型，可选)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池
)(query_concert)

ticket_mcp.tool(
    name="order_train",
    description="预定火车票，参数："
                "departure_date(日期), "
                "train_number(车次), "
                "seat_type(座位类型), "
                "number(数量)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池
)(order_train)

ticket_mcp.tool(
    name="order_flight",
    description="预定机票，参数："
                "departure_date(日期), "
                "flight_number(航班号), "
                "cabin_type(舱位类型), "
                "number(数量)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池
)(order_flight)

ticket_mcp.tool(
    name="order_concert",
    description="预定演出票，参数："
                "start_date(日期), "
                "artist(艺人), "
                "venue(场馆), "
                "ticket_type(票类型), "
                "number(数量)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池
)(order_concert)

# ==================== ASGI app 导出 ====================
app = ticket_mcp.http_app(transport='streamable-http')

# ==================== 启动入口 ====================
if __name__ == "__main__":
    logger.info("票务MCP服务器启动: %s:%d",
                CONFIG.MCP_TICKET_HOST,
                CONFIG.MCP_TICKET_PORT)
    import uvicorn
    uvicorn.run(
        app,
        host=CONFIG.MCP_TICKET_HOST,
        port=CONFIG.MCP_TICKET_PORT
    )
