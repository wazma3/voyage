"""
工具基类 —— 所有 MCP 工具的抽象父类

迭代改进新增：
- 定义统一的工具接口规范（name/description/parameters/execute）
- 所有业务域工具（出行交通/住宿/信息服务/本地生活）继承此基类
- 提供标准化的错误处理和日志
- 配合 ToolRegistry 实现可插拔架构
"""
from abc import ABC, abstractmethod
from typing import Any
from utils import logger


class ToolBase(ABC):
    """工具基类 —— 所有 MCP 工具的抽象父类
    
    子类必须实现：
        - name: 工具名称（唯一标识）
        - description: 工具描述（给 LLM 看的，用于 Function Call）
        - parameters: 工具参数 schema（JSON Schema 格式）
        - execute(**kwargs): 工具执行逻辑
    
    使用示例：
        class QueryFlightTool(ToolBase):
            name = "query_flight"
            description = "查询机票信息"
            parameters = {
                "type": "object",
                "properties": {
                    "departure_city": {"type": "string", "description": "出发城市"},
                    "arrival_city": {"type": "string", "description": "到达城市"},
                    "date": {"type": "string", "description": "日期YYYY-MM-DD"},
                },
                "required": ["departure_city", "arrival_city", "date"]
            }
            
            async def execute(self, **kwargs):
                # 具体查询逻辑
                return {"flights": [...]}
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """工具名称（唯一标识，用于注册和调用）"""
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """工具描述（给 LLM 看的，用于 Function Call 选择工具）"""
        ...

    @property
    @abstractmethod
    def parameters(self) -> dict:
        """工具参数 schema（JSON Schema 格式）
        
        返回示例：
            {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "城市名称"}
                },
                "required": ["city"]
            }
        """
        ...

    @property
    def domain(self) -> str:
        """工具所属业务域（用于分组管理）
        
        可选值：
            - "transport"     出行交通类（机票/火车/航空）
            - "accommodation"  住宿类（酒店）
            - "info_service"   信息服务类（天气/搜索）
            - "local_life"     本地生活类（美食/景点/周边）
        """
        return "unknown"

    @property
    def enabled(self) -> bool:
        """工具是否启用（默认启用，可被 tool_config 覆盖）"""
        return True

    @abstractmethod
    async def execute(self, **kwargs) -> Any:
        """执行工具逻辑
        
        参数:
            **kwargs: 工具参数（由 parameters schema 定义）
        
        返回:
            Any: 工具执行结果（通常是 dict 或 str）
        
        异常:
            子类应捕获业务异常并返回友好错误信息，
            不要直接抛出原始异常给调用方
        """
        ...

    def validate_params(self, kwargs: dict) -> None:
        """参数校验（简单实现：检查 required 字段）
        
        子类可重写此方法实现更复杂的校验逻辑
        """
        required = self.parameters.get("required", [])
        missing = [k for k in required if k not in kwargs or kwargs[k] is None]
        if missing:
            raise ValueError(f"工具 {self.name} 缺少必填参数: {', '.join(missing)}")

    async def safe_execute(self, **kwargs) -> dict:
        """安全执行入口 —— 自动处理参数校验和异常捕获
        
        返回统一格式：
            成功: {"status": "success", "data": <结果>}
            失败: {"status": "error", "message": <错误信息>}
        """
        try:
            self.validate_params(kwargs)
            result = await self.execute(**kwargs)
            return {"status": "success", "data": result}
        except ValueError as e:
            logger.warning(f"工具 {self.name} 参数校验失败: {e}")
            return {"status": "error", "message": str(e)}
        except Exception as e:
            logger.exception(f"工具 {self.name} 执行异常")
            return {"status": "error", "message": f"工具执行失败: {e}"}

    def to_mcp_tool_dict(self) -> dict:
        """转换为 MCP 工具描述字典（用于 FastMCP 注册）
        
        返回:
            dict: 包含 name, description, parameters 的字典
        """
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }

    def __repr__(self) -> str:
        return f"<Tool: {self.name} (domain={self.domain}, enabled={self.enabled})>"
