"""天气查询 MCP(streamable) 服务 —— 纯协议层
只负责：FastMCP 实例化 + 工具注册 + ASGI app 导出 + 启动入口
业务逻辑全部在 mcp_tools.weather_tools 中"""

from fastmcp import FastMCP

from utils import CONFIG
from utils import logger
from mcp_tools.weather_tools import query_weather, query_weather_now

# ==================== FastMCP 实例化 ====================
weather_mcp = FastMCP(
    name=CONFIG.MCP_WEATHER_NAME,
    instructions="天气查询工具，从 MySQL weather_data 表查询数据，支持实时天气查询",
)

# ==================== 工具注册 ====================
weather_mcp.tool(
    name="query_weather",
    description="查询天气数据，参数："
                "city(城市), "
                "start_date(开始日期YYYY-MM-DD), "
                "end_date(结束日期YYYY-MM-DD)",
    run_in_thread=True  # 问题#5：阻塞DB调用丢线程池，不卡事件循环
)(query_weather)

weather_mcp.tool(
    name="query_weather_now",
    description="从和风天气API获取指定城市的实时天气（当前天气），参数：city(城市名称，如：北京、上海、成都)",
    run_in_thread=True  # 问题#5：阻塞DB+API调用丢线程池
)(query_weather_now)

# ==================== ASGI app 导出 ====================
# app = weather_mcp.http_app(transport='streamable-http')
# 标准的 ASGI 中间件模式实现 增加自定义路由
# TODO 增加 /health 服务健康检测接口
_fastmcp_app = weather_mcp.http_app(transport='streamable-http')
async def app(scope, receive, send):
    """ASGI 入口：拦截 /health，其余透传给 FastMCP"""
    # if scope["type"] == "http" and scope["path"] == "/health" and scope["method"] == "GET":
    if scope["type"] == "http" and scope["path"] == "/health":
        from starlette.responses import JSONResponse
        response = JSONResponse({"status": "healthy"})
        await response(scope, receive, send)
    # 新增 /login POST 接口
    elif scope["type"] == "http" and scope["path"] == "/login" and scope["method"] == "POST":
        pass
    else:
        await _fastmcp_app(scope, receive, send)

# ==================== 启动入口 ====================
if __name__ == "__main__":
    logger.info("天气MCP服务器启动: %s:%d",
                CONFIG.MCP_WEATHER_HOST,
                CONFIG.MCP_WEATHER_PORT)

    # 1. 本地开发调试启动方式
    # weather_mcp.run(
    #     transport='streamable-http',
    #     host=CONFIG.MCP_WEATHER_HOST,
    #     port=CONFIG.MCP_WEATHER_PORT,
    # )

    # 2. 直接部署启动 uvicorn 启动 app
    import uvicorn
    uvicorn.run(
        app,
        host=CONFIG.MCP_WEATHER_HOST,
        port=CONFIG.MCP_WEATHER_PORT
    )

    # 3. docker部署启动方式
    '''
    1.  Dockerfile中
    CMD ["uvicorn", "mcp_weather:app", "--host", "0.0.0.0", "--port", "5001", "--workers", "2"]
    # mcp_weather ➡️ mcp_weather.py
    # app ➡️ weather_mcp.http_app()返回的对象名
    # --workers 2 ➡️ 2个工作进程
    2.  构建镜像后、启动容器
    docker run -d -p xxxx:5001 --name 自定义容器名 镜像名
    # xxxx:6001 ➡️ 外部端口:容器端口
    '''
