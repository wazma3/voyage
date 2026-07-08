"""一键清除项目所有数据：MySQL 库 → Milvus 库 → Redis 缓存
运行：python -m data_init.clear_all
"""
import redis

from utils import CONFIG
from utils import logger
from utils import MySQLManager
from utils import MilvusManager


def clear_mysql():
    """DROP 数据库（含全部表）"""
    try:
        db = MySQLManager()
        db.ensure_connection()
        db.execute(f"DROP DATABASE IF EXISTS {CONFIG.DB_MYSQL_DATABASE}")
        db.close()
        logger.info("MySQL: DB [%s] 已删除", CONFIG.DB_MYSQL_DATABASE)
    except Exception as e:
        logger.warning("MySQL: DB [%s] 不存在，跳过", CONFIG.DB_MYSQL_DATABASE)


def clear_milvus():
    """先删集合再删库（含 travel_rag + query_cache）"""
    # Milvus 要求先删集合才能删库
    mgr = MilvusManager()
    dbs = mgr.client.list_databases()
    if CONFIG.DB_MILVUS_DB_NAME not in dbs:
        logger.info("Milvus: DB [%s] 不存在，跳过", CONFIG.DB_MILVUS_DB_NAME)
        return

    mgr.client.use_database(CONFIG.DB_MILVUS_DB_NAME)
    for coll in mgr.client.list_collections():
        mgr.client.drop_collection(coll)
        logger.info("Milvus: Collection [%s] 已删除", coll)
    mgr.client.drop_database(CONFIG.DB_MILVUS_DB_NAME)
    logger.info("Milvus: DB [%s] 已删除", CONFIG.DB_MILVUS_DB_NAME)


def clear_redis():
    """仅删除本项目前缀的 key（不影响同一 DB 中其他项目）"""
    r = redis.Redis(
        host=CONFIG.CACHE_REDIS_HOST,
        port=CONFIG.CACHE_REDIS_PORT,
        db=CONFIG.CACHE_REDIS_DB,
        password=CONFIG.CACHE_REDIS_PASSWORD,
    )
    pattern = f"{CONFIG.CACHE_REDIS_KEY_PREFIX}:*"
    count = 0
    for key in r.scan_iter(match=pattern, count=100):
        r.delete(key)
        count += 1
    logger.info("Redis: 已删除 %d 个 [%s] 前缀 key", count, CONFIG.CACHE_REDIS_KEY_PREFIX)


def clear_all():
    print("=" * 50)
    print("  一键清除 MySQL + Milvus + Redis")
    print("=" * 50)

    clear_mysql()
    clear_milvus()
    clear_redis()

    print("\n全部清除完成。如需重新初始化，请执行：")
    print("  python -m data_init.mysql_init")
    print("  python -m data_init.milvus_init")
    print("  python -m data_init.testdata_insert_mysql")
    print("  python -m data_init.testdata_insert_milvus")


if __name__ == "__main__":
    clear_all()
