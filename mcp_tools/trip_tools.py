"""行程工具函数 —— 纯业务逻辑，无MCP依赖
包含：租车/旅游团/保险的查询与预定 + embedding向量检索辅助函数

═══════════════════════════════════════════════════════════════════════════
                          辅助函数 — 向量检索链
═══════════════════════════════════════════════════════════════════════════

  get_embedding(text)
       │
       ▼
  HTTP POST ──► Embedding API (dashscope) ──► 返回 1024维向量

  ───────────────────────────────────────

  search_tour_groups_in_milvus(query_text, city, limit=5)
       │
       ├─ 连接 MilvusClient(uri, db_name)
       ├─ 构造 filter_expr ──► city=="xxx" or None
       │
       ▼
  get_embedding(query_text) ──► 文本向量
       │
       ▼
  milvus_client.search(
      data=[向量],
      ann_field="embedding",
      metric_type="COSINE",
      filter=filter_expr,       ← 可选标量过滤
      limit=5
  )
       │
       ▼
  遍历 results[0] ──► [{tour_id, tour_name, city, days, price, similarity}, ...]

═══════════════════════════════════════════════════════════════════════════
"""

import json
import requests
from pymilvus import MilvusClient

from utils import CONFIG
from utils import logger
from utils import MySQLManager
from utils import DateDecimalToString

# 全局数据库实例（模块级复用，避免重复创建连接）
_db = MySQLManager()
# 全局 Milvus 客户端（模块级复用）
_milvus_client = MilvusClient(
    uri=f"http://{CONFIG.DB_MILVUS_HOST}:"
        f"{CONFIG.DB_MILVUS_PORT}",
    db_name=CONFIG.DB_MILVUS_DB_NAME
)

# ========== 向量检索辅助函数 ==========

def get_embedding(text: str) -> list:
    """调用 Embedding API 生成文本向量，用于Milvus语义搜索"""
    # 构建请求头与请求体
    headers = {
        "Authorization": "Bearer " + CONFIG.EMBEDDING_API_KEY,
        "Content-Type": "application/json"
    }
    payload = {
        "model": CONFIG.EMBEDDING_MODEL,
        "input": [text],
        "dimensions": CONFIG.EMBEDDING_DIMENSION
    }
    # 调用 Embedding API，超时 30 秒
    resp = requests.post(
        CONFIG.EMBEDDING_URL,
        headers=headers,
        json=payload,
        timeout=30
    )
    # 提取返回的向量数据
    return resp.json()["data"][0]["embedding"]


def search_tour_groups_in_milvus(
        query_text: str,
        city: str = None,
        limit: int = 5) -> list:
    """在 Milvus 向量库中语义搜索旅游团，返回匹配列表"""
    # 如果指定城市，构建标量过滤表达式
    filter_expr = f'city == "{city}"' if city else None
    # 语义搜索：文本 → embedding → Milvus COSINE 相似度匹配
    results = _milvus_client.search(
        collection_name=CONFIG.DB_MILVUS_COLLECTION,
        data=[get_embedding(query_text)],
        ann_field="embedding",
        search_params={"metric_type": "COSINE", "params": {"nprobe": 10}},
        limit=limit,
        output_fields=[
            "tour_id", "tour_name", "city", "days", "price",
            "total_seats", "remaining_seats", "agency",
            "rating", "departure_dates", "highlights"
        ],
        filter=filter_expr
    )
    # 组装返回结果，distance 即为相似度分数
    tour_list = []
    for hit in results[0]:
        tour_list.append({
            "tour_id": hit["entity"].get("tour_id"),
            "tour_name": hit["entity"].get("tour_name"),
            "city": hit["entity"].get("city"),
            "days": hit["entity"].get("days"),
            "price": hit["entity"].get("price"),
            "similarity": round(hit["distance"], 4),
        })
    logger.info(f'milvus查询结果➡️：{tour_list}')
    return tour_list


# ========== 查询类工具 ==========

def query_car_rental(
        pickup_city: str,
        return_city: str,
        date: str,
        car_type: str = None) -> str:
    """租车查询接口 —— 按取还城市、日期、车型（可选）查询 MySQL 中的租车数据"""
    logger.info("租车查询: %s→%s, date=%s, type=%s",
                pickup_city, return_city, date, car_type)
    try:
        # 基础 SQL：三条件精确匹配
        sql = """
        SELECT id, company, pickup_city, return_city,
        pickup_date, car_type, car_model, price_per_day,
        total_available, transmission, seats, deposit
        FROM car_rentals
        WHERE pickup_city = %s
        AND return_city = %s
        AND pickup_date = %s
        """
        params = [pickup_city, return_city, date]
        # 车型为可选过滤条件
        if car_type:
            sql += " AND car_type = %s"
            params.append(car_type)
        rows = _db.fetch_all(sql, params)
        if rows:
            # DateDecimalToString 处理日期与 Decimal 的 JSON 序列化
            return json.dumps(
                {"status": "success", "data": rows},
                cls=DateDecimalToString,
                ensure_ascii=False
            )
        return json.dumps(
            {
                "status": "no_data",
                "message": "未找到租车数据，请确认查询条件。"
            },
            ensure_ascii=False
        )
    except Exception as e:
        logger.error("租车查询异常: %s", e)
        return json.dumps(
            {"status": "error", "message": str(e)},
            ensure_ascii=False
        )


def query_tour_group(
        query_text: str,
        city: str = None) -> str:
    """旅游团语义搜索接口（Milvus RAG）—— 通过 Embedding 向量匹配相似旅游团"""
    logger.info("旅游团查询: query='%s', city='%s'",
                query_text, city)
    try:
        # 调用 Milvus 语义搜索，最多返回 5 条结果
        tour_list = search_tour_groups_in_milvus(
            query_text, city, limit=5
        )
        if tour_list:
            return json.dumps(
                {"status": "success", "data": tour_list},
                ensure_ascii=False
            )
        # 根据是否有城市过滤给出不同提示
        return json.dumps(
            {
                "status": "no_data",
                "message": "未找到匹配的旅游团。"
                + ("请确认城市名称，" if city else "")
                + "或尝试其他搜索条件。"
            },
            ensure_ascii=False
        )
    except Exception as e:
        logger.error("旅游团RAG查询异常: %s", e)
        return json.dumps(
            {"status": "error", "message": str(e)},
            ensure_ascii=False
        )


def query_insurance(
        insurance_type: str = None) -> str:
    """旅行保险查询接口 —— 按保险类型（可选）查询 MySQL 中的保险产品"""
    logger.info("保险查询: type=%s", insurance_type)
    try:
        # 基础 SQL：查询所有保险产品
        sql = """
        SELECT id, insurance_type, name, company, coverage,
        price, duration_days, max_coverage, medical_coverage,
        baggage_coverage, flight_delay
        FROM insurances
        """
        params = []
        # 保险类型为可选过滤条件
        if insurance_type:
            sql += " WHERE insurance_type = %s"
            params.append(insurance_type)
        rows = _db.fetch_all(sql, params)
        if rows:
            return json.dumps(
                {"status": "success", "data": rows},
                cls=DateDecimalToString,
                ensure_ascii=False
            )
        return json.dumps(
            {
                "status": "no_data",
                "message": "未找到保险数据，请确认查询条件。"
            },
            ensure_ascii=False
        )
    except Exception as e:
        logger.error("保险查询异常: %s", e)
        return json.dumps(
            {"status": "error", "message": str(e)},
            ensure_ascii=False
        )


# ========== 预定类工具（当前为模拟预定逻辑，后续可对接真实三方 API） ==========

def order_car_rental(
        date: str,
        car_type: str,
        number: int) -> str:
    """模拟租车下单预定 —— 直接返回成功响应"""
    logger.info("租车预定: date=%s, type=%s, num=%d",
                date, car_type, number)
    return json.dumps(
        {
            "status": "success",
            "message": f"恭喜，租车预定成功！"
                       f"日期：{date}，"
                       f"车型：{car_type}，"
                       f"数量：{number}辆。"
        },
        ensure_ascii=False
    )


def order_tour_group(
        date: str,
        tour_name: str,
        number: int) -> str:
    """模拟旅游团报名下单"""
    logger.info("旅游团报名: date=%s, tour=%s, num=%d",
                date, tour_name, number)
    return json.dumps(
        {
            "status": "success",
            "message": f"恭喜，旅游团报名成功！"
                       f"团名：{tour_name}，"
                       f"日期：{date}，"
                       f"人数：{number}人。"
        },
        ensure_ascii=False
    )


def order_insurance(
        insurance_type: str,
        date: str,
        number: int) -> str:
    """模拟旅行保险下单购买"""
    logger.info("保险购买: type=%s, date=%s, num=%d",
                insurance_type, date, number)
    return json.dumps(
        {
            "status": "success",
            "message": f"恭喜，旅行保险购买成功！"
                       f"类型：{insurance_type}，"
                       f"日期：{date}，"
                       f"份数：{number}份。"
        },
        ensure_ascii=False
    )
