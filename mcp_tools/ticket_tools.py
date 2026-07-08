"""票务工具函数 —— 纯业务逻辑，无MCP依赖
包含：火车票/机票/演唱会票的查询与预定
"""

import json

from utils import logger
from utils import MySQLManager
from utils import DateDecimalToString

# 全局数据库实例
_db = MySQLManager()


# ========== 查询类工具 ==========

def query_train(
        departure_city: str,
        arrival_city: str,
        date: str,
        seat_type: str = None) -> str:
    """火车票查询接口"""
    logger.info("火车票查询: %s→%s, date=%s, seat=%s",
                departure_city, arrival_city, date, seat_type)
    try:
        sql = """
        SELECT id, departure_city, arrival_city, 
        departure_time, arrival_time,train_number, 
        seat_type, price, remaining_seats
        FROM train_tickets
        WHERE departure_city = %s 
        AND arrival_city = %s 
        AND DATE(departure_time) = %s
        """
        params = [departure_city, arrival_city, date]
        if seat_type:
            sql += " AND seat_type = %s"
            params.append(seat_type)
        # _db = MySQLManager()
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
                "message": "未找到火车票数据，请确认查询条件。"
             },
            ensure_ascii=False
        )
    except Exception as e:
        logger.error("火车票查询异常: %s", e)
        return json.dumps(
            {"status": "error", "message": str(e)},
            ensure_ascii=False
        )


def query_flight(
        departure_city: str,
        arrival_city: str,
        date: str,
        cabin_type: str = None) -> str:
    """航班机票查询接口"""
    logger.info("机票查询: %s→%s, date=%s, cabin=%s",
                departure_city, arrival_city, date, cabin_type)
    try:
        sql = """
        SELECT id, departure_city, arrival_city, 
        departure_time, arrival_time, flight_number, 
        cabin_type, price, remaining_seats
        FROM flight_tickets
        WHERE departure_city = %s 
        AND arrival_city = %s 
        AND DATE(departure_time) = %s
        """
        params = [departure_city, arrival_city, date]
        if cabin_type:
            sql += " AND cabin_type = %s"
            params.append(cabin_type)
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
                "message": "未找到机票数据，请确认查询条件。"
            },
            ensure_ascii=False
        )
    except Exception as e:
        logger.error("机票查询异常: %s", e)
        return json.dumps(
            {"status": "error", "message": str(e)},
            ensure_ascii=False
        )


def query_concert(
        city: str,
        artist: str,
        date: str,
        ticket_type: str = None) -> str:
    """演唱会票务查询接口"""
    logger.info("演唱会查询: city=%s, artist=%s, date=%s, type=%s",
                city, artist, date, ticket_type)
    try:
        sql = """
        SELECT id, artist, city, venue, start_time, 
        end_time, ticket_type, price, remaining_seats
        FROM concert_tickets
        WHERE city = %s 
        AND artist = %s 
        AND DATE(start_time) = %s
        """
        params = [city, artist, date]
        if ticket_type:
            sql += " AND ticket_type = %s"
            params.append(ticket_type)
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
                "message": "未找到演唱会票数据，请确认查询条件。"
            },
            ensure_ascii=False
        )
    except Exception as e:
        logger.error("演唱会查询异常: %s", e)
        return json.dumps(
            {"status": "error", "message": str(e)},
            ensure_ascii=False
        )


# ========== 预定类工具（模拟预定逻辑） ==========

def order_train(
        departure_date: str,
        train_number: str,
        seat_type: str,
        number: int) -> str:
    """模拟火车票下单预定"""
    logger.info("火车票预定: date=%s, train=%s, seat=%s, num=%d",
                departure_date, train_number, seat_type, number)
    return json.dumps(
        {
            "status": "success",
            "message": f"恭喜，火车票预定成功！"
                       f"日期：{departure_date}，"
                       f"车次：{train_number}，"
                       f"座位：{seat_type}，"
                       f"数量：{number}张。"
        },
        ensure_ascii=False
    )


def order_flight(
        departure_date: str,
        flight_number: str,
        cabin_type: str,
        number: int) -> str:
    """模拟机票下单预定"""
    logger.info("机票预定: date=%s, flight=%s, cabin=%s, num=%d",
                departure_date, flight_number, cabin_type, number)
    return json.dumps(
        {
            "status": "success",
            "message": f"恭喜，机票预定成功！"
                       f"日期：{departure_date}，"
                       f"航班号：{flight_number}，"
                       f"舱位：{cabin_type}，"
                       f"数量：{number}张。"
        },
        ensure_ascii=False
    )


def order_concert(
        start_date: str,
        artist: str,
        venue: str,
        ticket_type: str,
        number: int) -> str:
    """模拟演唱会门票下单预定"""
    logger.info("演出票预定: date=%s, artist=%s, venue=%s, type=%s, num=%d",
                start_date, artist, venue, ticket_type, number)
    return json.dumps(
        {
            "status": "success",
            "message": f"恭喜，演出票预定成功！"
                       f"日期：{start_date}，"
                       f"艺人：{artist}，"
                       f"场馆：{venue}，"
                       f"票类型：{ticket_type}，"
                       f"数量：{number}张。"
        },
        ensure_ascii=False
    )
