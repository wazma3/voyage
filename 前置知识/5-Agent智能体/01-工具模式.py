import os
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent

# ==================== 第1步：创建大模型（LLM） ====================
# 从系统环境变量中读取阿里云的API密钥
api_key = os.environ.get("AliApiKey")
# 阿里云DashScope平台提供的兼容OpenAI接口地址
ali_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"

llm = ChatOpenAI(
    base_url=ali_url,
    api_key=api_key,
    model="qwen3.7-flash-2026-07-15",  # 使用通义千问Plus模型
    temperature=0.1    # 温度越低，回答越确定、越稳定
)

# ==================== 第2步：定义工具函数 ====================
# @tool 装饰器会把普通函数变成大模型能识别的"工具"
# 大模型会根据函数名和文档字符串，自动判断什么时候调用它

@tool
def multiply(a: int, b: int) -> int:
    """计算两个整数的乘积"""
    print(f"正在执行乘法: {a} * {b}")
    return a * b

@tool
def search_weather(city: str) -> str:
    """查询指定城市的实时天气"""
    print(f"正在查询天气: {city}")
    if "北京" in city:
        return "北京今天是晴天，气温25摄氏度。"
    elif "郑州" in city:
        return "郑州今天是阴天，有小雨，气温22摄氏度。"
    else:
        return f"抱歉，我没有'{city}'的天气信息。"

# 把所有工具放进一个列表，之后传给Agent
tools = [multiply, search_weather]

# ==================== 第3步：创建Agent ====================
agent = create_agent(
    model=llm,
    tools=tools,
    system_prompt="你是一个强大的AI助手，可以调用工具来回答用户的问题。"
)

# ==================== 第4步：运行Agent ====================
# agent 会自动协调 LLM 和工具之间的调用流程：
# 用户提问 → LLM判断要不要用工具 → 需要就调用工具 → 工具返回结果 → LLM整理成最终回答
def run_agent(query):
    """传入用户问题，运行Agent并打印最终回答"""
    print(f"\n--- 用户问题: {query} ---")
    # invoke 是同步调用，传入的消息格式是 {"messages": [("user", 问题)]}
    result = agent.invoke({"messages": [("user", query)]})
    # 结果里 messages 列表的最后一条，就是Agent整理好的最终回答
    final_answer = result["messages"][-1].content
    print(f"--- Agent回答: ---")
    print(final_answer)
    print("-" * 40)

if __name__ == "__main__":
    run_agent("郑州今天的天气怎么样？")
    run_agent("30乘以5等于多少？天气怎么样")
