# 3.8 asyncio.create_task() - 后台任务
# 把协程包装成 Task 立即返回，不等待完成（fire-and-forget）
# 项目中 main_http_api.py 用 create_task 做后台聊天处理
#   _tasks[redis_key] = asyncio.create_task(_run())

import asyncio


# 模拟后台任务追踪字典（项目中: _tasks: dict[str, asyncio.Task] = {}）
background_tasks = {}


async def process_chat(user_id, message):
    """模拟后台聊天处理（耗时操作）"""
    print(f"  [后台] 开始处理 {user_id} 的消息: {message}")
    await asyncio.sleep(2)  # 模拟 LLM 推理 + Agent 调用
    print(f"  [后台] {user_id} 处理完成")
    return f"{user_id} 的回复"


async def main():
    # ---- 场景：用户发消息后立即返回，后台异步处理 ----
    print("=== 后台任务模式 ===")

    # 1. 创建后台任务（不等待，立即继续）
    user_id = "user_001"
    task = asyncio.create_task(process_chat(user_id, "北京天气怎么样？"))
    background_tasks[user_id] = task
    print("已提交，正在后台处理...\n")

    # 2. 主程序继续做其他事（不被阻塞）
    print("[主程序] 返回响应给前端: '收到，处理中...'")
    await asyncio.sleep(0.5)  # 模拟其他操作
    print(f"[主程序] 任务状态: done={task.done()}\n")

    # 3. 等待后台任务完成
    print("[主程序] 等待后台任务...")
    result = await task
    # result2 = await background_tasks[user_id]
    print(f"[主程序] 后台任务完成: {result}")
    print(f"[主程序] 任务状态: done={task.done()}")

    # 4. 检查任务是否已完成（项目中用来防止重复提交）
    if background_tasks[user_id].done():
        print(f"\n{user_id} 的任务已完成，可以接受新请求")


if __name__ == "__main__":
    asyncio.run(main())
