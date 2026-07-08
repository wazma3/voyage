"""query_weather 集成测试 —— 测试 MySQL 天气数据查询
运行：python -m test.test_query_weather
前提：MySQL 在线 + 库表已建立（执行过 data_init/mysql_init.py）
"""
import sys
import os
import json
import unittest
from datetime import date

# 项目根目录加入 sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from mcp_tools.weather_tools import query_weather


class TestQueryWeatherIntegration(unittest.TestCase):
    """query_weather 集成测试（依赖 MySQL 和测试数据）"""

    def test_query_weather_returns_json_string(self):
        """query_weather 返回 JSON 字符串"""
        result = query_weather("北京", "2000-01-01", "2000-01-02")
        self.assertIsInstance(result, str)
        # 可正常解析为字典
        data = json.loads(result)
        self.assertIsInstance(data, dict)

    def test_query_weather_status_field(self):
        """返回 JSON 必须包含 status 字段"""
        result = query_weather("北京", "2000-01-01", "2000-01-02")
        data = json.loads(result)
        self.assertIn("status", data)

    def test_query_weather_known_city_has_data(self):
        """查询有数据的城市（如北京）应返回 success 或 no_data"""
        today = date.today().strftime("%Y-%m-%d")
        result = query_weather("北京", today, today)
        data = json.loads(result)
        self.assertIn(data["status"], ("success", "no_data"),
                      f"预期 success/no_data, 实际 {data['status']}")

    def test_query_weather_success_has_data_field(self):
        """status=success 时必须包含 data 字段"""
        today = date.today().strftime("%Y-%m-%d")
        result = query_weather("北京", today, today)
        data = json.loads(result)
        if data["status"] == "success":
            self.assertIn("data", data)
            self.assertIsInstance(data["data"], list)

    def test_query_weather_unknown_city_no_data(self):
        """查不存在的城市返回 no_data"""
        result = query_weather("不存在的城市XYZ", "2000-01-01", "2000-01-01")
        data = json.loads(result)
        self.assertEqual(data["status"], "no_data")

    def test_query_weather_no_data_has_message(self):
        """no_data 时必须包含 message 提示"""
        result = query_weather("不存在的城市", "2000-01-01", "2000-01-01")
        data = json.loads(result)
        self.assertIn("message", data)
        self.assertIsInstance(data["message"], str)
        self.assertGreater(len(data["message"]), 0)

    def test_query_weather_data_fields_structure(self):
        """success 时 data 中每条记录包含关键天气字段"""
        today = date.today().strftime("%Y-%m-%d")
        result = query_weather("北京", today, today)
        data = json.loads(result)
        if data["status"] == "success" and data["data"]:
            row = data["data"][0]
            required_fields = ["city", "fx_date", "temp_max", "temp_min", "text_day"]
            for field in required_fields:
                self.assertIn(field, row, f"缺少字段 {field}")

    def test_query_weather_date_types_serialized(self):
        """日期和 Decimal 字段通过 DateDecimalToString 正确序列化"""
        today = date.today().strftime("%Y-%m-%d")
        result = query_weather("北京", today, today)
        data = json.loads(result)
        if data["status"] == "success" and data["data"]:
            row = data["data"][0]
            # fx_date 应为字符串 "YYYY-MM-DD"
            self.assertIsInstance(row["fx_date"], str)
            # temp_max 应为数字
            self.assertIsInstance(row["temp_max"], (int, float))

    def test_query_weather_empty_result_for_ancient_date(self):
        """查询远古日期应返回 no_data"""
        result = query_weather("北京", "1900-01-01", "1900-01-01")
        data = json.loads(result)
        self.assertEqual(data["status"], "no_data")

    def test_query_weather_multiple_day_range(self):
        """查询多天范围返回多条记录或 no_data"""
        result = query_weather("北京", "2020-01-01", "2020-01-05")
        data = json.loads(result)
        self.assertIn(data["status"], ("success", "no_data"))
        if data["status"] == "success":
            self.assertIsInstance(data["data"], list)
            # 天数范围内最多 5 条
            self.assertLessEqual(len(data["data"]), 5)

    def test_query_weather_same_start_end(self):
        """start_date == end_date 正常查询"""
        result = query_weather("北京", "2020-06-15", "2020-06-15")
        data = json.loads(result)
        self.assertIn("status", data)


if __name__ == "__main__":
    unittest.main()
