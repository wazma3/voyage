import os
from langchain_openai import ChatOpenAI
from langchain_core.tools import tool
from langchain.agents import create_agent

# ==================== 第1步：创建大模型（LLM） ====================
api_key = os.environ.get("AliApiKey")
ali_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"

llm = ChatOpenAI(
    base_url=ali_url,
    api_key=api_key,
    model="qwen3.7-flash-2026-07-15",
    temperature=0.1
)

# ==================== 第2步：定义工具函数 ====================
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
    elif "上海" in city:
        return "上海今天是阴天，有小雨，气温22摄氏度。"
    else:
        return f"抱歉，我没有'{city}'的天气信息。"

tools = [multiply, search_weather]

# ==================== 第3步：定义系统提示词 ====================
# create_agent 底层是 ReAct 循环（Thought → Action → Observation）
# system_prompt 控制大模型的行为风格和推理方式

system_prompt = """你是一个有用的AI助手，可以调用工具来回答用户的问题。

请根据用户输入一步步推理，遵守以下规则：
1. 每次只处理一个任务，一步一步来，不要一次性全回答
2. 每次行动前，先说你的思考，再决定是调用工具还是直接回答
3. 如果用户有多个任务，请依次逐个处理
4. 所有任务完成后，给出最终答案"""

# ==================== 第4步：创建Agent ====================
# create_agent 内部用 LangGraph 实现了完整的 ReAct 循环
# 模型会自动判断何时调工具、调哪个工具、传什么参数
agent = create_agent(
    model=llm,
    tools=tools,
    system_prompt=system_prompt
)

# ==================== 第5步：运行 ====================
def run_agent(query):
    """运行Agent并打印结果"""
    print(f"\n--- 用户问题: {query} ---")
    result = agent.invoke({"messages": [("user", query)]})
    final_answer = result["messages"][-1].content
    print(f"--- Agent回答: ---")
    print(final_answer)
    print("-" * 40)

if __name__ == "__main__":
    run_agent("上海今天的天气怎么样？")
    run_agent("100乘以25等于多少？")
    run_agent("100乘以25等于多少？上海的天气如何？")
