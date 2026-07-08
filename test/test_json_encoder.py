"""DateDecimalToString JSON 编码器单元测试
运行：python -m test.test_json_encoder
"""
import sys
import os
import json
import unittest
from datetime import datetime, date, timedelta
from decimal import Decimal

# 项目根目录加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.json_encoder import DateDecimalToString


class TestDateDecimalToString(unittest.TestCase):
    """DateDecimalToString 自定义 JSON 编码器测试"""

    def test_datetime_serialization(self):
        """datetime 序列化为 'YYYY-MM-DD HH:MM:SS' 字符串"""
        dt = datetime(2026, 7, 7, 14, 30, 0)
        result = json.dumps({"time": dt}, cls=DateDecimalToString)
        self.assertEqual(result, '{"time": "2026-07-07 14:30:00"}')

    def test_date_serialization(self):
        """date 序列化为 'YYYY-MM-DD' 字符串"""
        d = date(2026, 7, 7)
        result = json.dumps({"day": d}, cls=DateDecimalToString)
        self.assertEqual(result, '{"day": "2026-07-07"}')

    def test_timedelta_serialization(self):
        """timedelta 序列化为字符串"""
        td = timedelta(days=1, hours=2, minutes=30)
        result = json.dumps({"duration": td}, cls=DateDecimalToString)
        self.assertIn("day", result)  # timedelta 字符串包含 "day"

    def test_decimal_serialization(self):
        """Decimal 序列化为 float（不带引号）"""
        d = Decimal("1280.50")
        result = json.dumps({"price": d}, cls=DateDecimalToString)
        self.assertEqual(result, '{"price": 1280.5}')

    def test_decimal_integer(self):
        """整数 Decimal 也转为 float"""
        d = Decimal("100")
        result = json.dumps({"count": d}, cls=DateDecimalToString)
        self.assertEqual(result, '{"count": 100.0}')

    def test_mixed_types_in_list(self):
        """列表中混合 datetime、date、Decimal 均正常序列化"""
        data = [
            datetime(2026, 7, 7, 8, 0, 0),
            date(2026, 7, 8),
            Decimal("99.99"),
        ]
        result = json.dumps(data, cls=DateDecimalToString)
        expected = '["2026-07-07 08:00:00", "2026-07-08", 99.99]'
        self.assertEqual(result, expected)

    def test_nested_dict(self):
        """嵌套字典中的各类型均正常序列化"""
        data = {
            "departure": datetime(2026, 7, 7, 8, 30),
            "arrival": datetime(2026, 7, 7, 11, 45),
            "duration": timedelta(hours=3, minutes=15),
            "ticket_date": date(2026, 7, 7),
            "price": Decimal("1280.00"),
            "seats": 300,
            "available": True,
            "passenger": None,
            "company": "国航",
        }
        result = json.dumps(data, cls=DateDecimalToString, ensure_ascii=False)
        # 无异常即为通过；验证关键字段
        self.assertIn('"departure": "2026-07-07 08:30:00"', result)
        self.assertIn('"price": 1280.0', result)
        self.assertIn('"company": "国航"', result)

    def test_unsupported_type_raises(self):
        """不支持的复杂对象应抛出 TypeError"""
        class UnknownObj:
            pass
        with self.assertRaises(TypeError):
            json.dumps({"obj": UnknownObj()}, cls=DateDecimalToString)

    def test_normal_types_still_work(self):
        """普通 JSON 类型不加 cls 也能正常工作"""
        data = {
            "name": "test",
            "age": 25,
            "active": True,
            "score": None,
            "tags": ["a", "b"],
        }
        result = json.dumps(data, cls=DateDecimalToString, ensure_ascii=False)
        parsed = json.loads(result)
        self.assertEqual(parsed, data)


if __name__ == "__main__":
    unittest.main()
