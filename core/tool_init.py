"""
工具注册初始化 —— 将现有工具函数注册到 ToolRegistry

迭代改进新增：
- 通过 FunctionTool 适配器将现有工具函数包装为 ToolBase 子类
- 启动时自动注册所有启用的工具到 Registry
- 配合 tool_config.yaml 控制工具开关

使用示例：
    from core.tool_init import init_tools
    init_tools()  # 启动时调用一次
"""
from core.tool_base import ToolBase
from core.tool_registry import TOOL_REGISTRY
from core.tool_config import TOOL_CONFIG
from utils import logger


class FunctionTool(ToolBase):
    """函数适配器 —— 将普通函数包装为 ToolBase 子类
    
    用于将现有的工具函数（如 ticket_tools.query_flight）
    适配到 ToolBase 接口，注册到 ToolRegistry
    
    使用示例：
        tool = FunctionTool(
            name="query_flight",
            description="查询机票信息",
            domain="transport",
            func=query_flight,
            parameters={...}
        )
    """

    def __init__(self, name: str, description: str, domain: str,
                 func, parameters: dict = None):
        self._name = name  # 'query_flight'
        self._description = description
        self._domain = domain
        self._func = func  # query_flight
        self._parameters = parameters or {
            "type": "object",
            "properties": {},
        }

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return self._description

    @property
    def domain(self) -> str:
        return self._domain

    @property
    def parameters(self) -> dict:
        return self._parameters

    @property
    def enabled(self) -> bool:
        """从 tool_config 读取启用状态"""
        return TOOL_CONFIG.is_enabled(self._name)

    async def execute(self, **kwargs):
        """调用原始函数（支持同步和异步函数）"""
        import asyncio
        # 问 Python 一句："self._func 这个函数是用 async def 定义的吗？"
        # 是 → 返回 True，不是 → 返回 False
        if asyncio.iscoroutinefunction(self._func):
            # 异步函数直接执行
            return await self._func(**kwargs)
        else:
            # 同步函数丢线程池
            loop = asyncio.get_event_loop() # 获取当前的异步（协程）事件循环对象
            return await loop.run_in_executor(None, lambda: self._func(**kwargs)) # todo 将同步任务交给一个线程去执行，executor

"""
注册的tools有这些:
- 票务：query_train、query_concert、order_flight、order_train、order_concert
- 租车/旅游/保险：query_car_rental、order_car_rental、query_tour_group、order_tour_group、query_insurance、order_insurance
- 天气：query_weather、query_weather_now
- 飞常准 VariFlight：variflight_search、variflight_price、variflight_route、variflight_airport、variflight_status
- 博查搜索：bocha_search
- 高德地图：amap_nearby_search、amap_restaurant、amap_attraction、amap_hotel、amap_gas_station、amap_hospital、amap_parking、amap_transit
"""
def init_tools():
    """初始化：将所有现有工具注册到 Registry
    
    启动时调用一次，按 config.yaml 中的 tools 配置过滤启用的工具

    domain 业务域：
        transport 出行交通
        info_service 信息服务
        local_life 本地生活
    """
    # ── 出行交通类：票务工具 ──
    try:
        from mcp_tools.ticket_tools import (
            query_train, query_concert,
            order_flight, order_train, order_concert,
        )
        _register_if_enabled("query_train", "查询火车票信息", "transport",
                             query_train,
                             {"type": "object", "properties": {
                                 "departure_city": {"type": "string"},
                                 "arrival_city": {"type": "string"},
                                 "date": {"type": "string"},
                                 "seat_type": {"type": "string"},
                             }})
        _register_if_enabled("query_concert", "查询演唱会票信息", "transport",
                             query_concert)
        _register_if_enabled("order_flight", "预定机票", "transport", order_flight)
        _register_if_enabled("order_train", "预定火车票", "transport", order_train)
        _register_if_enabled("order_concert", "预定演唱会票", "transport", order_concert)
    except Exception as e:
        logger.warning(f"票务工具导入失败: {e}")

    # ── 出行交通类：租车工具 ──
    try:
        from mcp_tools.trip_tools import (
            query_car_rental, query_tour_group, query_insurance,
            order_car_rental, order_tour_group, order_insurance,
        )
        _register_if_enabled("query_car_rental", "查询租车信息", "transport",
                             query_car_rental)
        _register_if_enabled("order_car_rental", "预定租车", "transport",
                             order_car_rental)
        # ── 本地生活类：旅游团 ──
        _register_if_enabled("query_tour_group", "查询旅游团（语义搜索）", "local_life",
                             query_tour_group)
        _register_if_enabled("order_tour_group", "报名旅游团", "local_life",
                             order_tour_group)
        # ── 信息服务类：保险 ──
        _register_if_enabled("query_insurance", "查询旅行保险", "info_service",
                             query_insurance)
        _register_if_enabled("order_insurance", "购买旅行保险", "info_service",
                             order_insurance)
    except Exception as e:
        logger.warning(f"行程工具导入失败: {e}")

    # ── 信息服务类：天气工具 ──
    try:
        from mcp_tools.weather_tools import query_weather, query_weather_now
        _register_if_enabled("query_weather", "查询天气预报数据", "info_service",
                             query_weather)
        _register_if_enabled("query_weather_now", "查询实时天气", "info_service",
                             query_weather_now)
    except Exception as e:
        logger.warning(f"天气工具导入失败: {e}")

    # ── 出行交通类：VariFlight 航空数据（新增）──
    try:
        from mcp_tools.variflight_tools import (
            search_flights, get_flight_price, search_flight_itineraries,
            get_flight_comfort, search_flights_transfer,
        )
        _register_if_enabled("variflight_search", "搜索航班（飞常准）", "transport",
                             search_flights)
        _register_if_enabled("variflight_price", "查询机票价格（飞常准）", "transport",
                             get_flight_price)
        _register_if_enabled("variflight_route", "搜索航班行程含中转（飞常准）", "transport",
                             search_flight_itineraries)
        _register_if_enabled("variflight_airport", "查询航班舒适度（飞常准）", "transport",
                             get_flight_comfort)
        _register_if_enabled("variflight_status", "查询航班中转信息（飞常准）", "transport",
                             search_flights_transfer)
    except Exception as e:
        logger.warning(f"VariFlight 工具导入失败: {e}")

    # ── 信息服务类：Bocha 搜索（新增）──
    try:
        from mcp_tools.bocha_tools import search_travel_guides
        _register_if_enabled("bocha_search", "搜索旅行攻略和目的地信息（博查搜索）", "info_service",
                             search_travel_guides)
    except Exception as e:
        logger.warning(f"Bocha 搜索工具导入失败: {e}")

    # ── 本地生活类：高德地图（新增）──
    try:
        from mcp_tools.amap_tools import (
            geocode, regeocode, search_poi, search_around,
            direction_driving, direction_transit,
            direction_walking, direction_bicycling,
        )
        _register_if_enabled("amap_nearby_search", "周边POI搜索（高德）", "local_life",
                             search_around)
        _register_if_enabled("amap_restaurant", "美食搜索（高德POI）", "local_life",
                             search_poi)
        _register_if_enabled("amap_attraction", "景点搜索（高德POI）", "local_life",
                             search_poi)
        _register_if_enabled("amap_hotel", "酒店搜索（高德POI）", "local_life",
                             search_poi)
        _register_if_enabled("amap_gas_station", "加油站搜索（高德POI）", "local_life",
                             search_poi)
        _register_if_enabled("amap_hospital", "医院搜索（高德POI）", "local_life",
                             search_poi)
        _register_if_enabled("amap_parking", "停车场搜索（高德POI）", "local_life",
                             search_poi)
        _register_if_enabled("amap_transit", "公交路径规划（高德）", "local_life",
                             direction_transit)
    except Exception as e:
        logger.warning(f"高德工具导入失败: {e}")

    logger.info(f"工具注册完成: {TOOL_REGISTRY}")


def _register_if_enabled(name: str, description: str, domain: str,
                         func, parameters: dict = None):
    """如果工具在配置中启用，则注册到 Registry"""
    if not TOOL_CONFIG.is_enabled(name):
        logger.info(f"工具 {name} 已禁用，跳过注册")
        return
    tool = FunctionTool(
        name=name,
        description=description,
        domain=domain,
        func=func,
        parameters=parameters,
    )
    TOOL_REGISTRY.register(tool)
