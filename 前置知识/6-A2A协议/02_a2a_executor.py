# 6.3.2 AgentExecutor - 执行器模式（核心）
# a2a-sdk 的核心设计：你的 Agent 继承 AgentExecutor，实现 execute 方法
# 框架的 RequestHandler 负责调度，FastAPI 路由负责暴露 HTTP 接口

from a2a.types import Role, TaskState, Message, Part
from a2a.server.agent_execution import AgentExecutor
from a2a.server.tasks import TaskUpdater


class WeatherAgentExecutor(AgentExecutor):
    """天气查询 Agent 执行器"""

    async def execute(self, context, event_queue):
        # 1. 获取用户输入
        query = context.get_user_input()
        print(f"收到查询: {query}")

        # 2. 创建 TaskUpdater（简化事件发布的辅助工具）
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)

        # 3. 执行业务逻辑（这里模拟天气查询结果）
        weather_result = "北京今天晴，25°C"

        # 4. 发布结果：添加产物 + 标记完成
        await updater.add_artifact(parts=[Part(text=weather_result)])
        await updater.complete()

    async def cancel(self, context, event_queue):
        """取消任务"""
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.cancel()
