"""Milvus 建库建 Collection（使用 MilvusManager）
运行：python -m data_init.milvus_init
"""
from pymilvus import MilvusClient, DataType

from utils import CONFIG
from utils import logger
from utils import MilvusManager


def build_travel_rag_schema():
    """构造 travel_rag Collection 的 Schema 与索引参数"""
    schema = MilvusClient.create_schema(
        auto_id=False,
        enable_dynamic_field=True,
        description="旅游团语义搜索向量库"
    )
    schema.add_field(
        field_name="tour_id", datatype=DataType.VARCHAR,
        is_primary=True, max_length=20, description="旅游团唯一标识"
    )
    schema.add_field(
        field_name="embedding", datatype=DataType.FLOAT_VECTOR,
        dim=CONFIG.EMBEDDING_DIMENSION, description="语义向量"
    )
    schema.add_field(
        field_name="tour_name", datatype=DataType.VARCHAR,
        max_length=200, description="旅游团名称"
    )
    schema.add_field(
        field_name="city", datatype=DataType.VARCHAR,
        max_length=20, description="出发城市"
    )
    schema.add_field(
        field_name="days", datatype=DataType.INT64, description="行程天数"
    )
    schema.add_field(
        field_name="price", datatype=DataType.DOUBLE, description="价格"
    )
    schema.add_field(
        field_name="total_seats", datatype=DataType.INT64, description="总名额"
    )
    schema.add_field(
        field_name="remaining_seats", datatype=DataType.INT64, description="剩余名额"
    )
    schema.add_field(
        field_name="agency", datatype=DataType.VARCHAR,
        max_length=100, description="旅行社名称"
    )
    schema.add_field(
        field_name="rating", datatype=DataType.DOUBLE, description="评分"
    )
    schema.add_field(
        field_name="departure_dates", datatype=DataType.VARCHAR,
        max_length=500, description="可出发日期"
    )
    schema.add_field(
        field_name="highlights", datatype=DataType.VARCHAR,
        max_length=500, description="行程亮点"
    )
    schema.add_field(
        field_name="desc_text", datatype=DataType.VARCHAR,
        max_length=500, description="用于生成向量的描述文本"
    )

    index_params = MilvusClient.prepare_index_params()
    index_params.add_index(
        field_name="embedding",
        index_type="IVF_FLAT",
        metric_type="COSINE",
        params={"nlist": 128}
    )
    return schema, index_params


def build_query_cache_schema():
    """构造 query_cache Collection 的 Schema 与索引参数（IP 度量，用于语义缓存）"""
    from pymilvus import CollectionSchema, FieldSchema
    fields = [
        FieldSchema(
            name="id",
            dtype=DataType.INT64,
            is_primary=True),
        FieldSchema(
            name="user_id",
            dtype=DataType.VARCHAR,
            max_length=64
        ),
        FieldSchema(
            name="query_text",
            dtype=DataType.VARCHAR,
            max_length=512
        ),
        FieldSchema(
            name="response_text",
            dtype=DataType.VARCHAR,
            max_length=4096
        ),
        FieldSchema(
            name="embedding",
            dtype=DataType.FLOAT_VECTOR,
            dim=CONFIG.EMBEDDING_DIMENSION
        ),
        FieldSchema(
            name="created_at",
            dtype=DataType.INT64
        ),
    ]
    schema = CollectionSchema(
        fields,
        description="LLM 语义查询缓存（user_id 隔离）"
    )

    index_params = MilvusClient.prepare_index_params()
    index_params.add_index(
        field_name="embedding",
        index_type="IVF_FLAT",
        metric_type="IP",
        params={"nlist": 128}
    )
    return schema, index_params


def init_milvus():
    """主流程：建库 → 建 travel_rag + query_cache 两个 Collection"""
    mgr = MilvusManager()
    mgr.ensure_database()

    # travel_rag
    schema, index_params = build_travel_rag_schema()
    mgr.ensure_collection(
        CONFIG.DB_MILVUS_COLLECTION,
        schema,
        index_params
    )

    # query_cache
    schema, index_params = build_query_cache_schema()
    mgr.ensure_collection(
        CONFIG.CACHE_MILVUS_COLLECTION,
        schema,
        index_params
    )

    logger.info("Milvus 初始化完成: DB=%s, Collections=%s",
                CONFIG.DB_MILVUS_DB_NAME,
                f"{CONFIG.DB_MILVUS_COLLECTION}, "
                f"{CONFIG.CACHE_MILVUS_COLLECTION}")


if __name__ == "__main__":
    init_milvus()
