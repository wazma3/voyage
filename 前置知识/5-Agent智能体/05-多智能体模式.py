import os
import datetime
from langchain_openai import ChatOpenAI
from langchain_core.tools import tool
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain.agents import create_agent

# ====================== 1. 初始化阿里云通义千问模型 ======================
api_key = os.environ.get("AliApiKey")
ali_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
llm = ChatOpenAI(
    base_url=ali_url,
    api_key=api_key,
    model="qwen3.7-flash-2026-07-15",
    temperature=0.1
)

# ====================== 2. 定义全部工具 ======================
# 2.1 数学计算工具
@tool
def multiply(a: int, b: int) -> int:
    """用于计算两个整数的乘积。
    参数:
        a (int): 第一个整数。
        b (int): 第二个整数。
    """
    print(f"\n[计算专家] -> 正在执行乘法: {a} * {b}")
    return a * b

@tool
def add(a: int, b: int) -> int:
    """用于计算两个整数的和。
    参数:
        a (int): 第一个整数。
        b (int): 第二个整数。
    """
    print(f"\n[计算专家] -> 正在执行加法: {a} + {b}")
    return a + b

# 2.2 信息查询工具
@tool
def search_weather(city: str) -> str:
    """用于查询指定城市的实时天气。"""
    print(f"正在查询天气: {city}")
    if "北京" in city:
        return "北京今天是晴天，气温25摄氏度。"
    elif "上海" in city:
        return "上海今天是阴天，有小雨，气温22摄氏度。"
    else:
        return f"抱歉，我没有'{city}'的天气信息。"

@tool
def get_current_date() -> str:
    """用于获取当前日期。"""
    print("\n[信息专家] -> 正在获取当前日期...")
    return datetime.date.today().strftime("%Y年%m月%d日")

# ====================== 3. 构建两个独立专业Agent ======================
# 计算专家Agent（仅数学工具）
math_tools = [multiply, add]
math_system_prompt = "你是数学计算专家，可使用加减乘工具完成数值计算，直接给出运算结果。"
math_agent = create_agent(model=llm, tools=math_tools, system_prompt=math_system_prompt)

# 信息查询专家Agent（天气、日期工具）
info_tools = [search_weather, get_current_date]
info_system_prompt = "你是信息查询专家，可查询城市天气、获取当前日期，如实返回查询内容。"
info_agent = create_agent(model=llm, tools=info_tools, system_prompt=info_system_prompt)

# ====================== 4. 新增：任务规划器 Planner（参考第二段代码） ======================
# 规划提示词：拆解复杂需求为独立子任务列表
planner_prompt = ChatPromptTemplate.from_template(
    """你是任务规划师，把用户复杂请求拆成清晰可执行子任务，每行一条，格式：- 任务内容
示例：
用户任务: "先查北京天气，再计算25乘4并获取今天日期"
任务列表:
- 计算25乘以4
- 查询北京今日天气
- 获取当前系统日期

用户任务: {user_input}
任务列表:
"""
)
# 规划链路：提示词 → LLM → 纯文本输出
planner_chain = planner_prompt | llm | StrOutputParser()

# ====================== 5. 整合工作流：规划 → 分类执行 → 汇总 ======================
def planning_multi_agent_workflow(query: str):
    print("===== 启动【规划+多专家Agent】协作流程 =====")
    print(f"用户原始请求：{query}")

    # 步骤1：规划器拆解所有子任务
    print("\n[规划器] 正在拆解任务...")
    plan_text = planner_chain.invoke({"user_input": query})
    # 清洗空行、提取纯任务文本
    task_list = [t.strip("- ").strip() for t in plan_text.split("\n") if t.strip()]
    print("拆解得到全部子任务：")
    for idx, task in enumerate(task_list, 1):
        print(f"  {idx}. {task}")

    # 步骤2：区分计算任务 / 信息查询任务，分别交给对应Agent执行
    math_results = []   # 存放所有计算类结果
    info_results = []   # 存放所有信息查询结果
    print("\n===== 开始分配任务至对应专家Agent =====")
    for task in task_list:
        print(f"\n--- 执行子任务：{task} ---")
        # 判断任务类型，分流执行
        if any(keyword in task for keyword in ["计算", "乘以", "乘", "加法", "加"]):
            # 数学任务交给计算专家
            res = math_agent.invoke({"messages": [("user", task)]})
            ans = res["messages"][-1].content
            math_results.append(f"任务：{task}，结果：{ans}")
            print(f"【计算专家】输出：{ans}")
        else:
            # 天气/日期交给信息专家
            res = info_agent.invoke({"messages": [("user", task)]})
            ans = res["messages"][-1].content
            info_results.append(f"任务：{task}，结果：{ans}")
            print(f"【信息专家】输出：{ans}")

    # 步骤3：LLM汇总全部子任务结果，生成连贯完整回答
    print("\n[汇总模块] 整合所有结果生成最终答案...")
    summarize_prompt = ChatPromptTemplate.from_messages([
        ("system", "你是信息整合助手，结合下面所有子任务结果，给用户一段通顺完整的回答。"),
        ("human",
         f"用户原始提问：{query}\n"
         f"计算类任务结果：{math_results}\n"
         f"信息查询类任务结果：{info_results}\n"
         f"整合全部信息，输出自然流畅的完整回复"
         )
    ])
    summarize_chain = summarize_prompt | llm | StrOutputParser()
    final_answer = summarize_chain.invoke({})

    print("\n===== 全部流程执行完成 =====")
    print(f"\n最终综合回答：\n{final_answer}")
    return final_answer

# ====================== 程序入口测试 ======================
if __name__ == "__main__":
    # 测试用复杂需求（自动规划拆分，无需手动区分math_task/info_task）
    test_query = "请先计算25乘以4，再获取今天日期，最后查询北京的天气"
    planning_multi_agent_workflow(test_query)
