"""
工具开关配置 —— 控制每个工具的启用/禁用及参数

迭代改进新增：
- YAML 格式配置，控制每个工具的启用/禁用
- 每个工具的 API Key、endpoint 等参数集中管理
- 新增工具只需在此文件加一段配置，不动现有代码

配置示例（config.yaml 中新增 tools 节点）：
    tools:
      # 出行交通类
      query_flight:
        enabled: true
        domain: "transport"
      query_train:
        enabled: true
        domain: "transport"
      variflight_query:
        enabled: true
        domain: "transport"
        api_key_env: "VariFlightApiKey"
      
      # 住宿类
      query_hotel:
        enabled: true
        domain: "accommodation"
      
      # 信息服务类
      query_weather:
        enabled: true
        domain: "info_service"
      bocha_search:
        enabled: true
        domain: "info_service"
        api_key_env: "BochaApiKey"
      
      # 本地生活类
      amap_nearby:
        enabled: true
        domain: "local_life"
        api_key_env: "AmapApiKey"
"""
import os
import yaml
from utils import logger

# todo 这里面主要是读取配置文件，管理工具的配置信息
class ToolConfig:
    """工具配置管理器 —— 从 config.yaml 读取工具配置"""

    def __init__(self, yaml_path: str = None):
        if yaml_path is None:
            _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            yaml_path = os.path.join(_project_root, "config.yaml")

        with open(yaml_path, "r", encoding="utf-8") as f:
            _raw = yaml.safe_load(f)

        # 读取 tools 节点（如果不存在则为空字典）
        self._tools_config = _raw.get("tools", {})

    def is_enabled(self, tool_name: str) -> bool:
        """检查工具是否启用
        
        参数:
            tool_name: 工具名称
        
        返回:
            bool: True=启用, False=禁用
            如果配置中没有该工具，默认启用
        """
        tool_cfg = self._tools_config.get(tool_name, {})
        return tool_cfg.get("enabled", True)

    def get_domain(self, tool_name: str) -> str:
        """获取工具所属业务域
        
        参数:
            tool_name: 工具名称
        
        返回:
            str: 业务域名称
        """
        tool_cfg = self._tools_config.get(tool_name, {})
        return tool_cfg.get("domain", "unknown")

    def get_api_key(self, tool_name: str) -> str:
        """获取工具的 API Key（从环境变量读取）
        
        参数:
            tool_name: 工具名称
        
        返回:
            str: API Key，如果未配置则返回空字符串
        """
        tool_cfg = self._tools_config.get(tool_name, {})
        env_var = tool_cfg.get("api_key_env", "")
        if env_var:
            return os.environ.get(env_var, "")
        return ""

    def get_param(self, tool_name: str, param_name: str, default=None):
        """获取工具的自定义参数
        
        参数:
            tool_name: 工具名称
            param_name: 参数名
            default: 默认值
        
        返回:
            参数值
        """
        tool_cfg = self._tools_config.get(tool_name, {})
        return tool_cfg.get(param_name, default)

    def list_all(self) -> dict:
        """列出所有工具配置
        
        返回:
            dict: {tool_name: {enabled, domain, ...}}
        """
        return dict(self._tools_config)

    def list_enabled(self) -> list[str]:
        """列出所有启用的工具名称
        
        返回:
            list[str]: 启用的工具名称列表
        """
        return [
            name for name, cfg in self._tools_config.items()
            if cfg.get("enabled", True)
        ]

    def list_by_domain(self, domain: str) -> list[str]:
        """按业务域列出工具名称
        
        参数:
            domain: 业务域名称
        
        返回:
            list[str]: 该域下启用的工具名称列表
        """
        return [
            name for name, cfg in self._tools_config.items()
            if cfg.get("domain") == domain and cfg.get("enabled", True)
        ]


# 全局单例
TOOL_CONFIG = ToolConfig()
# env_param = TOOL_CONFIG.get_param("variflight_search", "api_key_env")
# print("TOOL_CONFIG:", os.getenv(env_param) )
# print(TOOL_CONFIG.list_all())
# print(TOOL_CONFIG.list_by_domain("transport"))
