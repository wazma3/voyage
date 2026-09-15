# 3.3 async for - 异步迭代
# 用于消费异步流：A2A 的 client.send_message() 返回的就是异步流
# 项目中 08/11/13/14 客户端都用 async for 收集响应

import asyncio


async def mock_a2a_response():
    """模拟 A2A 服务端流式返回任务状态"""
    # 模拟服务端分步返回：WORKING → COMPLETED
    events = [
        {"type": "status", "state": "WORKING", "message": "正在处理..."},
        {"type": "artifact", "text": "北京: 晴天 25°C"},
        {"type": "status", "state": "COMPLETED", "message": "任务完成"},
    ]
    for event in events:
        await asyncio.sleep(0.5)  # 模拟网络延迟
        yield event


async def main():
    # async for 逐条消费异步流中的数据
    # 等价于项目中：async for resp in client.send_message(request)
    print("发送查询: 北京今天天气怎么样？\n")

    async for event in mock_a2a_response():
        if event["type"] == "status":
            print(f"[状态] {event['state']}: {event['message']}")
        elif event["type"] == "artifact":
            print(f"[结果] {event['text']}")


if __name__ == "__main__":
    asyncio.run(main())
