# 3.7 asyncio.wait_for() - 超时控制
# 给异步操作设置超时时间，超时自动取消并抛出 TimeoutError
# 项目中 chat_service_core.py 用 wait_for 给 A2A Agent 调用设置 150 秒超时

import asyncio


async def call_remote_agent(query):
    """模拟调用远程 A2A Agent（可能很慢）"""
    print(f"  发送查询: {query}")
    await asyncio.sleep(3)  # 模拟慢速远程调用
    return f"Agent回复: {query} 的结果"


async def call_fast_agent(query):
    """模拟快速 Agent"""
    await asyncio.sleep(0.5)
    return f"快速回复: {query} 的结果"


async def main():
    # ---- 场景1：正常完成（未超时） ----
    print("=== 场景1：正常完成 ===")
    result = await asyncio.wait_for(
        call_fast_agent("北京天气"),
        timeout=2,  # 最多等2秒
    )
    print(f"  {result}\n")

    # ---- 场景2：超时取消 ----
    print("=== 场景2：超时取消 ===")
    try:
        result = await asyncio.wait_for(
            call_remote_agent("北京天气"),
            timeout=1,  # 最多等1秒，但Agent需要3秒
        )
    except asyncio.TimeoutError:
        print("  超时！Agent 响应太慢，已自动取消")

    # ---- 场景3：带降级的超时处理 ----
    print("\n=== 场景3：带降级处理 ===")
    try:
        result = await asyncio.wait_for(
            call_remote_agent("订票"),
            timeout=1,
        )
    except asyncio.TimeoutError:
        result = "服务暂时不可用，请稍后重试"  # 降级返回
    print(f"  {result}")


if __name__ == "__main__":
    asyncio.run(main())
