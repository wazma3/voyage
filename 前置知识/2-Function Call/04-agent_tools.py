import os
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent

# todo: 第一步：定义工具函数
@tool
def add(a: int, b: int) -> int:
    """
    将数字a与数字b相加
    Args:
        a: 第一个数字
        b: 第二个数字
    """
    return a + b

@tool
def multiply(a: int, b: int) -> int:
    """
    将数字a与数字b相乘
    Args:
        a: 第一个数字
        b: 第二个数字
    """
    return a * b

# 构造工具列表
tools = [add, multiply]

# todo: 第二步：初始化模型
api_key = os.environ.get("AliApiKey")
ali_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
llm = ChatOpenAI(base_url=ali_url,
                 api_key=api_key,
                 model='qwen3.7-flash-2026-07-15',
                 temperature=0.1)

# todo: 第三步：创建Agent
agent = create_agent(
    model=llm, # 智能体的大脑LLM
    tools=tools,  # 向智能体提供工具函数名列表
)
# 返回langgraph.graph.state.CompiledStateGraph()对象

# todo: 第四步：调用Agent
query = "2+1等于多少？"
messages_dict = {
    "messages": [
        ("user", query),
    ]
}
# TODO agent对象.invok(必须传入消息字典)
# TODO agent能够自动执行工具函数！
result = agent.invoke(messages_dict)

# 输出结果
print(result)
for msg in result["messages"]:
    # type(msg).__name__ ：HumanMessage、AIMessage、ToolMessage、AIMessage
    print(type(msg).__name__, '==>', msg.content)
