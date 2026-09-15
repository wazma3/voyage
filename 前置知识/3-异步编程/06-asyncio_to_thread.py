# 3.6 asyncio.to_thread() - 阻塞调用卸载到线程池
# 把同步阻塞操作（数据库、Redis、文件IO）丢到线程池执行
# 避免阻塞事件循环，让其他协程继续运行
# 项目中 main_http_api.py 大量使用：await asyncio.to_thread(_cache.get, ...)

import asyncio
import time


# ---- 模拟同步阻塞操作（如 Redis/MySQL 调用） ----
def sync_db_query(sql):
    """同步数据库查询（阻塞）"""
    time.sleep(1)  # 模拟阻塞IO
    return f"DB结果: {sql}"


def sync_cache_get(key):
    """同步Redis缓存读取（阻塞）"""
    time.sleep(0.5)
    return f"缓存值: {key}=hello"


async def async_task(name, seconds):
    """普通异步任务"""
    await asyncio.sleep(seconds)
    return f"{name} 完成"


async def main():
    # ❌ 错误做法：在异步中直接调用同步阻塞函数
    # result = sync_db_query("SELECT * FROM users")  # 整个事件循环被阻塞1秒！

    # ✅ 正确做法：用 asyncio.to_thread() 卸载到线程池
    print("=== asyncio.to_thread() 卸载阻塞调用 ===")
    start = time.time()

    # 同时启动：1个异步任务 + 2个阻塞调用（卸载到线程池并行）
    db_result, cache_result, task_result = await asyncio.gather(
        asyncio.to_thread(sync_db_query, "SELECT * FROM users"),
        asyncio.to_thread(sync_cache_get, "user_name"),
        async_task("异步任务", 1),
    )

    print(f"  {db_result}")
    print(f"  {cache_result}")
    print(f"  {task_result}")
    print(f"总耗时: {time.time() - start:.1f}秒（并行，不是 1+0.5+1=2.5秒）")


if __name__ == "__main__":
    asyncio.run(main())
