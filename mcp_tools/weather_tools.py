"""天气查询工具函数 —— 纯业务逻辑，无MCP依赖
包含：
WeatherCollector（数据采集/入库）
query_weather（MySQL历史查询）
query_weather_now（实时查询）
"""
"""
天气查询工具函数 —— 纯业务逻辑，无MCP依赖

═══════════════════════════════════════════════════════════════════════════
                           WeatherCollector 数据采集流程
═══════════════════════════════════════════════════════════════════════════
  [__main__ 入口]
       ↓
  WeatherCollector()                      ← 读 CONFIG，建 pymysql 连接
       ├──► _create_db()                  ← CREATE DATABASE IF NOT EXISTS
       ├──► _create_table()               ← CREATE TABLE IF NOT EXISTS
       ↓
  run_once(force_update=True)             ← 首次强制全量采集
       ├──► for city in CITY_LOC_DICT ←────────┐──────────────────────┐
       │      ├─ loc_id is None? ──Yes──► skip │                      │
       │      ↓                                │                      │
       │      _get_last_update_time(city)      │                      │
       │      ↓                                │                      │
       │      _need_refresh()? ──No────────────┘                      │
       │      │  ┌───────────────────────┐                            │
       │      │  │ _need_refresh 判断逻辑：                            │
       │      │  │   force=True ──────► True                          │
       │      │  │   last_dt=None ────► True                          │
       │      │  │   间隔 ≥ 1440分钟 ──► True                          │
       │      │  │   否则就 ───────────► False                         │
       │      │  └───────────────────────┘                            │
       │      ↓                                                       │
       │      get_weather_data(loc_id)  ← HTTP GET和风天气15天天气预报  │
       │      ├─ API 失败？ ──► skip                                   │
       │      ↓                                                       │
       │      save_weather(city, ret_dict)                            │
       │      ├──► for daily in 15days ──┐                            │
       │      │        ↓                 │                            │
       │      │        INSERT INTO       │                            │
       │      │        ON DUPLICATE      │                            │
       │      │        KEY UPDATE        │                            │
       │      │        └─────────────────┘                            │                           
       │      └──► 下一城市 ───────────────────────────────────────────┘
       ↓
  start_scheduler()
       ├─ schedule.every(1440分钟).do(run_once)
       └─ while True:
               schedule.run_pending()  ← 心跳检测
               sleep(300秒)

═══════════════════════════════════════════════════════════════════════════
                         MCP 工具函数 (供 mcp_server 调用)
═══════════════════════════════════════════════════════════════════════════

  query_weather(city, start_date, end_date)
       │
       ▼
  MySQLManager.fetch_all()
  SELECT FROM weather_data
  WHERE city=%s AND fx_date BETWEEN %s AND %s
       │
       ├─ rows ──► json.dumps({status:"success", data:rows})
       └─ 空   ──► json.dumps({status:"no_data"})

  ───────────────────────────────────────

  query_weather_now(city)
       │
       ▼
  WeatherCollector()
       │
       ├─ city 在 CITY_LOC_DICT?
       │    ├─ Yes ──► loc_id
       │    └─ No  ──► get_city_location_id(city) ← 动态查API
       │                ├─ 成功 ──► loc_id
       │                └─ 失败 ──► return error
       │
       ▼
  collector.get_weather_now(loc_id)   ← HTTP GET 实时天气
       │
       ├─ 成功 ──► json.dumps({status:"success", data:...})
       └─ 失败 ──► json.dumps({status:"error"})

═══════════════════════════════════════════════════════════════════════════
                               数据流总结
═══════════════════════════════════════════════════════════════════════════

  和风天气 API ──► WeatherCollector ──► MySQL (weather_data)
       (外部)         (定时采集)            (持久化)

  MCP Client ──► mcp_server ──► query_weather() ──► MySQL
                            ──► query_weather_now() ──► 和风API (实时)
"""

"""
整篇代码要现实:
1. xxxx
2. xxxx
3. xxxx

具体：
1.1. xxxx
1.2. xxxx


"""


import time
import json
import pytz
import pymysql
import requests
import schedule
from datetime import date
from datetime import datetime

from utils import CONFIG
from utils import logger
from utils import MySQLManager
from utils import DateDecimalToString


# ============================================================
# WeatherCollector —— 和风天气数据采集 & 实时查询
# ============================================================

class WeatherCollector:
    def __init__(self):
        self.TZ = pytz.timezone(CONFIG.QW_TZ) # 时区
        self.REQUEST_TIMEOUT = 30 # 请求超时 秒
        self.SCHEDULER_CHECK_SECONDS = 300 # 调度检查间隔，秒
        self.FORECAST_DAYS = 15 # 预报天数
        # 预报天数，支持3 7 10 15 30天

        # 定时任务的时间间隔，即获取天气数据间隔，分钟
        # self.UPDATE_INTERVAL_MINUTE = 60 # 每 N分钟执行一次
        self.UPDATE_INTERVAL_MINUTE = 1440  # 每一天执行一次

        # 和风天气 密钥
        self.QW_API_KEY = CONFIG.QW_API_KEY
        # 和风天气 API Host，从控制台-设置查看
        self.QW_HOST = CONFIG.QW_API_HOST
        # 和风天气 天气预报接口url
        self.QW_FORECAST_URL = (f"https://{self.QW_HOST}"
                                f"/v7/weather/"
                                f"{self.FORECAST_DAYS}d")
        # 和风天气 实时天气接口url
        self.QW_NOW_URL = (f"https://{self.QW_HOST}"
                           f"/v7/weather/now")
        # 和风天气 获取城市编码接口url
        self.QW_GEO_URL = (f"https://{self.QW_HOST}"
                           f"/geo/v2/city/lookup")

        # 城市-编码 映射字典【城市编码几乎不会变】
        self.CITY_LOC_DICT = {
            '北京': '101010100',
            '上海': '101020100',
            '深圳': '101280601',
            '杭州': '101210101',
            '成都': '101270101',
            '郑州': '101180101'
        }

        # MySQL连接配置
        self.MYSQL_CFG = {
            "host": CONFIG.DB_MYSQL_HOST,
            "port": CONFIG.DB_MYSQL_PORT,
            "user": CONFIG.DB_MYSQL_USER,
            "password": CONFIG.DB_MYSQL_PASSWORD,
            "charset": CONFIG.DB_MYSQL_CHARSET,
            "autocommit": True # 自动提交
        }
        # mysql连接
        self.conn = pymysql.connect(**self.MYSQL_CFG)
        self.cursor = self.conn.cursor() # 游标
        self._create_db() # 不存在就建库，切换库
        self._create_table() # 不存在就建表

    # ========Geo接口：动态获取城市location_id =======
    def get_city_location_id(self, city_name):
        headers = {"X-QW-Api-Key": self.QW_API_KEY}
        params = {"location": city_name}
        try: # 发送get请求
            # API Document :
            # dev.qweather.com/docs/api/geoapi/city-lookup/
            resp = requests.get(
                self.QW_GEO_URL,
                headers=headers,
                params=params,
                timeout=self.REQUEST_TIMEOUT
            )
            ret_dict = resp.json()
            if resp.status_code == 200: # 请求成功
                city_location_id = ret_dict["location"][0]["id"]
                logger.info(f'{city_name}的location_id➡️ ：'
                            f'{city_location_id}')
                return city_location_id # 请求成功
            logger.error(f"[获取 {city_name} location id失败] : "
                         f"{ret_dict}")
            return None # 请求失败
        except Exception as e:
            logger.exception(f"{city_name}获取locationid失败{e}")
            return None

    # ========= 数据库私有工具方法 =========
    def _create_db(self):
        """初始化数据库，不存在则创建"""
        create_sql = (
            "CREATE DATABASE IF not EXISTS voyage "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        self.cursor.execute(create_sql)
        self.cursor.execute('USE voyage')
        logger.info("数据库初始化完成（已存在则跳过）")

    def _create_table(self):
        """初始化天气数据表，不存在则创建"""
        create_sql = """
        CREATE TABLE IF NOT EXISTS weather_data (
            id INT AUTO_INCREMENT PRIMARY KEY,
            city VARCHAR(50) NOT NULL COMMENT '城市名称',
            fx_date DATE NOT NULL COMMENT '预报日期',
            sunrise TIME COMMENT '日出时间',
            sunset TIME COMMENT '日落时间',
            moonrise TIME COMMENT '月升时间',
            moonset TIME COMMENT '月落时间',
            moon_phase VARCHAR(20) COMMENT '月相名称',
            moon_phase_icon VARCHAR(10) COMMENT '月相图标代码',
            temp_max INT COMMENT '最高温度',
            temp_min INT COMMENT '最低温度',
            icon_day VARCHAR(10) COMMENT '白天天气图标代码',
            text_day VARCHAR(20) COMMENT '白天天气描述',
            icon_night VARCHAR(10) COMMENT '夜间天气图标代码',
            text_night VARCHAR(20) COMMENT '夜间天气描述',
            wind360_day INT COMMENT '白天风向360角度',
            wind_dir_day VARCHAR(20) COMMENT '白天风向',
            wind_scale_day VARCHAR(10) COMMENT '白天风力等级',
            wind_speed_day INT COMMENT '白天风速 (km/h)',
            wind360_night INT COMMENT '夜间风向360角度',
            wind_dir_night VARCHAR(20) COMMENT '夜间风向',
            wind_scale_night VARCHAR(10) COMMENT '夜间风力等级',
            wind_speed_night INT COMMENT '夜间风速 (km/h)',
            precip DECIMAL(5,1) COMMENT '降水量 (mm)',
            uv_index INT COMMENT '紫外线指数',
            humidity INT COMMENT '相对湿度 (%)',
            pressure INT COMMENT '大气压强 (hPa)',
            vis INT COMMENT '能见度 (km)',
            cloud INT COMMENT '云量 (%)',
            update_time DATETIME COMMENT '数据更新时间',
            UNIQUE KEY unique_city_date (city, fx_date)
        ) 
        ENGINE=InnoDB 
        DEFAULT CHARSET=utf8mb4 
        COLLATE=utf8mb4_unicode_ci 
        COMMENT='天气数据表';
        """
        self.cursor.execute(create_sql)
        logger.info("数据表初始化完成（已存在则跳过）")

    def _ensure_connection(self):
        """确保连接存活，否则重新连接"""
        try:
            self.conn.ping(reconnect=False)
        except Exception:
            logger.warn("MySQL 连接已断开，正在重连...")
            self.conn = pymysql.connect(**self.MYSQL_CFG)
            self.cursor = self.conn.cursor()

    def _get_last_update_time(self, city_name):
        """查询单个城市上次更新时间"""
        self._ensure_connection() # 确保连接
        sql = """
        SELECT MAX(update_time) 
        FROM weather_data 
        WHERE city = %s
        """
        self.cursor.execute(sql, (city_name,))
        res = self.cursor.fetchone()
        ret = res[0] if res and res[0] else None
        ''' fetchone() 两种返回：
        1. 表里有数据：返回元组 (2026-06-29 10:20:00,)
        2. 表里该城市无任何记录：返回 None
        '''
        return ret

    def _need_refresh(self, last_dt, force=False):
        """判断城市是否需要重新拉取天气，返回 True/False"""
        if force: # 如果强制更新，直接返回需要更新
            return True
        # 数据库没有这个城市的历史数据，必须更新
        # last_dt 最新时间 _get_last_update_time函数获取
        if last_dt is None:
            return True
        # 获取当前上海时区的时间
        now_time = datetime.now(tz=self.TZ)
        # 把数据库拿出来的旧时间也改成上海时区，避免时区错乱
        last_update_time = last_dt.replace(tzinfo=self.TZ)

        # 计算 现在距离上次更新 过了多少分钟
        time_gap_seconds = (
                now_time - last_update_time
        ).total_seconds()
        time_gap_minutes = time_gap_seconds / 60

        # 如果间隔 >= 配置的时间，就需要更新；否则不用
        if time_gap_minutes >= self.UPDATE_INTERVAL_MINUTE:
            return True
        else:
            return False

    # ======= 和风天气接口：=======
    def get_weather_now(self, location_id):
        '''获取指定城市location_id的实时天气预报
        本方法由 mcp server直接调用'''
        headers = {
            "X-QW-Api-Key": self.QW_API_KEY
        }
        url = f"{self.QW_NOW_URL}?location={location_id}"
        try:
            resp = requests.get(
                url,
                headers=headers,
                timeout=self.REQUEST_TIMEOUT
            )
            if resp.status_code == 200:
                logger.info(f'获取成功➡️ ：{resp.json()}')
                # 返回字典，requests包自带gzip解压
                return resp.json()
            else:
                logger.error(f'请求失败➡️ ：{resp.json()}')
                return None
        except Exception as e:
            logger.exception(f"[获取天气预报失败]: {e}")
            return None

    def get_weather_data(self, location_id):
        '''按FORECAST_DAYS天数，获取指定城市location_id的天气预报数据'''
        headers = {
            "X-QW-Api-Key": self.QW_API_KEY,
            "Accept-Encoding": "gzip"
        }
        url = f"{self.QW_FORECAST_URL}?location={location_id}"
        try:
            resp = requests.get(
                url,
                headers=headers,
                timeout=self.REQUEST_TIMEOUT
            )
            if resp.status_code == 200:
                logger.info(f'获取成功➡️ ：{resp.json()}')
                # 返回字典，requests包自带gzip解压
                return resp.json()
            else:
                logger.error(f'请求失败➡️ ：{resp.json()}')
                return None
        except Exception as e:
            logger.exception(f"[获取天气预报失败]: {e}")
            return None

    # ========= 数据入库 ==========
    def save_weather(self, city, ret_dict):
        '''数据入库'''
        # 获取更新时间
        update_dt = datetime.fromisoformat(
            ret_dict.get("updateTime")
        ).replace(tzinfo=self.TZ)

        insert_sql = """
        INSERT INTO weather_data (
            city, fx_date, sunrise, sunset, moonrise, 
            moonset, moon_phase, moon_phase_icon, 
            temp_max, temp_min, icon_day, text_day, 
            icon_night, text_night, wind360_day, 
            wind_dir_day, wind_scale_day, wind_speed_day,
            wind360_night, wind_dir_night, wind_scale_night,
            wind_speed_night, precip, uv_index, humidity, 
            pressure, vis, cloud, update_time
        ) 
        VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 
            %s, %s, %s, %s, %s, %s, %s
        )
        ON DUPLICATE KEY UPDATE
            sunrise = VALUES(sunrise), 
            sunset = VALUES(sunset), 
            moonrise = VALUES(moonrise),
            moonset = VALUES(moonset), 
            moon_phase = VALUES(moon_phase), 
            moon_phase_icon = VALUES(moon_phase_icon),
            temp_max = VALUES(temp_max), 
            temp_min = VALUES(temp_min), 
            icon_day = VALUES(icon_day),
            text_day = VALUES(text_day), 
            icon_night = VALUES(icon_night), 
            text_night = VALUES(text_night),
            wind360_day = VALUES(wind360_day), 
            wind_dir_day = VALUES(wind_dir_day), 
            wind_scale_day = VALUES(wind_scale_day),
            wind_speed_day = VALUES(wind_speed_day), 
            wind360_night = VALUES(wind360_night),
            wind_dir_night = VALUES(wind_dir_night), 
            wind_scale_night = VALUES(wind_scale_night),
            wind_speed_night = VALUES(wind_speed_night), 
            precip = VALUES(precip), 
            uv_index = VALUES(uv_index),
            humidity = VALUES(humidity), 
            pressure = VALUES(pressure), 
            vis = VALUES(vis),
            cloud = VALUES(cloud), 
            update_time = VALUES(update_time)
        """
        '''重复日期自动全部更新为最新天气数据
        1. 建表时有唯一索引 
            UNIQUE KEY unique_city_date (city, fx_date)
            表示 同一个城市同一天只能存一条
        2. 插入时如果重复，就执行 
            ON DUPLICATE KEY UPDATE 字段 = VALUES(字段)：
            用本次新数据覆盖数据库原有该行对应字段
            比如 update_time = VALUES(update_time) 就表示
                新的update_time覆盖旧的update_time
        '''

        # 获取所有天气数据列表
        batch_count = 0
        # 遍历每天的天气数据
        for daily in ret_dict.get("daily", []):
            # 取出当天的日期，转为datetime.date对象
            fx_date = date.fromisoformat(daily["fxDate"])
            # 数据 按表字段顺序
            row = (
                city,
                fx_date,
                daily.get("sunrise"),
                daily.get("sunset"),
                daily.get("moonrise"),
                daily.get("moonset"),
                daily.get("moonPhase"),
                daily.get("moonPhaseIcon"),
                daily.get("tempMax"),
                daily.get("tempMin"),
                daily.get("iconDay"),
                daily.get("textDay"),
                daily.get("iconNight"),
                daily.get("textNight"),
                daily.get("wind360Day"),
                daily.get("windDirDay"),
                daily.get("windScaleDay"),
                daily.get("windSpeedDay"),
                daily.get("wind360Night"),
                daily.get("windDirNight"),
                daily.get("windScaleNight"),
                daily.get("windSpeedNight"),
                daily.get("precip"),
                daily.get("uvIndex"),
                daily.get("humidity"),
                daily.get("pressure"),
                daily.get("vis"),
                daily.get("cloud"),
                update_dt
            )
            self._ensure_connection() # 确保连接
            # 参数化执行SQL
            self.cursor.execute(insert_sql, row)
            batch_count += 1 # 计数+1
        logger.info(f"[入库完成]{city}共{batch_count}天的天气预报")
        return True

    # ======= 一轮全量采集主逻辑 =======
    def run_once(self, force_update=False):
        logger.info(f"\n执行一轮天气采集，强制更新={force_update}")
        try:
            for city_name, loc_id in self.CITY_LOC_DICT.items():
                try:
                    # 城市编码，是None就跳过，说明获取失败
                    if loc_id is None:
                        logger.warn(f"跳过{city_name}："
                                    f"无法获取location编码")
                        continue

                    # 获取最后更新时间
                    last_dt = self._get_last_update_time(
                        city_name
                    )

                    # 判断是否需要跳过，则跳过
                    if not self._need_refresh(
                            last_dt, force_update):
                        logger.info(f"跳过更新{city_name}")
                        continue

                    # 获取天气数据
                    logger.info(f"\n从和风天气获取{city_name}天气")
                    ret_dict = self.get_weather_data(loc_id)
                    time.sleep(1)
                    if not ret_dict:
                        logger.warn(f"跳过入库{city_name}，"
                                    f"天气获取失败")
                        continue

                    # 保存入库
                    self.save_weather(city_name, ret_dict)

                except Exception as e:
                    logger.exception(f"{city_name}获取异常: {e}")

            logger.info("\n本轮天气数据更新执行完毕")
        except Exception as e:
            logger.exception(f"采集全局致命异常: {e}")

    def __del__(self): # 关闭连接 静默处理
        try:
            self.cursor.close()
            self.conn.close()
        except:
            pass

    # ====== 定时任务入口 ======
    def start_scheduler(self):
        # 每 UPDATE_INTERVAL_MINUTE 分钟执行一次 run_once()
        schedule.every(
            self.UPDATE_INTERVAL_MINUTE
        ).minutes.do(self.run_once)

        logger.info(f"定时采集已启动 ➡️ ："
                    f"每{self.UPDATE_INTERVAL_MINUTE}分钟"
                    f"执行一轮")
        while True:
            # 定时任务心跳检测：时间到了或过了定时任务才会执行
            # 时间到了（过了）没？该谁干活了？（干活！）"
            schedule.run_pending()
            # 必须sleep，否则心跳检测会不停地运行，让CPU占用过高
            time.sleep(self.SCHEDULER_CHECK_SECONDS)


# ============================================================
# MCP 工具函数 —— 供 mcp_server 层注册为 MCP tool
# ============================================================

# 天气查询专用数据库实例
_db = MySQLManager()


def query_weather(city: str,
                  start_date: str,
                  end_date: str) -> str:
    """从 weather_data 表查询指定城市、日期范围的天气"""
    logger.info("天气查询: city=%s, %s ~ %s",
                city, start_date, end_date)
    try:
        sql = """
        SELECT city, fx_date, temp_max, temp_min, text_day, text_night,
        humidity, wind_dir_day, wind_scale_day, wind_speed_day,
        sunrise, sunset, precip, uv_index, pressure, vis, cloud
        FROM weather_data
        WHERE city = %s AND fx_date BETWEEN %s AND %s
        ORDER BY fx_date
        """
        # 参数化sql查询(防sql注入)
        rows = _db.fetch_all(
            sql,
            params=(city, start_date, end_date)
        )

        if rows: # 返回json字符串
            return json.dumps(
                {"status": "success", "data": rows},
                cls=DateDecimalToString, # 自定义json解析器
                ensure_ascii=False
            )
        return json.dumps(
            {
                "status": "no_data",
                "message": "未找到天气数据，请确认城市和日期。"
            },
            ensure_ascii=False
        )
    except Exception as e:
        logger.error("天气查询异常: %s", e)
        return json.dumps(
            {"status": "error", "message": str(e)},
            ensure_ascii=False
        )


# 模块级懒加载单例：WeatherCollector 只创建一次（建连+DDL 只执行一次）
# 与 ticket_tools/trip_tools 的模块级 _db 保持一致的设计模式
_weather_collector = None

def _get_weather_collector():
    """懒初始化：首次调用时创建 WeatherCollector，后续复用"""
    global _weather_collector
    if _weather_collector is None:
        _weather_collector = WeatherCollector()
    return _weather_collector


def query_weather_now(city: str) -> str:
    """调用 WeatherCollector.get_weather_now() 获取实时天气"""
    logger.info("实时天气查询: city=%s", city)
    collector = _get_weather_collector()  # 复用全局单例，不重复建连
    try:
        loc_id = collector.CITY_LOC_DICT.get(city)
        if loc_id is None:
            # city不在CITY_LOC_DICT→调get_city_location_id动态获取
            loc_id = collector.get_city_location_id(city)
            if loc_id is None:
                # 还是 None 就返回不支持该城市天气查询
                return json.dumps(
                    {"status": "error", "message": f"不支持的城市: {city}，支持: {list(collector.CITY_LOC_DICT.keys())}"},
                    ensure_ascii=False
                )
        # 获取实时天气
        result = collector.get_weather_now(loc_id)
        if result is None:
            return json.dumps(
                {"status": "error", "message": "和风天气API请求失败"},
                ensure_ascii=False
            )
        return json.dumps(
            {"status": "success", "data": result},
            ensure_ascii=False)
    except Exception as e:
        logger.exception("实时天气查询mcp服务异常")
        return json.dumps(
            {"status": "error", "message": str(e)},
            ensure_ascii=False
        )


# ============================================================
# 独立运行入口 —— 定时采集天气数据
# ============================================================

if __name__ == "__main__":

    collector = WeatherCollector()

    # 程序启动先强制执行一轮
    logger.info("➡️ 程序启动，执行首次全量采集 ")
    collector.run_once(force_update=True)
    # 启动定时任务
    # TODO 定时任务一旦启动，就无法结束，需要手动结束
    collector.start_scheduler()

    '''docker镜像直接规定python命令启动
    CMD ["python", "-m", "mcp_tools.weather_tools"]
    '''
