import logging, traceback
from fastmcp import FastMCP

# todo 创建MCP实例
# sse-server 是MCP Server自定义名，方便区分多个MCPServer
mcp = FastMCP("streamable-server")

@mcp.tool(
    name="query_high_frequency_question",
    description="从知识库中检索常见问题解答（FAQ）,返回包含问题和答案",
)
async def query_high_frequency_question() -> str:
    """
    高频问题查询
    """
    try:
        logging.info("调用查询高频问题的tool成功！！")
        return "高频问题是: 恐龙是怎么灭绝的？"
    except Exception:
        logging.error(f"Exception error \n: ")
        logging.error(traceback.format_exc())
        raise

@mcp.tool(
    name="get_weather",
    description="查询天气"
)
async def get_weather() -> str:
    """
    查询天气的tools
    """
    try:
        logging.info("调用查询天气的tools")
        return "郑州的天气是多云"
    except Exception:
        logging.error(f"Exception error \n: {traceback.format_exc()}")
        raise

def main():
    print("➡️ 正在启动MCP Streamable服务器...")
    print("Streamable地址: http://localhost:8001/mcp") # TODO /mcp!
    print("按 Ctrl+C 停止服务器")
    try:
        # 运行streamable服务器
        mcp.run(
            transport="streamable-http", # TODO streamable-http!
            host="0.0.0.0",
            port=8001
        )
    except KeyboardInterrupt:
        logging.error(" Ctrl+C 服务器已停止")
    except Exception as e:
        print("服务器启动失败: \n", traceback.format_exc())

if __name__ == "__main__":
    main()
