# 6.4.1 MCP Server - 天气工具服务
# 用 fastmcp 创建一个简单的 MCP 工具服务，提供天气查询能力

import uvicorn
from fastmcp import FastMCP

# 创建 MCP Server
mcp = FastMCP(name="WeatherTool")


@mcp.tool(name="get_weather", description="获取城市天气")
async def get_weather(city: str) -> str:
    """查询指定城市的天气"""
    print(f"[MCP工具] 查询城市: {city}")
    # 模拟天气数据
    weather_data = {
        "北京": "晴天，25°C，湿度40%",
        "上海": "多云，28°C，湿度65%",
        "郑州": "晴转多云，30°C，湿度55%",
    }
    return weather_data.get(city, f"找不到{city}的天气数据")


if __name__ == "__main__":
    # 创建 streamable-http 传输方式的 app
    app = mcp.http_app(transport="streamable-http")
    print("[MCP Server] 已启动，在 http://127.0.0.1:6005")
    uvicorn.run(app, host="127.0.0.1", port=6005)