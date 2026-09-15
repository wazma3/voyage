# 3.2 asyncio.run() - 异步程序入口
# asyncio.run() 创建事件循环、运行协程、关闭循环，一步到位
# 项目中所有客户端脚本（08/11/13/14）都用这个启动

import asyncio


async def fetch_weather(city):
    """模拟异步网络请求"""
    print(f"正在查询 {city} 的天气...")
    await asyncio.sleep(1)  # 模拟网络延迟
    return f"{city}: 晴天 25°C"


async def main():
    # asyncio.run() 会：
    # 1. 创建新的事件循环
    # 2. 运行 main() 协程直到完成
    # 3. 关闭事件循环
    result = await fetch_weather("北京")
    print(result)


if __name__ == "__main__":
    # 这是异步程序的唯一入口
    # 只能在最外层调用一次，不能在协程内部调用
    asyncio.run(main())
