"""行程管家 MCP(streamable) 服务 —— 纯协议层
只负责：FastMCP 实例化 + 工具注册 + ASGI app 导出 + 启动入口
业务逻辑全部在 mcp_tools.trip_tools 中"""

from fastmcp import FastMCP

from utils import CONFIG
from utils import logger
from mcp_tools.trip_tools import (
    query_car_rental,
    query_tour_group,
    query_insurance,
    order_car_rental,
    order_tour_group,
    order_insurance,
)

# ==================== FastMCP 实例化 ====================
trip_mcp = FastMCP(
    name=CONFIG.MCP_TRIP_NAME,
    instructions="行程管家工具，"
                 "支持租车、旅游团(语义搜索)、保险的查询与预定",
)

# ==================== 工具注册 ====================
trip_mcp.tool(
    name="query_car_rental",
    description="查询租车，参数："
                "pickup_city(取车城市), "
                "return_city(还车城市), "
                "date(日期YYYY-MM-DD), "
                "car_type(车型，可选：经济型/SUV/豪华型/MPV)",
    run_in_thread=True  # 问题#5：阻塞DB+Milvus调用丢线程池
)(query_car_rental)

trip_mcp.tool(
    name="query_tour_group",
    description="查询旅游团（语义搜索），参数："
                "query_text(查询描述，如'想看雪山的短途旅行'), "
                "city(城市过滤，可选)",
    run_in_thread=True  # 问题#5：阻塞DB+Milvus调用丢线程池
)(query_tour_group)

trip_mcp.tool(
    name="query_insurance",
    description="查询旅行保险，参数："
                "insurance_type"
                "(保险类型，可选：综合型/意外型/医疗型/境外型)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池
)(query_insurance)

trip_mcp.tool(
    name="order_car_rental",
    description="预定租车，参数："
                "date(日期), "
                "car_type(车型), "
                "number(数量)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池
)(order_car_rental)

trip_mcp.tool(
    name="order_tour_group",
    description="报名旅游团，参数："
                "date(出发日期), "
                "tour_name(团名), "
                "number(人数)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池
)(order_tour_group)

trip_mcp.tool(
    name="order_insurance",
    description="购买旅行保险，参数："
                "insurance_type(保险类型), "
                "date(生效日期), "
                "number(份数)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池
)(order_insurance)

# ==================== ASGI app 导出 ====================
app = trip_mcp.http_app(transport='streamable-http')

# ==================== 启动入口 ====================
if __name__ == "__main__":
    logger.info("行程MCP服务器启动: %s:%d",
                CONFIG.MCP_TRIP_HOST,
                CONFIG.MCP_TRIP_PORT)
    import uvicorn
    uvicorn.run(
        app,
        host=CONFIG.MCP_TRIP_HOST,
        port=CONFIG.MCP_TRIP_PORT
    )
