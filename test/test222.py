"""DateDecimalToString JSON 编码器单元测试（高覆盖率）
运行：python -m test.test222
"""
import sys
import os
import json
import unittest
from datetime import datetime, date, timedelta
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.json_encoder import DateDecimalToString


class TestDateDecimalToString(unittest.TestCase):
    """DateDecimalToString 自定义 JSON 编码器测试"""

    # ==================== datetime ====================

    def test_datetime_basic(self):
        """datetime 基本序列化 → 'YYYY-MM-DD HH:MM:SS'"""
        dt = datetime(2026, 7, 7, 14, 30, 0)
        result = json.dumps({"t": dt}, cls=DateDecimalToString)
        self.assertEqual(result, '{"t": "2026-07-07 14:30:00"}')

    def test_datetime_midnight(self):
        """datetime 零点边界：00:00:00"""
        dt = datetime(2026, 1, 1, 0, 0, 0)
        result = json.dumps({"t": dt}, cls=DateDecimalToString)
        self.assertEqual(result, '{"t": "2026-01-01 00:00:00"}')

    def test_datetime_end_of_day(self):
        """datetime 23:59:59 边界"""
        dt = datetime(2026, 12, 31, 23, 59, 59)
        result = json.dumps({"t": dt}, cls=DateDecimalToString)
        self.assertEqual(result, '{"t": "2026-12-31 23:59:59"}')

    def test_datetime_with_microseconds(self):
        """datetime 带微秒 → 微秒被 strftime 截断到秒"""
        dt = datetime(2026, 7, 7, 14, 30, 0, 123456)
        result = json.dumps({"t": dt}, cls=DateDecimalToString)
        self.assertEqual(result, '{"t": "2026-07-07 14:30:00"}')

    def test_datetime_leap_year(self):
        """datetime 闰年 2月29日"""
        dt = datetime(2024, 2, 29, 12, 0, 0)
        result = json.dumps({"t": dt}, cls=DateDecimalToString)
        self.assertEqual(result, '{"t": "2024-02-29 12:00:00"}')

    def test_datetime_multiple_instances(self):
        """多个 datetime 各自独立序列化"""
        data = {
            "departure": datetime(2026, 7, 7, 8, 0),
            "arrival": datetime(2026, 7, 7, 12, 0),
        }
        result = json.dumps(data, cls=DateDecimalToString)
        self.assertIn('"departure": "2026-07-07 08:00:00"', result)
        self.assertIn('"arrival": "2026-07-07 12:00:00"', result)

    # ==================== date ====================

    def test_date_basic(self):
        """date 基本序列化 → 'YYYY-MM-DD'"""
        d = date(2026, 7, 7)
        result = json.dumps({"d": d}, cls=DateDecimalToString)
        self.assertEqual(result, '{"d": "2026-07-07"}')

    def test_date_leap_year(self):
        """date 闰年 2月29日"""
        d = date(2024, 2, 29)
        result = json.dumps({"d": d}, cls=DateDecimalToString)
        self.assertEqual(result, '{"d": "2024-02-29"}')

    def test_date_min(self):
        """date 最小值 date.min"""
        d = date.min
        result = json.dumps({"d": d}, cls=DateDecimalToString)
        expected = '{"d": "%s"}' % d.strftime('%Y-%m-%d')
        self.assertEqual(result, expected)

    def test_date_max(self):
        """date 最大值 date.max"""
        d = date.max
        result = json.dumps({"d": d}, cls=DateDecimalToString)
        expected = '{"d": "%s"}' % d.strftime('%Y-%m-%d')
        self.assertEqual(result, expected)

    def test_date_list(self):
        """列表中多个 date 均可序列化"""
        data = [date(2026, 7, 7), date(2026, 7, 8), date(2026, 7, 9)]
        result = json.dumps(data, cls=DateDecimalToString)
        self.assertEqual(
            result,
            '["2026-07-07", "2026-07-08", "2026-07-09"]'
        )

    # datetime 是 date 的子类，验证 datetime 走 datetime 分支而非 date 分支
    def test_datetime_not_confused_with_date(self):
        """datetime 是 date 子类，但优先级正确 → 走 datetime 分支"""
        dt = datetime(2026, 7, 7, 14, 30, 0)
        result = json.dumps({"t": dt}, cls=DateDecimalToString)
        # 走 datetime 分支（含时间），而非 date 分支（只有日期）
        self.assertEqual(result, '{"t": "2026-07-07 14:30:00"}')

    # ==================== timedelta ====================

    def test_timedelta_basic(self):
        """timedelta days+hours+minutes → str"""
        td = timedelta(days=1, hours=2, minutes=30)
        result = json.dumps({"dur": td}, cls=DateDecimalToString)
        self.assertIn("day", result)

    def test_timedelta_zero(self):
        """timedelta(0) 零值"""
        td = timedelta(0)
        result = json.dumps({"dur": td}, cls=DateDecimalToString)
        self.assertEqual(result, '{"dur": "0:00:00"}')

    def test_timedelta_only_seconds(self):
        """timedelta 仅秒数"""
        td = timedelta(seconds=90)
        result = json.dumps({"dur": td}, cls=DateDecimalToString)
        self.assertIn("30", result)  # 1:30

    def test_timedelta_only_microseconds(self):
        """timedelta 仅微秒"""
        td = timedelta(microseconds=500000)
        result = json.dumps({"dur": td}, cls=DateDecimalToString)
        self.assertIn("0:00:00.500000", result)

    def test_timedelta_negative(self):
        """timedelta 负值"""
        td = timedelta(days=-1, hours=-3)
        result = json.dumps({"dur": td}, cls=DateDecimalToString)
        self.assertIn("-", result)

    def test_timedelta_full(self):
        """timedelta 全字段：days, hours, minutes, seconds, microseconds"""
        td = timedelta(days=2, hours=5, minutes=30, seconds=15, microseconds=250000)
        result = json.dumps({"dur": td}, cls=DateDecimalToString)
        self.assertIn("2 days", result)

    # ==================== Decimal ====================

    def test_decimal_basic(self):
        """Decimal 小数 → float 数字（不带引号）"""
        d = Decimal("1280.50")
        result = json.dumps({"p": d}, cls=DateDecimalToString)
        self.assertEqual(result, '{"p": 1280.5}')

    def test_decimal_integer(self):
        """Decimal 整数 → float（带 .0）"""
        d = Decimal("100")
        result = json.dumps({"c": d}, cls=DateDecimalToString)
        self.assertEqual(result, '{"c": 100.0}')

    def test_decimal_zero(self):
        """Decimal("0") → 0.0"""
        d = Decimal("0")
        result = json.dumps({"z": d}, cls=DateDecimalToString)
        self.assertEqual(result, '{"z": 0.0}')

    def test_decimal_negative(self):
        """Decimal 负数 → 负 float"""
        d = Decimal("-99.99")
        result = json.dumps({"n": d}, cls=DateDecimalToString)
        self.assertEqual(result, '{"n": -99.99}')

    def test_decimal_large_precision(self):
        """Decimal 高精度 → float 精度可能丢失，但不会报错"""
        d = Decimal("123456789.987654321")
        result = json.dumps({"lp": d}, cls=DateDecimalToString)
        # float 会丢失精度，确保能正常序列化即可
        self.assertIn("123456789", result)

    def test_decimal_scientific_notation(self):
        """Decimal 科学记数法 → float"""
        d = Decimal("1.5E3")
        result = json.dumps({"s": d}, cls=DateDecimalToString)
        self.assertEqual(result, '{"s": 1500.0}')

    def test_decimal_from_float(self):
        """Decimal 从 float 创建 → 正常序列化"""
        d = Decimal(3.14)
        result = json.dumps({"f": d}, cls=DateDecimalToString)
        self.assertIn("3.14", result)

    def test_decimal_multiple(self):
        """多个 Decimal 各自独立序列化"""
        data = {
            "price": Decimal("1280.00"),
            "tax": Decimal("99.99"),
            "total": Decimal("1379.99"),
        }
        result = json.dumps(data, cls=DateDecimalToString)
        self.assertIn('"price": 1280.0', result)
        self.assertIn('"tax": 99.99', result)
        self.assertIn('"total": 1379.99', result)

    # ==================== 混合类型 ====================

    def test_mixed_list(self):
        """列表混合 datetime + date + Decimal"""
        data = [
            datetime(2026, 7, 7, 8, 0, 0),
            date(2026, 7, 8),
            Decimal("99.99"),
        ]
        result = json.dumps(data, cls=DateDecimalToString)
        self.assertEqual(
            result,
            '["2026-07-07 08:00:00", "2026-07-08", 99.99]'
        )

    def test_mixed_nested_dict(self):
        """嵌套字典含全部四种特殊类型 + 普通类型"""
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
        self.assertIn('"departure": "2026-07-07 08:30:00"', result)
        self.assertIn('"arrival": "2026-07-07 11:45:00"', result)
        self.assertIn('"price": 1280.0', result)
        self.assertIn('"company": "国航"', result)
        self.assertIn('"seats": 300', result)
        self.assertIn('"available": true', result)
        self.assertIn('"passenger": null', result)

    def test_deeply_nested(self):
        """深层嵌套：dict → list → dict → 特殊类型"""
        data = {
            "trips": [
                {
                    "date": date(2026, 7, 7),
                    "segments": [
                        {"depart": datetime(2026, 7, 7, 8, 0), "price": Decimal("500")},
                        {"depart": datetime(2026, 7, 7, 12, 0), "price": Decimal("300")},
                    ]
                }
            ]
        }
        result = json.dumps(data, cls=DateDecimalToString, ensure_ascii=False)
        self.assertIn('"date": "2026-07-07"', result)
        self.assertIn('"2026-07-07 08:00:00"', result)
        self.assertIn('"price": 500.0', result)

    def test_list_of_dicts(self):
        """字典列表，每个含特殊类型"""
        data = [
            {"time": datetime(2026, 7, 7, 10, 0), "day": date(2026, 7, 7), "cost": Decimal("50")},
            {"time": datetime(2026, 7, 8, 10, 0), "day": date(2026, 7, 8), "cost": Decimal("80")},
        ]
        result = json.dumps(data, cls=DateDecimalToString)
        self.assertIn('"2026-07-07 10:00:00"', result)
        self.assertIn('"2026-07-08 10:00:00"', result)

    def test_empty_collections_with_encoder(self):
        """空 dict / 空 list + encoder → 正常输出"""
        self.assertEqual(
            json.dumps({}, cls=DateDecimalToString), "{}"
        )
        self.assertEqual(
            json.dumps([], cls=DateDecimalToString), "[]"
        )

    def test_chinese_ensure_ascii_false(self):
        """中文字符 + ensure_ascii=False → 保持中文"""
        data = {"city": "北京", "time": datetime(2026, 7, 7, 8, 0)}
        result = json.dumps(data, cls=DateDecimalToString, ensure_ascii=False)
        self.assertIn("北京", result)

    def test_chinese_ensure_ascii_true(self):
        """中文字符 + ensure_ascii=True（默认）→ \\u 转义"""
        data = {"city": "北京", "time": datetime(2026, 7, 7, 8, 0)}
        result = json.dumps(data, cls=DateDecimalToString)
        self.assertNotIn("北京", result)
        self.assertIn("\\u", result)

    # ==================== 不支持类型 → TypeError ====================

    def test_unknown_object_raises_typeerror(self):
        """自定义类实例 → TypeError"""
        class Unknown:
            pass
        with self.assertRaises(TypeError):
            json.dumps({"obj": Unknown()}, cls=DateDecimalToString)

    def test_complex_number_raises_typeerror(self):
        """complex 复数 → TypeError"""
        with self.assertRaises(TypeError):
            json.dumps({"c": 3 + 4j}, cls=DateDecimalToString)

    def test_bytes_raises_typeerror(self):
        """bytes 字节串 → TypeError"""
        with self.assertRaises(TypeError):
            json.dumps({"b": b"hello"}, cls=DateDecimalToString)

    def test_set_raises_typeerror(self):
        """set 集合 → TypeError"""
        with self.assertRaises(TypeError):
            json.dumps({"s": {1, 2, 3}}, cls=DateDecimalToString)

    # ==================== 直接调用 default() ====================

    def test_default_datetime_direct(self):
        """直接调用 encoder.default(datetime)"""
        encoder = DateDecimalToString()
        dt = datetime(2026, 7, 7, 14, 30, 0)
        self.assertEqual(encoder.default(dt), "2026-07-07 14:30:00")

    def test_default_date_direct(self):
        """直接调用 encoder.default(date)"""
        encoder = DateDecimalToString()
        d = date(2026, 7, 7)
        self.assertEqual(encoder.default(d), "2026-07-07")

    def test_default_timedelta_direct(self):
        """直接调用 encoder.default(timedelta)"""
        encoder = DateDecimalToString()
        td = timedelta(hours=1, minutes=30)
        self.assertEqual(encoder.default(td), "1:30:00")

    def test_default_decimal_direct(self):
        """直接调用 encoder.default(Decimal)"""
        encoder = DateDecimalToString()
        d = Decimal("99.99")
        self.assertEqual(encoder.default(d), 99.99)

    def test_default_unknown_direct_raises(self):
        """直接调用 encoder.default(未知类型) → TypeError"""
        encoder = DateDecimalToString()
        with self.assertRaises(TypeError):
            encoder.default(object())

    # ==================== 普通类型兼容性 ====================

    def test_normal_types_roundtrip(self):
        """普通 JSON 类型序列化后反序列化一致"""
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

    def test_int_float_str_bool_none(self):
        """int / float / str / bool / None 全部正常"""
        data = {
            "int": 42,
            "float": 3.14,
            "str": "hello",
            "bool_t": True,
            "bool_f": False,
            "none": None,
        }
        result = json.dumps(data, cls=DateDecimalToString)
        parsed = json.loads(result)
        self.assertEqual(parsed, data)

    # ==================== 顶层直接是特殊类型 ====================

    def test_top_level_datetime(self):
        """顶层直接序列化 datetime（非容器包裹）"""
        dt = datetime(2026, 7, 7, 14, 30, 0)
        result = json.dumps(dt, cls=DateDecimalToString)
        self.assertEqual(result, '"2026-07-07 14:30:00"')

    def test_top_level_date(self):
        """顶层直接序列化 date"""
        d = date(2026, 7, 7)
        result = json.dumps(d, cls=DateDecimalToString)
        self.assertEqual(result, '"2026-07-07"')

    def test_top_level_timedelta(self):
        """顶层直接序列化 timedelta"""
        td = timedelta(hours=1)
        result = json.dumps(td, cls=DateDecimalToString)
        self.assertEqual(result, '"1:00:00"')

    def test_top_level_decimal(self):
        """顶层直接序列化 Decimal"""
        d = Decimal("99.99")
        result = json.dumps(d, cls=DateDecimalToString)
        self.assertEqual(result, "99.99")

    # ==================== 实例化 ====================

    def test_encoder_instantiation(self):
        """DateDecimalToString 可正常实例化"""
        encoder = DateDecimalToString()
        self.assertIsInstance(encoder, DateDecimalToString)

    def test_encoder_is_subclass_of_json_encoder(self):
        """DateDecimalToString 是 json.JSONEncoder 的子类"""
        self.assertTrue(issubclass(DateDecimalToString, json.JSONEncoder))


if __name__ == "__main__":
    unittest.main()
