# 3.1 async/await 基础语法
# async def 定义协程函数，await 等待异步操作完成

import asyncio
import time


# ---- 同步版本（对比用） ----
def sync_task(name, seconds):
    """同步：阻塞等待"""
    print(f"[同步] {name} 开始")
    time.sleep(seconds)
    print(f"[同步] {name} 完成")
    return f"{name} 结果"


# ---- 异步版本 ----
async def async_task(name, seconds):
    """异步：等待期间不阻塞，其他协程可以运行"""
    print(f"[异步] {name} 开始")
    await asyncio.sleep(seconds)  # 模拟异步IO（网络请求、数据库查询等）
    print(f"[异步] {name} 完成")
    return f"{name} 结果"


async def main():
    # 1. 同步执行两个任务（串行，总耗时 = 1 + 1 = 2秒）
    print("=== 同步串行 ===")
    sync_task("任务A", 1)
    sync_task("任务B", 1)

    # 2. 异步运行两个任务（也是串行，因为没有用 gather）
    print("\n=== 异步串行（await 逐个等待） ===")
    result1 = await async_task("任务A", 1)
    result2 = await async_task("任务B", 1)
    print(f"结果: {result1}, {result2}")


if __name__ == "__main__":
    def func():
        asyncio.run(main()) # 创建异步事件循环对象，循环对象运行main函数 —— 协程
    func()
