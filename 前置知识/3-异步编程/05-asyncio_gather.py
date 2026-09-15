# 3.5 asyncio.gather() - 并发执行多个协程
# 把多个协程打包并行执行，全部完成后返回结果列表
# 项目中 14-multi_intent.py 用 gather 并行调用多个 Agent
# 项目中 chat_service_core.py 用 gather 并行执行同一依赖组的步骤

import asyncio
import time


async def query_weather_agent(city):
    """模拟查询天气Agent"""
    print(f"  [天气Agent] 查询 {city}...")
    await asyncio.sleep(1)  # 模拟网络请求
    return f"{city}: 晴天 25°C"


async def query_ticket_agent(route):
    """模拟查询票务Agent"""
    print(f"  [票务Agent] 查询 {route}...")
    await asyncio.sleep(1.5)  # 模拟网络请求
    return f"{route}: G1001, 10车1A"


async def main():
    # ---- 串行版本：总耗时 = 1 + 1.5 = 2.5秒 ----
    print("=== 串行执行 ===")
    start = time.time()
    r1 = await query_weather_agent("北京")
    r2 = await query_ticket_agent("北京→上海")
    print(f"结果: {r1}, {r2}")
    print(f"耗时: {time.time() - start:.1f}秒\n")

    # ---- 并行版本：总耗时 = max(1, 1.5) = 1.5秒 ----
    print("=== 并行执行（asyncio.gather） ===")
    start = time.time()
    results = await asyncio.gather(
        query_weather_agent("北京"),
        query_ticket_agent("北京→上海"),
    )
    print(f"结果: {results[0]}, {results[1]}")
    print(f"耗时: {time.time() - start:.1f}秒")


if __name__ == "__main__":
    asyncio.run(main())
