
import json
from datetime import datetime, date, timedelta
from decimal import Decimal

class DateDecimalToString(json.JSONEncoder):
    """自定义JSON编码器
    将MySQL查询出的时间、Decimal类型转为字符串
    """
    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.strftime('%Y-%m-%d %H:%M:%S')
        elif isinstance(obj, date):
            return obj.strftime('%Y-%m-%d')
        elif isinstance(obj, timedelta):
            return str(obj)
        elif isinstance(obj, Decimal):
            return float(obj)
        # 其他无法识别的类型，执行父类default方法→会抛出异常
        # 所有没自定义处理的类型，直接报错，提示该对象无法转JSON字符串
        return super().default(obj)


if __name__ == '__main__':
    import json
    # from utils.json_encoder import DateDecimalToString

    data = {
        "create_time": datetime.now(),
        "price": Decimal("99.99")
    }

    # 不用自定义编码器会报错，用了就正常
    json_str = json.dumps(
        data,
        # 自定义json序列化编码器类，默认使用父类的json.JSONEncoder功能
        cls=DateDecimalToString,
        ensure_ascii=False  # 禁止 asc ii 编码
    )
    print(json_str)
