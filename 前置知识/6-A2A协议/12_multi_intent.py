# 6.5.6 多意图实现 - 一句话拆分多个任务并行执行
#
# 新增功能：
#   1. 通过 LangChain 链，自动拆分复合问句为多条独立子查询
#   2. 所有子查询通过 asyncio.gather 并发并行调用对应 Agent
#
# 执行流程：
#   复合查询 ──→ 主控程序
#                    │
#                    ├─→ 步骤1: LLM 拆分意图
#                    │         "查天气+订票" → ["查天气", "订票"]
#                    │         ↓
#                    ├─→ 步骤2: asyncio.gather 并行执行
#                    │         ├─→ 子查询1 → RouterAgent → WeatherAgent
#                    │         └─→ 子查询2 → RouterAgent → TicketAgent
#                    │         ↓
#                    └─→ 步骤3: 汇总所有结果
#
# 运行前确保 RouterAgent(5555)、WeatherAgent(5008)、TicketAgent(5009) 已启动

import os
import asyncio
import json
import httpx
from a2a.client import ClientFactory, ClientConfig
from a2a.types import (
    SendMessageRequest,
    Message as A2AMessage, Part, Role, TaskState,
)
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser


# ---- LLM（用于意图拆分） ----
# 使用阿里云 DashScope 的 OpenAI 兼容接口
llm = ChatOpenAI(
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",  # API 地址
    api_key=os.environ.get("AliApiKey"),        # 从环境变量读取 API Key
    model="qwen3.7-flash",              # 模型名称（qwen3-max 免费额度已用完，改用 flash）
    temperature=0.1,                            # 温度：越低越确定
)

# ---- 意图拆分链 ----
# 将复合问句拆分为独立子查询
# 输入: "帮我查一下北京天气，顺便订一张北京到上海的火车票"
# 输出: {"sub_queries": ["查北京天气", "订北京到上海的火车票"]}
decompose_prompt = ChatPromptTemplate.from_template("""
将以下用户查询分解为独立的子查询，每个子查询对应一个单一意图。
返回 JSON 格式：{{"sub_queries": ["子查询1", "子查询2"]}}
示例：
查询: "预订票,查天气"
输出: {{"sub_queries": ["预订票", "查天气"]}}
查询: {query}
""")
# LangChain 链：Prompt → LLM → 字符串解析
# 组装一个“拆解提示词”的处理流水线：
# 1. 先用 decompose_prompt 把原始问题包装成提示词；
# 2. 再丢给 llm 这个大模型去跑一遍；
# 3. 最后用 StrOutputParser 把模型返回的结果提取成纯字符串。
decompose_chain = decompose_prompt | llm | StrOutputParser()


async def send_query(client, query):
    """
    向 Agent 发送查询并返回结果
    :param client: A2A 客户端实例
    :param query: 用户查询文本
    :return: Agent 返回的结果文本
    """
    # 发请求
    request = SendMessageRequest(
        # 消息
        message=A2AMessage(
            message_id="msg-001", # 消息ID
            role=Role.ROLE_USER, # 用户角色
            parts=[Part(text=query)], # 查询文本
        )
    )
    async for resp in client.send_message(request):
        if resp.HasField("task"):
            task = resp.task
            if task.status.state == TaskState.TASK_STATE_COMPLETED:
                return task.artifacts[0].parts[0].text
    return "查询失败"


async def route_and_execute(query, router_client, agent_map):
    """
    路由并执行单个查询
    :param query: 子查询文本
    :param router_client: 路由 Agent 客户端
    :param agent_map: Agent 名称 → 客户端映射
    :return: 执行结果（带 Agent 名称前缀）
    """
    # 第一步：问路由 Agent，获取目标 Agent 名称
    agent_name = await send_query(router_client, query)
    # 第二步：根据名称查找对应客户端，执行查询
    target_client = agent_map.get(agent_name)
    if target_client:
        result = await send_query(target_client, query)
        return f"[{agent_name}] {result}"
    return f"未找到Agent: {agent_name}"


async def main():
    # ========== 步骤0：创建客户端 ==========
    # 配置超时时间：RouterAgent 用 LLM 做意图识别，可能需要较长时间
    httpx_client = httpx.AsyncClient(timeout=httpx.Timeout(60.0))
    
    # 自动拉取各 Agent 的 AgentCard
    factory = ClientFactory(ClientConfig(
        streaming=False,
        httpx_client=httpx_client,  # 传入自定义 httpx 客户端，设置 60 秒超时
    ))
    router_client = await factory.create_from_url("http://127.0.0.1:5555")  # 路由 Agent
    agent_map = {
        "WeatherAgent": await factory.create_from_url("http://127.0.0.1:5008"),  # 天气 Agent
        "TicketAgent": await factory.create_from_url("http://127.0.0.1:5009"),   # 票务 Agent
    }

    # ========== 复合查询：一句话包含多个意图 ==========
    compound_query = "帮我查一下北京天气，顺便订一张北京到上海的火车票"
    print(f"[主控] 复合查询: '{compound_query}'")

    # ========== 步骤1：用 LLM 拆分意图 ==========
    # 调用 decompose_chain，将复合问句拆分为 JSON 格式的子查询列表
    raw = (await decompose_chain.ainvoke({"query": compound_query})).strip()
    # 清理 LLM 可能返回的 markdown 代码块标记
    raw = raw.replace("```json", "").replace("```", "").strip()
    # 解析 JSON，提取子查询列表
    sub_queries = json.loads(raw)["sub_queries"]
    print(f"[主控] 拆分结果: {sub_queries}")

    # ========== 步骤2：所有子查询并行执行 ==========
    # asyncio.gather 会同时启动所有任务，等待全部完成
    # 这是多意图的核心：并行执行，提高效率
    tasks = [
        route_and_execute(sq, router_client, agent_map) # 异步函数调用对象 ≠ 执行！
        for sq in sub_queries
    ]
    # [异步函数调用对象1， 异步函数调用对象2, ...]

    results = await asyncio.gather(*tasks)
    """
    results = await asyncio.gather(
        异步函数调用对象1,
        异步函数调用对象2,
        ...
    )
    """


    # ========== 步骤3：汇总结果 ==========
    print(f"\n{'='*50}")
    print("[主控] 全部结果：")
    for i, result in enumerate(results, 1):
        print(f"  {i}. {result}")

    # ========== 步骤4：LLM总结 ==========
    pass


if __name__ == "__main__":
    asyncio.run(main())
