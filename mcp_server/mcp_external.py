"""
外部数据源 MCP(streamable) 服务 —— 统一注册 VariFlight/Bocha/高德工具

迭代改进新增：
- 将新版 V8.2-beta 的3个数据源统一到一个 MCP Server
- 按业务域分组注册：出行交通(VariFlight) / 信息服务(Bocha) / 本地生活(高德)
- API Key 未配置的工具自动跳过注册
- 端口 5004（新增）

工具清单：
    出行交通类（5个）：search_flights / get_flight_price / search_flight_itineraries
                       / get_flight_comfort / search_flights_transfer
    信息服务类（1个）：search_travel_guides
    本地生活类（8个）：geocode / regeocode / search_poi / search_around
                       / direction_driving / direction_transit
                       / direction_walking / direction_bicycling
"""
from fastmcp import FastMCP
from utils import CONFIG
from utils import logger

# ==================== FastMCP 实例化 ====================
external_mcp = FastMCP(
    name="ExternalDataTools",
    instructions="外部数据源工具集，包含飞常准航空数据、博查搜索、高德本地生活服务",
)

# ==================== VariFlight 航空数据工具（出行交通类）====================
try:
    from mcp_tools.variflight_tools import (
        search_flights, get_flight_price, search_flight_itineraries,
        get_flight_comfort, search_flights_transfer,
    )
    external_mcp.tool(
        name="search_flights",
        description="搜索航班（飞常准），参数："
                    "date(日期YYYY-MM-DD), depcity(出发城市), arrcity(到达城市)",
        run_in_thread=True,
    )(search_flights)

    external_mcp.tool(
        name="get_flight_price",
        description="查询机票价格（飞常准），参数："
                    "dep_city(出发城市), arr_city(到达城市), dep_date(日期)",
        run_in_thread=True,
    )(get_flight_price)

    external_mcp.tool(
        name="search_flight_itineraries",
        description="搜索航班行程含中转（飞常准），参数："
                    "depCityCode(出发三字码), arrCityCode(到达三字码), depDate(日期)",
        run_in_thread=True,
    )(search_flight_itineraries)

    external_mcp.tool(
        name="get_flight_comfort",
        description="查询航班舒适度指数（飞常准），参数："
                    "fnum(航班号), date(日期), dep(出发城市,可选), arr(到达城市,可选)",
        run_in_thread=True,
    )(get_flight_comfort)

    external_mcp.tool(
        name="search_flights_transfer",
        description="查询航班中转信息（飞常准），参数："
                    "depdate(日期), depcity(出发城市), arrcity(到达城市)",
        run_in_thread=True,
    )(search_flights_transfer)

    logger.info("VariFlight 航空数据工具注册完成（5个）")
except ImportError as e:
    logger.warning(f"VariFlight 工具注册跳过: {e}")

# ==================== Bocha 搜索工具（信息服务类）====================
try:
    from mcp_tools.bocha_tools import search_travel_guides
    external_mcp.tool(
        name="search_travel_guides",
        description="搜索旅行攻略和目的地信息（博查搜索），参数："
                    "query(搜索关键词), count(结果数量,可选,默认5)",
        run_in_thread=True,
    )(search_travel_guides)

    logger.info("Bocha 搜索工具注册完成（1个）")
except ImportError as e:
    logger.warning(f"Bocha 搜索工具注册跳过: {e}")

# ==================== 高德本地生活工具 ====================
try:
    from mcp_tools.amap_tools import (
        geocode, regeocode, search_poi, search_around,
        direction_driving, direction_transit,
        direction_walking, direction_bicycling,
    )
    external_mcp.tool(
        name="geocode",
        description="地址转经纬度（高德地理编码），参数：address(地址文本), city(城市,可选)",
        run_in_thread=True,
    )(geocode)

    external_mcp.tool(
        name="regeocode",
        description="经纬度转结构化地址（高德逆地理编码），参数：location(经度,纬度)",
        run_in_thread=True,
    )(regeocode)

    external_mcp.tool(
        name="search_poi",
        description="POI关键字搜索（高德），参数："
                    "keywords(关键词), city(城市,可选), types(类型编码,可选), limit(数量,可选)",
        run_in_thread=True,
    )(search_poi)

    external_mcp.tool(
        name="search_around",
        description="周边POI搜索（高德），参数："
                    "location(中心经纬度), keywords(关键词), radius(半径米,可选), limit(数量,可选)",
        run_in_thread=True,
    )(search_around)

    external_mcp.tool(
        name="direction_driving",
        description="驾车路径规划（高德），参数：origin(起点经纬度), destination(终点经纬度)",
        run_in_thread=True,
    )(direction_driving)

    external_mcp.tool(
        name="direction_transit",
        description="公交路径规划（高德），参数："
                    "origin(起点经纬度), destination(终点经纬度), city(城市,可选)",
        run_in_thread=True,
    )(direction_transit)

    external_mcp.tool(
        name="direction_walking",
        description="步行路径规划（高德），参数：origin(起点经纬度), destination(终点经纬度)",
        run_in_thread=True,
    )(direction_walking)

    external_mcp.tool(
        name="direction_bicycling",
        description="骑行路径规划（高德），参数：origin(起点经纬度), destination(终点经纬度)",
        run_in_thread=True,
    )(direction_bicycling)

    logger.info("高德本地生活工具注册完成（8个）")
except ImportError as e:
    logger.warning(f"高德工具注册跳过: {e}")

# ==================== ASGI app 导出 ====================
_fastmcp_app = external_mcp.http_app(transport='streamable-http')


async def app(scope, receive, send):
    """ASGI 入口：拦截 /health，其余透传给 FastMCP"""
    if scope["type"] == "http" and scope["path"] == "/health":
        from starlette.responses import JSONResponse
        response = JSONResponse({"status": "healthy"})
        await response(scope, receive, send)
    else:
        await _fastmcp_app(scope, receive, send)


# ==================== 启动入口 ====================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=5004)
