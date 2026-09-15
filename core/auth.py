"""
Token 认证模块 —— 登录/校验/Session管理

迭代改进新增：
- 借鉴新版 V8.2-beta 的认证机制
- JWT Token 生成与校验
- Session 管理（创建/销毁/过期检查）
- 与 7 层架构解耦：认证逻辑独立在 core/auth.py
- FastAPI 中间件在 main_http_api.py 中调用本模块

使用示例：
    from core.auth import AuthManager
    
    auth = AuthManager()
    
    # 登录
    token = auth.login(user_id="user_001", password="xxx")
    
    # 校验
    is_valid, user_id = auth.verify_token(token)
    
    # 注销
    auth.logout(token)
"""
import os
import time
import uuid
import hashlib
import hmac
from typing import Optional, Tuple
from utils import logger
from utils import MySQLManager


class AuthManager:
    """Token 认证管理器
    
    生产环境建议使用 JWT（需要安装 PyJWT 包），
    教学版本使用 HMAC-SHA256 签名实现，无额外依赖。
    """

    def __init__(self, secret_key: str = None, token_ttl: int = 86400):
        """
        参数:
            secret_key: 签名密钥（默认从环境变量或硬编码）
            token_ttl: Token 有效期（秒），默认 24 小时
        """
        self._secret_key = secret_key or os.environ.get(
            "AUTH_SECRET_KEY",
            "voyage-a2a-secret-key-change-in-production"
        )
        self._token_ttl = token_ttl

        # 内存 Session 存储（生产环境建议换 Redis）
        # {token: {"user_id": ..., "created_at": ..., "expires_at": ...}}
        self._sessions: dict[str, dict] = {}

    def login(self, user_id: str, password: str) -> Optional[str]:
        """用户登录
        
        参数:
            user_id: 用户ID
            password: 明文密码
        
        返回:
            str: Token 字符串，登录失败返回 None
        """
        # 查询数据库校验密码
        if not self._verify_password(user_id, password):
            logger.warning(f"登录失败: user_id={user_id}")
            return None

        # 生成 Token
        token = self._generate_token(user_id)

        # 记录 Session
        now = time.time()
        self._sessions[token] = {
            "user_id": user_id,
            "created_at": now,
            "expires_at": now + self._token_ttl,
        }

        logger.info(f"登录成功: user_id={user_id}")
        return token

    def verify_token(self, token: str) -> Tuple[bool, Optional[str]]:
        """校验 Token
        
        参数:
            token: Token 字符串
        
        返回:
            Tuple[bool, Optional[str]]:
                (是否有效, 用户ID)
                有效时返回 (True, user_id)
                无效时返回 (False, None)
        """
        if not token:
            return False, None

        # 检查 Session 是否存在
        session = self._sessions.get(token)
        if not session:
            return False, None

        # 检查是否过期
        if time.time() > session["expires_at"]:
            # 过期，清理 Session
            self._sessions.pop(token, None)
            logger.info(f"Token 过期: user_id={session['user_id']}")
            return False, None

        return True, session["user_id"]

    def logout(self, token: str) -> bool:
        """用户注销
        
        参数:
            token: Token 字符串
        
        返回:
            bool: 是否成功注销
        """
        session = self._sessions.pop(token, None)
        if session:
            logger.info(f"注销成功: user_id={session['user_id']}")
            return True
        return False

    def get_user_id(self, token: str) -> Optional[str]:
        """从 Token 获取用户ID（便捷方法）
        
        参数:
            token: Token 字符串
        
        返回:
            str: 用户ID，无效则返回 None
        """
        is_valid, user_id = self.verify_token(token)
        return user_id if is_valid else None

    def _generate_token(self, user_id: str) -> str:
        """生成签名 Token
        
        格式: {uuid}.{user_id}.{timestamp}.{signature}
        """
        raw_id = str(uuid.uuid4())
        timestamp = str(int(time.time()))
        payload = f"{raw_id}.{user_id}.{timestamp}"
        signature = hmac.new(
            self._secret_key.encode(),
            payload.encode(),
            hashlib.sha256
        ).hexdigest()[:16]
        return f"{payload}.{signature}"

    @staticmethod
    def _hash_password(password: str, salt: str = "voyage_salt") -> str:
        """密码哈希：salt + SHA256
        
        参数:
            password: 明文密码
            salt: 盐值（固定前缀）
        
        返回:
            str: 64位十六进制哈希值
        """
        return hashlib.sha256((salt + password).encode()).hexdigest()

    def register(self, user_id: str, password: str, nickname: str = "") -> Tuple[bool, str]:
        """用户注册
        
        参数:
            user_id: 用户ID（登录账号）
            password: 明文密码
            nickname: 昵称（可选）
        
        返回:
            Tuple[bool, str]: (是否成功, 提示信息)
        """
        if not user_id or not password:
            return False, "用户ID和密码不能为空"

        # 检查用户是否已存在
        db = MySQLManager()
        db.ensure_connection()
        rows = db.fetch_all(
            "SELECT user_id FROM users WHERE user_id = %s", (user_id,)
        )
        if rows:
            db.close()
            return False, "该用户ID已存在"

        # 插入新用户
        pwd_hash = self._hash_password(password)
        db.execute(
            "INSERT INTO users (user_id, password_hash, nickname) VALUES (%s, %s, %s)",
            (user_id, pwd_hash, nickname or user_id)
        )
        db.close()
        logger.info(f"注册成功: user_id={user_id}")
        return True, "注册成功"

    def _verify_password(self, user_id: str, password: str) -> bool:
        """密码校验：查询数据库比对哈希
        
        参数:
            user_id: 用户ID
            password: 明文密码
        
        返回:
            bool: 密码是否正确
        """
        db = MySQLManager()
        db.ensure_connection()
        rows = db.fetch_all(
            "SELECT password_hash FROM users WHERE user_id = %s", (user_id,)
        )
        db.close()
        if not rows:
            return False
        stored_hash = rows[0]["password_hash"]
        return stored_hash == self._hash_password(password)

    @property
    def session_count(self) -> int:
        """当前活跃 Session 数量"""
        return len(self._sessions)

    def cleanup_expired(self) -> int:
        """清理过期 Session
        
        返回:
            int: 清理的数量
        """
        now = time.time()
        expired = [
            token for token, session in self._sessions.items()
            if now > session["expires_at"]
        ]
        for token in expired:
            self._sessions.pop(token)
        if expired:
            logger.info(f"清理过期 Session: {len(expired)} 个")
        return len(expired)


# 全局单例
AUTH_MANAGER = AuthManager()
