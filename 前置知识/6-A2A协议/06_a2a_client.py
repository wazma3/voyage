# 6.4.3 A2A Client - 客户端调用
#
# 客户端通过 a2a-sdk 与 A2A Server 通信
#
# 通信流程：
#   1. 客户端连接 A2A Server URL → 自动拉取 AgentCard（了解服务端能力）
#   2. 构造 SendMessageRequest → 发送给服务端
#   3. 服务端处理请求 → 返回任务状态和结果
#   4. 客户端解析响应 → 提取 artifacts（产物）
#
# 运行前确保 MCP Server（6005）和 A2A Agent Server（8005）已启动

import asyncio
import httpx # requests
from a2a.client import ClientFactory, ClientConfig
from a2a.types import (
    SendMessageRequest,      # 发送消息的请求结构
    Message as A2AMessage,   # A2A 消息格式
    Part,                    # 消息内容部分（文本/图片等）
    Role,                    # 角色：用户/助手
    TaskState,               # 任务状态枚举
)


async def main():
    # ========== 步骤1：创建客户端 ==========
    # ClientFactory.create_from_url() 会：
    #   1. 请求 GET /.well-known/agent.json 获取 AgentCard
    #   2. 根据 AgentCard 创建对应的客户端实例
    a2a_url = "http://127.0.0.1:8005"  # A2A Server 地址

    # 配置超时时间：LLM + MCP 工具调用链路可能需要 60 秒以上
    # 如果不配置，默认超时较短（约 5-10 秒），容易超时
    httpx_client = httpx.AsyncClient(timeout=httpx.Timeout(60.0))

    # ClientConfig 配置项：
    #   streaming: 是否使用流式模式（False = 等待完整结果）
    #   httpx_client: 自定义 HTTP 客户端（可设置超时等参数）
    factory = ClientFactory(ClientConfig(
        streaming=False,
        httpx_client=httpx_client,  # 传入自定义 httpx 客户端
    ))

    # 创建客户端（异步操作，需要 await）
    client = await factory.create_from_url(a2a_url)

    # ========== 步骤2：发送查询 ==========
    # 准备要查询的问题列表
    queries = ["北京今天天气怎么样？", "上海明天天气如何？"]

    for query in queries:
        print(f"\n[客户端] 发送查询: {query}")

        # 构造 SendMessageRequest：
        #   message: 消息内容
        #     - message_id: 消息唯一标识
        #     - role: 角色（ROLE_USER = 用户发送）
        #     - parts: 消息内容列表（可以是文本、图片等）
        request = SendMessageRequest(
            message=A2AMessage(
                message_id="msg-001",
                role=Role.ROLE_USER,
                parts=[Part(text=query)],  # 纯文本内容
            )
        )

        # ========== 步骤3：收集响应 ==========
        # send_message() 返回异步迭代器，可能返回多个响应（流式场景）
        # 非流式模式下通常只返回一个完整结果
        async for resp in client.send_message(request):
            # 检查响应是否包含 task 字段
            if resp.HasField("task"):
                task = resp.task

                # 根据任务状态处理结果
                if task.status.state == TaskState.TASK_STATE_COMPLETED:
                    # 任务完成：从 artifacts（产物）中提取结果
                    # artifacts[0].parts[0].text 是第一个产物的第一个文本部分
                    result = task.artifacts[0].parts[0].text
                    print(f"[客户端] 收到结果: {result}")

                elif task.status.state == TaskState.TASK_STATE_FAILED:
                    # 任务失败
                    print(f"[客户端] 查询失败")

                # 其他可能的状态：
                #   TASK_STATE_SUBMITTED: 已提交，等待处理
                #   TASK_STATE_WORKING: 处理中
                #   TASK_STATE_INPUT_REQUIRED: 需要用户补充输入
                #   TASK_STATE_CANCELED: 已取消


if __name__ == "__main__":
    asyncio.run(main())
