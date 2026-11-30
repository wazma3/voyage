# 6.5.3 串行流程实现 - 先查天气，再根据结果订票
#
# 串行关键：第一个 Agent 的输出作为第二个 Agent 的输入
#
# 执行流程：
#   用户 → 主控程序
#              │
#              ├─→ 步骤1: WeatherAgent(5008) 查询天气
#              │         ↓
#              │    天气结果
#              │         ↓
#              └─→ 步骤2: TicketAgent(5009) 订票（携带天气信息）
#                        ↓
#                   订票结果
#
# 运行前确保 WeatherAgent(5008) 和 TicketAgent(5009) 已启动

import asyncio
from a2a.client import ClientFactory, ClientConfig
from a2a.types import (
    SendMessageRequest,
    Message as A2AMessage, Part, Role, TaskState,
)


async def send_query(client, query):
    """
    向 Agent 发送查询并返回结果文本
    :param client: A2A 客户端实例
    :param query: 用户查询文本
    :return: Agent 返回的结果文本
    """
    # 构造请求消息
    # todo sendMessageRequest是发送消息请求
    #   message是具体消息内容，A2AMessage是具体的消息形式
    request = SendMessageRequest(
        message=A2AMessage(
            message_id="msg-001",
            role=Role.ROLE_USER,
            parts=[Part(text=query)],
        )
    )
    # 发送并等待响应
    async for resp in client.send_message(request):
        if resp.HasField("task"):
            task = resp.task
            if task.status.state == TaskState.TASK_STATE_COMPLETED:
                # 从 artifacts（产物）中提取结果文本
                return task.artifacts[0].parts[0].text
    return "查询失败"


async def main():
    # ========== 步骤0：创建客户端 ==========
    # ClientFactory 会自动拉取各 Agent 的 AgentCard
    factory = ClientFactory(ClientConfig(streaming=False))
    weather_client = await factory.create_from_url("http://127.0.0.1:5008")  # 天气 Agent
    ticket_client = await factory.create_from_url("http://127.0.0.1:5009")   # 票务 Agent

    # ========== 步骤1：查询天气 ==========
    weather_query = "北京的天气怎么样"
    print(f"[主控] 第一步：查询天气 -> '{weather_query}'")
    weather_result = await send_query(weather_client, weather_query)
    print(f"[主控] 天气结果: {weather_result}")

    # ========== 步骤2：根据天气结果订票（串行的关键）==========
    # 关键：把第一步的天气结果作为第二步的输入
    ticket_query = f"预订从北京到上海的火车票，天气情况：{weather_result}"
    print(f"\n[主控] 第二步：订票 -> '{ticket_query}'")
    ticket_result = await send_query(ticket_client, ticket_query)
    print(f"[主控] 订票结果: {ticket_result}")

    print("\n[主控] 串行任务全部完成！")


if __name__ == "__main__":
    asyncio.run(main())
