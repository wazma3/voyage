# 6.5.5 单意图实现 - 主控Agent
#
# 与 10_router_agent.py 功能相同，演示单意图场景
# 流程：用户查询 → 路由Agent识别意图 → 分发到对应Agent执行
#
# 执行流程：
#   用户查询 ──→ 主控程序
#                    │
#                    ├─→ 步骤1: RouterAgent(5555) 识别意图
#                    │         ↓
#                    │    返回 Agent 名称（如 "WeatherAgent"）
#                    │         ↓
#                    └─→ 步骤2: 根据名称查找对应客户端，执行查询
#                              ↓
#                         返回最终结果
#
# 运行前确保 RouterAgent(5555)、WeatherAgent(5008)、TicketAgent(5009) 已启动

import asyncio
from a2a.client import ClientFactory, ClientConfig
from a2a.types import (
    SendMessageRequest,
    Message as A2AMessage, Part, Role, TaskState,
)


async def send_query(client, query):
    """
    向 Agent 发送查询并返回结果
    :param client: A2A 客户端实例
    :param query: 用户查询文本
    :return: Agent 返回的结果文本
    """
    request = SendMessageRequest(
        message=A2AMessage(
            message_id="msg-001",
            role=Role.ROLE_USER,
            parts=[Part(text=query)],
        )
    )
    async for resp in client.send_message(request):
        if resp.HasField("task"):
            task = resp.task
            if task.status.state == TaskState.TASK_STATE_COMPLETED:
                return task.artifacts[0].parts[0].text
    return "查询失败"


async def main():
    # ========== 步骤0：创建客户端 ==========
    # 自动拉取各 Agent 的 AgentCard
    factory = ClientFactory(ClientConfig(streaming=False))
    router_client = await factory.create_from_url("http://127.0.0.1:5555")  # 路由 Agent
    weather_client = await factory.create_from_url("http://127.0.0.1:5008")  # 天气 Agent
    ticket_client = await factory.create_from_url("http://127.0.0.1:5009")   # 票务 Agent

    # Agent 名称 → 客户端 的映射（路由结果用来查找目标客户端）
    agent_map = {
        "WeatherAgent": weather_client,
        "TicketAgent": ticket_client,
    }

    # ========== 测试查询 ==========
    queries = [
        "帮我查下北京的天气",          # 应路由到 WeatherAgent
        "预订一张从北京到上海的火车票",  # 应路由到 TicketAgent
    ]

    for query in queries:
        print(f"\n{'='*50}")
        print(f"[主控] 用户查询: '{query}'")

        # 第一步：问路由 Agent，识别意图
        # RouterAgent 会返回目标 Agent 的名称（如 "WeatherAgent"）
        agent_name = await send_query(router_client, query)
        print(f"[主控] 路由结果: {agent_name}")

        # 第二步：根据名称查找对应客户端，分发执行
        target_client = agent_map.get(agent_name)
        if target_client:
            result = await send_query(target_client, query)
            print(f"[主控] 执行结果: {result}")
        else:
            print(f"[主控] 未找到对应的Agent: {agent_name}")


if __name__ == "__main__":
    asyncio.run(main())
