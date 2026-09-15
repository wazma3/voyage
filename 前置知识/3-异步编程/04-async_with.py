# 3.4 async with - 异步上下文管理器
# 用于需要异步"打开/关闭"的资源：网络连接、文件句柄等
# 项目中 chat_service_core.py 用 async with httpx.AsyncClient() 获取远程 AgentCard

import asyncio


# ---- 示例1：自定义异步上下文管理器 ----
class AsyncDatabase:
    """模拟异步数据库连接（打开→使用→关闭）"""

    async def __aenter__(self):
        print("[连接] 正在连接数据库...")
        await asyncio.sleep(0.5)  # 模拟网络连接
        print("[连接] 数据库已连接")
        return self  # 返回给 as 变量

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        print("[断开] 正在关闭数据库...")
        await asyncio.sleep(0.3)  # 模拟关闭连接
        print("[断开] 数据库已关闭")

    async def query(self, sql):
        """模拟异步查询"""
        await asyncio.sleep(0.5)
        return f"查询结果: {sql}"


# ---- 示例2：项目中实际用法（伪代码） ----
# async with httpx.AsyncClient(timeout=10) as http:
#     resp = await http.get(f"{url}/.well-known/agent-card.json")
#     agent_card = resp.json()
# # 退出 async with 后，http 连接自动关闭


async def main():
    # async with 确保资源正确释放，即使中间出错
    async with AsyncDatabase() as db:
        result = await db.query("SELECT * FROM users")
        print(f"[查询] {result}")

    print("\n已退出 async with，资源已自动释放")


if __name__ == "__main__":
    asyncio.run(main())
