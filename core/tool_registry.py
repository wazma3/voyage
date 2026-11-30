"""
工具注册中心 —— 管理所有 MCP 工具的注册、发现、健康检查

迭代改进新增：
- Agent 通过 Registry 查找可用工具，不直接依赖具体工具实现
- 支持按业务域分组发现工具（transport/accommodation/info_service/local_life）
- 支持工具启用/禁用（配合 tool_config.py）
- 新增工具只需：写实现类 → register() → 配置文件打开开关

使用示例：
    registry = ToolRegistry()
    
    # 注册工具
    registry.register(QueryFlightTool())
    registry.register(QueryWeatherTool())
    
    # 发现工具
    all_tools = registry.discover()              # 所有启用的工具
    transport_tools = registry.discover("transport")  # 出行交通类工具
    flight_tool = registry.get("query_flight")    # 按名称获取
    
    # 健康检查
    health = registry.health_check()
"""
from typing import Optional
from utils import logger

# todo 用来注册对应的工具也就是mcp工具，比如说查询火车票，演唱会等等
#  tool_base.py 中定义了 ToolBase 类，所有工具都继承自 ToolBase
#   这里面主要有工具的注册，注销，发现，健康检查等功能
class ToolRegistry:
    """工具注册中心 —— 单例模式
    
    管理所有 MCP 工具的生命周期：注册、注销、发现、健康检查
    """

    def __init__(self):
        # _tools: {tool_name: tool_instance}
        self._tools: dict[str, "ToolBase"] = {}
        # from tool_base import ToolBase
        # self._tools: dict[str, ToolBase] = {}

    def register(self, tool) -> None:
        """注册一个工具
        
        参数:
            tool: ToolBase 子类实例
        
        异常:
            ValueError: 工具名称重复
        """
        if tool.name in self._tools:
            raise ValueError(f"工具名称重复: {tool.name}")
        if not tool.enabled:
            logger.info(f"工具 {tool.name} 已禁用，跳过注册")
            return
        self._tools[tool.name] = tool
        logger.info(f"工具注册成功: {tool.name} (domain={tool.domain})")

    def unregister(self, tool_name: str) -> None:
        """注销一个工具
        
        参数:
            tool_name: 工具名称
        """
        if tool_name in self._tools:
            removed = self._tools.pop(tool_name)
            logger.info(f"工具注销成功: {tool_name}")
        else:
            logger.warning(f"工具不存在，无法注销: {tool_name}")

    def get(self, tool_name: str) -> Optional[object]:
        """按名称获取工具实例
        
        参数:
            tool_name: 工具名称
        
        返回:
            ToolBase 实例，不存在则返回 None
        """
        return self._tools.get(tool_name)

    def discover(self, domain: str = None) -> list:
        """发现可用工具
        
        参数:
            domain: 业务域过滤（可选）
                    "transport" / "accommodation" / "info_service" / "local_life"
                    不传则返回所有启用的工具
        
        返回:
            list[ToolBase]: 符合条件的工具列表
        """
        if domain:
            return [t for t in self._tools.values() if t.domain == domain]
        return list(self._tools.values())

    def list_names(self, domain: str = None) -> list[str]:
        """列出工具名称
        
        参数:
            domain: 业务域过滤（可选）
        
        返回:
            list[str]: 工具名称列表
        """
        tools = self.discover(domain)
        return [t.name for t in tools]

    def health_check(self) -> dict:
        """健康检查 —— 返回所有工具的注册状态
        
        返回:
            dict: {tool_name: {"domain": ..., "enabled": ..., "status": "registered"}}
        """
        result = {}
        for name, tool in self._tools.items():
            result[name] = {
                "domain": tool.domain,
                "enabled": tool.enabled,
                "status": "registered",
            }
        return result

    @property
    def count(self) -> int:
        """已注册工具数量"""
        return len(self._tools)

    def clear(self) -> None:
        """清空所有注册（主要用于测试）"""
        self._tools.clear()
        logger.info("工具注册中心已清空")

    def __repr__(self) -> str:
        domains = {}
        for t in self._tools.values():
            domains[t.domain] = domains.get(t.domain, 0) + 1
        domain_str = ", ".join(f"{k}={v}" for k, v in sorted(domains.items()))
        # 显示工具数量 <ToolRegistry: 12 tools (xxx=2, xxx=2, xxx=4, xxx=4)>
        return f"<ToolRegistry: {self.count} tools ({domain_str})>"


# 全局单例
TOOL_REGISTRY = ToolRegistry()
