import asyncio
from fastmcp import Client

# 配置mcp streamable服务器url
server_url = 'http://127.0.0.1:8001/mcp' # TODO /mcp

# 实例化mcp客户端
mcp_client = Client(
    server_url,
    auto_initialize=False # 默认为True，False则不初始化
)

# TODO 异步执行
async def run_client():
    async with mcp_client:
        # 手动初始化会话：告诉服务端 “我客户端连上了”
        response = await mcp_client.initialize()
        print('session response ➡️ ：', response)

        # 列出服务端提供的工具列表
        tools = await mcp_client.list_tools()
        print('MCP streamable tools➡️ ：', tools)

        # 调用服务端工具：获取天气
        result = await mcp_client.call_tool(
            name="get_weather",
            arguments={}
        )
        print('MCP streamable function call get_weather➡️ ：', result)

        # # 终止子进程，避免退出时的资源清理警告
        # await mcp_client.transport.close()

    return


if __name__ == "__main__":
    asyncio.run(run_client())
