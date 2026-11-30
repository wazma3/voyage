"""LLM 响应双层缓存
Redis 精确匹配（带 user_id 隔离） + Milvus 语义匹配（user_id 隔离）
query_cache Collection 由 data_init/milvus_init.py 统一创建
Milvus TTL 配置: CONFIG.CACHE_MILVUS_TTL
"""
import hashlib
import time
import redis

from utils import CONFIG
from utils import logger
from utils import MilvusManager


# TODO 简化版雪花算法 生成唯一ID
import os, time, threading
_snowflake_lock = threading.Lock() # 防止多线程同时改下面的变量，保证安全。
_last_ms = 0 # 上次生成ID时的毫秒时间戳
_seq = 0 # 同一毫秒内的序列号（第几次生成）
# 同一服务器上的进程号取模，区分不同 worker
_worker_id = os.getpid() % 1024 # ⬅️唯一漏点：思考：多服务器咋办？
def _next_id():
    global _last_ms, _seq
    ms = int(time.time() * 1000) # 当前毫秒时间戳
    with _snowflake_lock: # 线程锁上下文
        if ms == _last_ms:  # 跟上次是同一毫秒
            _seq += 1 # 序号就+1
        else:
            _seq = 0 # 不同毫秒 序列号就归零
            _last_ms = ms # 更新"上次毫秒"
    # 把三部分拼成一个63位数 并返回
    return (ms << 22) | (_worker_id << 12) | (_seq % 4096)
# 雪花算法生成唯一63位ID分配：
# | 时间戳(ms) | worker_id | 序列号(seq) |
# |  41位      |   10位    |   12位      |
# ms << 22：时间戳左移22位（给worker和seq腾位置）
# _worker_id << 12：worker_id左移12位（给seq腾位置）
# _seq % 4096：序列号最多4096个（12位能装0~4095）
# |：用"或"运算把三部分拼起来

class CacheManager:
    """双层缓存管理器
    第一层 Redis 精确（用户隔离） → 第二层 Milvus 语义（用户隔离）
    """

    def __init__(self):
        # ── Milvus（全局语义缓存）──
        self._milvus = MilvusManager(
            host=CONFIG.CACHE_MILVUS_HOST,
            port=CONFIG.CACHE_MILVUS_PORT,
            db_name=CONFIG.CACHE_MILVUS_DB_NAME # 缓存专用库
        )
        self._milvus.ensure_database()

        # ── Redis（用户隔离精确缓存）──
        self._redis = redis.Redis(
            host=CONFIG.CACHE_REDIS_HOST,
            port=CONFIG.CACHE_REDIS_PORT,
            db=CONFIG.CACHE_REDIS_DB,
            password=CONFIG.CACHE_REDIS_PASSWORD,
            decode_responses=True,
        )
        logger.info("CacheManager 初始化完成 (Redis + Milvus)")

    # ================== 静态工具方法 =================
    @staticmethod
    def _hash(text: str) -> str:
        """对文本进行 MD5 哈希截取"""
        return hashlib.md5(text.encode()).hexdigest()[:16]

    @staticmethod
    def _k(user_id: str, text: str) -> str:
        """生成 Redis 精确缓存的 Key（加入user_id实现用户隔离）"""
        return f"{CONFIG.CACHE_REDIS_KEY_PREFIX}:exact:{user_id}:{CacheManager._hash(text)}"

    # ============= Redis 精确缓存（用户隔离） ========
    def exact_get(self, user_id: str, query: str) -> str | None:
        """精确命中返回响应文本，未命中返回 None"""
        val = self._redis.get(self._k(user_id, query))
        return val

    def exact_set(self, user_id: str, query: str, response: str):
        """写入精确缓存，TTL 由 CONFIG.CACHE_REDIS_TTL 控制"""
        self._redis.setex(
            self._k(user_id, query),
            CONFIG.CACHE_REDIS_TTL,
            response
        )

    # ======== Milvus 语义缓存（user_id 隔离） =================
    def semantic_get(self, user_id: str, query: str) -> str | None:
        """语义匹配命中返回响应文本，未命中返回 None
        expr 过滤：user_id 隔离 + created_at > 当前时间 - TTL"""
        vec = self._milvus.generate_embedding(query)
        if vec is None:
            return None

        cutoff = int(time.time()) - CONFIG.CACHE_MILVUS_TTL
        expr = f'user_id == "{user_id}" && created_at > {cutoff}'

        results = self._milvus.search(
            coll_name=CONFIG.CACHE_MILVUS_COLLECTION,
            vector=vec,
            top_k=1,
            output_fields=["query_text", "response_text", "created_at"],
            metric_type="IP",
            expr=expr,
        )
        if results and results[0]:
            hit = results[0][0]
            if hit.distance >= CONFIG.CACHE_SIMILARITY_THRESHOLD:
                logger.info(
                    "Milvus 语义缓存命中 [user_id=%s]: '%s' ~ '%s' score=%.3f",
                    user_id,
                    query[:30],
                    hit["entity"].get("query_text", "")[:30],
                    hit.distance
                )
                return hit["entity"]["response_text"]
        return None

    def semantic_set(self, user_id: str, query: str, response: str):
        """写入语义缓存（user_id 隔离），写入前清理该用户过期数据"""
        vec = self._milvus.generate_embedding(query)
        if vec is None:
            return

        # 清理该用户超过 TTL 的过期缓存
        cutoff = int(time.time()) - CONFIG.CACHE_MILVUS_TTL
        try:
            self._milvus.client.delete(
                collection_name=CONFIG.CACHE_MILVUS_COLLECTION,
                filter=f'user_id == "{user_id}" && created_at <= {cutoff}'
            )
        except Exception as e:
            logger.warning("Milvus 过期缓存清理失败: %s", e)

        self._milvus.insert(CONFIG.CACHE_MILVUS_COLLECTION, [{
            "id": _next_id(),  # 唯一ID，使用简化版雪花算法生成
            "user_id": user_id,
            "query_text": query,
            "response_text": response,
            "embedding": vec,
            "created_at": int(time.time()),
        }])

    # ============= 组合入口（对外暴露的核心方法） ===============
    def get(self, user_id: str, query: str) -> str | None:
        """先 Redis 精确（隔离） → 后 Milvus 语义（隔离），命中返回响应"""
        # 1. 先查用户专属的 Redis 精确缓存
        result = self.exact_get(user_id, query)
        if result:
            logger.info("Redis 精确缓存命中 [user_id=%s]: %s...", user_id, query[:30])
            return result

        # 2. 未命中，再查用户隔离的 Milvus 语义缓存
        result = self.semantic_get(user_id, query)
        if result:
            # todo redis中没有，milvus中有，需要写回redis
            self.exact_set(user_id, query, result) # TODO 👈回写优化、缓存提升
            return result

        return None

    def set(self, user_id: str, query: str, response: str):
        """双写：Redis 精确（隔离） + Milvus 语义（隔离）"""
        self.exact_set(user_id, query, response)
        self.semantic_set(user_id, query, response)

    # ==================== 缓存清理 ====================
    def flush_user(self, user_id: str):
        """清空指定用户的双层缓存"""
        # 1. Redis：扫描该用户所有 key 并删除
        pattern = f"{CONFIG.CACHE_REDIS_KEY_PREFIX}:exact:{user_id}:*"
        keys = list(self._redis.scan_iter(match=pattern))
        if keys:
            self._redis.delete(*keys)
            logger.info("Redis 缓存已清空 [user_id=%s]: %d 条", user_id, len(keys))

        # 2. Milvus：删除该用户所有语义缓存
        try:
            self._milvus.client.delete(
                collection_name=CONFIG.CACHE_MILVUS_COLLECTION,
                filter=f'user_id == "{user_id}"'
            )
            logger.info("Milvus 语义缓存已清空 [user_id=%s]", user_id)
        except Exception as e:
            logger.warning("Milvus 缓存清理失败 [user_id=%s]: %s", user_id, e)

    def flush_all(self):
        """清空所有用户的双层缓存"""
        # 1. Redis：清空整个 DB
        self._redis.flushdb()
        logger.info("Redis 全部缓存已清空")

        # 2. Milvus：删除 collection 中所有数据
        try:
            self._milvus.client.delete(
                collection_name=CONFIG.CACHE_MILVUS_COLLECTION,
                filter=""  # 空表达式 = 删全部
            )
            logger.info("Milvus 全部语义缓存已清空")
        except Exception as e:
            logger.warning("Milvus 全部缓存清理失败: %s", e)
