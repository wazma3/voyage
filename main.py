"""
Voyage智途 - 对外服务层
继承 VoyageChatCore，仅封装对外调用入口，无底层业务逻辑
包含指定对外方法：
get_agent_cards
update_user_profile
get_memory_state
clear_memory
chat
"""
import asyncio
import json
from utils import logger
from core.chat_service_core import VoyageChatCore


class ChatService(VoyageChatCore):
    """对外服务入口，所有外部调用API集中存放"""
    # 无__init__初始化函数，继承父类初始化

    # 1. Agent卡片对外接口
    def get_agent_cards(self) -> list:
        """返回所有子代理名片"""
        return self._get_agent_cards()

    # 2. 用户偏好更新对外接口
    def update_user_profile(self, profile: dict):
        """更新用户偏好"""
        self.memory.update_profile(profile)
        logger.info(f"[user_id={self.user_id}] 用户偏好已更新: {profile}")

    # 3. 当前记忆状态对外接口
    def get_memory_state(self) -> dict:
        """返回当前记忆状态摘要"""
        return {
            "short_term_messages": [
                {
                    "role": "用户" if m["role"] == "user" else "助手",
                    "content": m["content"],
                    "timestamp": m["timestamp"],
                }
                for m in self.memory.short_term_messages[-5:]
            ],
            "user_profile": self.memory.user_profile,
            "current_task": self.memory.current_task,
            "entity_history": self.memory.entity_history[-10:],
        }

    # 4. 清空记忆对外接口
    def clear_memory(self):
        """清空内存+MySQL持久化全部记忆"""
        self.memory.clear_memory()
        self.messages.clear()
        self.conversation_history = ""

    # 5. 对话主入口对外接口
    async def chat(self, user_input: str) -> tuple[str, bool]:
        """对外标准对话入口"""
        return await super().chat(user_input)

