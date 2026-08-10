"""Milvus 通用操作封装
复用自 data_init/testdata_insert_milvus.py
提供：连接管理、建库、建 Collection、向量生成、插入、搜索
"""
import requests
from pymilvus import MilvusClient

from utils import CONFIG
from utils import logger


class MilvusManager:
    """Milvus 连接、库/Collection 管理、向量操作统一封装"""

    def __init__(self, host=None, port=None, db_name=None):
        self._host = host or CONFIG.DB_MILVUS_HOST
        self._port = port or CONFIG.DB_MILVUS_PORT
        self._db_name = db_name or CONFIG.DB_MILVUS_DB_NAME
        self._client = MilvusClient(
            uri=f"http://{self._host}:{self._port}"
        )
        self._loaded = set() # 用于记录已加载的集合

    # ==================== 库管理 ====================
    def ensure_database(self):
        """目标库不存在则创建，并切换"""
        dbs = self._client.list_databases()
        if self._db_name not in dbs:
            self._client.create_database(self._db_name)
            logger.info("Milvus DB [%s] 创建成功", self._db_name)
        self._client.use_database(self._db_name)

    # ==================== Collection 管理 ====================
    def ensure_collection(
        self, coll_name: str,
        schema,           # CollectionSchema 对象
        index_params      # prepare_index_params() 返回值
    ):
        """Collection 不存在则创建，存在则加载到内存"""
        if self._client.has_collection(coll_name):
            logger.info("Collection [%s] 已存在，跳过创建", coll_name)
        else:
            self._client.create_collection(
                collection_name=coll_name,
                schema=schema,
                index_params=index_params
            )
            logger.info("Collection [%s] 创建成功", coll_name)
        self._client.load_collection(coll_name)
        self._loaded.add(coll_name) # 记录已加载的集合

    # ==================== 向量生成 ====================
    def generate_embedding(self, text: str) -> list | None:
        """调用 Embedding API 生成向量，失败返回 None"""
        try:
            headers = {
                "Authorization": "Bearer " + CONFIG.EMBEDDING_API_KEY,
                "Content-Type": "application/json"
            }
            payload = {
                "model": CONFIG.EMBEDDING_MODEL,
                "input": [text],
                "dimensions": CONFIG.EMBEDDING_DIMENSION
            }
            resp = requests.post(
                CONFIG.EMBEDDING_URL,
                headers=headers,
                json=payload,
                timeout=30
            )
            vector = resp.json()["data"][0]["embedding"]
            logger.debug("Embedding 生成成功: %s...", text[:30])
            return vector
        except Exception as e:
            logger.warning("Embedding 生成失败: %s", e)
            return None

    # ==================== 数据写入 ====================
    def insert(self, coll_name: str, data: list[dict]) -> dict:
        """upsert 写入，主键冲突则更新"""
        return self._client.upsert(
            collection_name=coll_name,
            data=data
        )

    # ==================== 向量搜索 ====================
    def search(
            self,
            coll_name: str,
            vector: list,
            top_k: int = 5,
            output_fields: list[str] | None = None,
            metric_type: str = "COSINE",
            expr: str | None = None
    ):
        """向量语义搜索，返回 results 列表"""
        # 将集合加载到内存，准备搜索
        if coll_name not in self._loaded:
            self._client.load_collection(coll_name)
            self._loaded.add(coll_name)

        return self._client.search(
            collection_name=coll_name,  # 要搜索的集合名称
            data=[vector],  # 查询向量（必须是二维列表）
            ann_field="embedding",  # 指定向量字段名
            search_params={  # 搜索参数
                "metric_type": metric_type,  # 相似度度量方式（COSINE/IP/L2）
                "params": {"nprobe": 16}  # 搜索时扫描的聚类数量（越大越准但越慢）
            },
            limit=top_k,  # 返回最相似的 top_k 条结果
            output_fields=output_fields or [],  # 返回结果中携带的标量字段
            filter=expr,  # 标量过滤条件（如 "age > 18"）
        )

    # ==================== 生命周期管理 ====================
    def __del__(self):
        """对象销毁时的兜底清理"""
        # 防御性检查：确保 _client 属性存在且不为 None
        if hasattr(self, '_client') and self._client is not None:
            try:
                # MilvusClient 没有显式的 close() 方法
                # 这里主要起到释放引用、触发底层连接池回收的作用
                del self._client
            except Exception:
                # 在对象销毁阶段，静默忽略所有异常，防止引发连锁报错
                pass

    # ============ 对外提供 milvus的client =============
    @property
    def client(self) -> MilvusClient:
        return self._client

    '''@property 装饰器的作用是把方法变成属性来调用。
    1. 效果对比：
    不加 @property：你要 obj.client() 才能拿到客户端
    加了 @property：你直接 obj.client 就能拿到客户端（不用加括号）
    2. 大白话： 让代码更简洁，看起来像是直接访问属性，但实际上走的是方法逻辑。
    3. 这段代码的作用： 
    把 _client 这个私有变量（带下划线）包装成只读的公开属性
    外部可以 obj.client 获取，但不能直接修改 obj._client。
    '''



