"""实现记忆管理模块（基于MySQLManager连接管理）
1. 短期对话记忆
2. 用户偏好记忆
3. 当前任务上下文
4. 长期记忆（压缩过的、最多20轮对话）
利用MySQL进行持久化，服务重启后能自动恢复记忆数据
"""
import json
import pytz
from datetime import datetime

from utils import MySQLManager
from utils import logger


class ConversationMemory:
    """管理对话记忆的类，包括短期对话、用户偏好和任务上下文
    多用户隔离：每个实例绑定唯一 user_id"""
    def __init__(self, user_id: str, messages_limit: int = 10):
        # 用户唯一标识
        self.user_id = user_id
        # 短期对话消息列表，最多保留short_term_limit条
        self.short_term_messages = []
        # 短期记忆最大长度
        self.messages_limit = messages_limit
        # 用户偏好，如 {"座位喜好": "二等座", "cabin_type": "经济舱"}
        self.user_profile = {}
        # 当前任务上下文，如 {"type":"train","departure_city":"北京","arrival_city":"上海"}
        self.current_task = {}
        # 长期记忆列表（最多20轮用户提问）
        self.entity_history = []
        # MySQLManager对象
        self._db = MySQLManager()

    # ===============短期消息记忆===============
    def add_message(self, role: str, content: str):
        """添加消息到短期记忆，并持久化到数据库"""
        self.short_term_messages.append({
            "role": role,
            "content": content,
            "timestamp":
                datetime.now(
                    pytz.timezone('Asia/Shanghai')
                ).strftime('%H:%M:%S')
        })
        try:
            # 查询当前最大 order
            rows = self._db.fetch_all(
                "SELECT COALESCE(MAX(message_order), -1) AS max_order "
                "FROM short_term_messages WHERE user_id = %s",
                params=(self.user_id,)
            )
            new_order = rows[0]['max_order'] + 1

            # 插入新消息
            msg = self.short_term_messages[-1]
            ok = self._db.execute(
                sql="INSERT INTO short_term_messages "
                    "(user_id, role, content, "
                    "message_time, message_order) "
                    "VALUES (%s, %s, %s, %s, %s)",
                params=(self.user_id, msg["role"], msg["content"],
                        msg["timestamp"], new_order)
            )
            if not ok:
                logger.warning("[user_id=%s] 消息写入DB失败", self.user_id)
                return

            # 超出上限才删旧的
            cnt_rows = self._db.fetch_all(
                "SELECT COUNT(*) AS cnt FROM short_term_messages WHERE user_id = %s",
                params=(self.user_id,)
            )
            total = cnt_rows[0]['cnt']
            if total > self.messages_limit:
                excess = total - self.messages_limit
                self._db.execute(
                    "DELETE FROM short_term_messages "
                    "WHERE user_id = %s "
                    "ORDER BY message_order ASC LIMIT %s",
                    (self.user_id, excess)
                )
        except Exception:
            logger.warning("[user_id=%s] 短期记忆持久化失败", self.user_id, exc_info=True)

        self.short_term_messages = self.short_term_messages[-self.messages_limit:]
        logger.info("[user_id=%s] 短期记忆已更新", self.user_id)


    def load_messages_from_db(self, close_after=True):
        """从数据库加载短期对话"""
        rows = self._db.fetch_all(
            "SELECT role, content, message_time "
            "FROM short_term_messages "
            "WHERE user_id = %s "
            "ORDER BY message_order ASC",
            params=(self.user_id,),
            close_after=close_after
        )
        self.short_term_messages = [
            {
                "role": row["role"],
                "content": row["content"],
                "timestamp": row["message_time"]
            }
            for row in rows
        ]
        logger.info("[user_id=%s] 短期记忆已加载", self.user_id)

    def get_short_term_text(self) -> str:
        """构造短期对话字符串 并返回(用于注入到prompt中)"""
        lines = []
        for msg in self.short_term_messages:
            role_label = "User" if msg["role"] == "user" else "Assistant"
            lines.append(f"{role_label}: {msg['content']}")
        return '\n'.join(lines)

    # ==============用户偏好记忆===============
    def update_profile(self, profile_update: dict):
        """更新用户偏好字典，并持久化到数据库"""
        self.user_profile.update(profile_update)
        for key, value in self.user_profile.items():
            ok = self._db.execute(
                sql="INSERT INTO user_profiles "
                    "(user_id, profile_key, profile_value) "
                    "VALUES (%s, %s, %s) "
                    "ON DUPLICATE KEY "
                    "UPDATE profile_value = %s",
                params=(self.user_id, key, str(value), str(value))
            )
            if not ok:
                logger.warning("[user_id=%s] 偏好写入DB失败: %s=%s",
                               self.user_id, key, value)
        logger.info("[user_id=%s] 用户偏好已更新", self.user_id)

    def load_profile_from_db(self, close_after=True):
        """从数据库加载用户偏好"""
        rows = self._db.fetch_all(
            "SELECT profile_key, profile_value FROM user_profiles "
            "WHERE user_id = %s",
            params=(self.user_id,),
            close_after=close_after
        )
        self.user_profile = {
            row["profile_key"]: row["profile_value"]
            for row in rows
        }
        logger.info("[user_id=%s] 用户偏好已加载", self.user_id)

    def get_profile_text(self) -> str:
        """用户偏好字典转字符串并返回（用于注入到prompt中）"""
        if not self.user_profile:
            return "无已知的用户偏好"
        items = [f"{k}: {v}" for k, v in self.user_profile.items()]
        return "，".join(items)

    # ===============任务更新===============
    def update_task_context(self, task_update: dict):
        """更新当前任务上下文字典"""
        # 字典.update(字典)
        self.current_task.update(task_update)
        logger.info("[user_id=%s] 当前任务已更新", self.user_id)

    # ===============长期记忆===============
    def update_entities(self, intent_type: str, query: str):
        # extract_entities
        """长期记忆持久化：用户原始提问添加长期记忆列表
        最多20轮持久化到数据库"""
        now = datetime.now(
            pytz.timezone('Asia/Shanghai')
        ).strftime('%Y-%m-%d %H:%M:%S')
        # 用户提问加到长期记忆列表
        self.entity_history.append({
            "type": intent_type, # 意图类型
            "query": query, # 用户原始提问
            "timestamp": now
        })
        # 只保留最近20条用户原始提问
        self.entity_history = self.entity_history[-20:]
        # 持久化单条到数据库
        self._db.execute(
            sql="INSERT INTO query_history "
                "(user_id, intent_type, query_content, query_time) "
                "VALUES (%s, %s, %s, %s)",
            params=(
                self.user_id,
                intent_type,
                json.dumps({"query": query}, ensure_ascii=False),
                now
            )
        )
        logger.info("[user_id=%s] 长期记忆已更新", self.user_id)

    def load_entities_from_db(self, limit: int = 20, close_after=True):
        """从数据库加载用户提问历史，按时间倒序取最近20条"""
        rows = self._db.fetch_all(
            sql="SELECT "
                "intent_type, query_content, query_time "
                "FROM query_history "
                "WHERE user_id = %s "
                "ORDER BY query_time DESC "
                "LIMIT %s",
            params=(self.user_id, limit),
            close_after=close_after
        )
        # 数据库取出来是最新数据在前，反转列表改成旧数据在前（时间正序）
        rows.reverse()
        # 构造用户提问历史记录列表
        self.entity_history = []
        for row in rows:
            try:
                # 从一行数据中解析出用户原始提问，取不到则为空字符串
                query_data = json.loads(row["query_content"]) # json字符串转字典
                query_text = query_data.get("query", "")
            except Exception:
                # JSON解析失败时，问句置空避免程序报错
                query_text = ""

            # 组装单条历史记录对象，添加到历史列表
            self.entity_history.append({
                "type": row["intent_type"],  # 意图分类类型
                "query": query_text,  # 解析后的用户原始提问文本
                # 格式化时间字符串，空时间则返回空
                "timestamp":
                    row["query_time"].strftime('%Y-%m-%d %H:%M:%S')
                    if row["query_time"] else ""
            })

    # ===============清空记忆===============
    def clear_memory(self):
        """清空所有记忆，同时清除数据库数据"""
        self.short_term_messages = []
        self.user_profile = {}
        self.current_task = {}
        self.entity_history = []
        self._db.execute("DELETE FROM short_term_messages WHERE user_id = %s", (self.user_id,))
        self._db.execute("DELETE FROM query_history WHERE user_id = %s", (self.user_id,))
        self._db.execute("DELETE FROM user_profiles WHERE user_id = %s", (self.user_id,))
        logger.info("[user_id=%s] 记忆已清空", self.user_id)

    # =======序列化：所有记忆信息打包为一个字典=======
    def to_dict(self) -> dict:
        """会话、用户偏好、任务、长期记忆打包为一个字典"""
        return {
            "short_term_messages": self.short_term_messages,
            "user_profile": self.user_profile,
            "current_task": self.current_task,
            "entity_history": self.entity_history[-5:]  # 5条长期记忆
        }

    # ======反序列化：从字典导入记忆，返回记忆管理类对象======
    @classmethod
    def from_dict(cls, data: dict, user_id: str = "") -> 'ConversationMemory':
        """从字典导入记忆，返回记忆管理类对象"""
        memory = cls(user_id=user_id)
        memory.short_term_messages = data.get("short_term_messages", [])
        memory.user_profile = data.get("user_profile", {})
        memory.current_task = data.get("current_task", {})
        memory.entity_history = data.get("entity_history", [])
        return memory


# 对象 👉 字典 👉 对象
# user_memory_obj = ConversationMemory(user_id='123')
# user_memory_dict = user_memory_obj.to_dict()
# user_memory_obj = ConversationMemory.from_dict(user_memory_dict, user_id="123")