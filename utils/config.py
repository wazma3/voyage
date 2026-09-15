import os
import yaml


class Config:
    """全局配置 —— 初始化时从 config.yaml 读取，属性逐行硬编码"""

    def __init__(self):
        _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        _yaml_path = os.path.join(_project_root, "config.yaml")
        with open(_yaml_path, "r", encoding="utf-8") as _f:
            _raw = yaml.safe_load(_f)

        # ==================== Server ====================
        self.SERVER_HOST = _raw["server"]["host"]
        self.SERVER_PORT = int(_raw["server"]["port"])

        # ==================== LLM ====================
        self.LLM_MODEL = _raw["llm"]["model_name"]
        self.LLM_BASE_URL = _raw["llm"]["base_url"]
        self.LLM_API_KEY = os.environ.get(_raw["llm"]["api_key_env"], "")
        self.LLM_TEMPERATURE = float(_raw["llm"]["temperature"])

        # ==================== Embedding ====================
        self.EMBEDDING_MODEL = _raw["embedding"]["model_name"]
        self.EMBEDDING_URL = _raw["embedding"]["url"]
        self.EMBEDDING_API_KEY = os.environ.get(_raw["embedding"]["api_key_env"], "")
        self.EMBEDDING_DIMENSION = int(_raw["embedding"]["dimension"])

        # ==================== MySQL ====================
        self.DB_MYSQL_HOST = _raw["db"]["mysql"]["host"]
        self.DB_MYSQL_PORT = int(_raw["db"]["mysql"]["port"])
        self.DB_MYSQL_USER = _raw["db"]["mysql"]["user"]
        self.DB_MYSQL_PASSWORD = _raw["db"]["mysql"]["password"]
        self.DB_MYSQL_DATABASE = _raw["db"]["mysql"]["database"]
        self.DB_MYSQL_CHARSET = _raw["db"]["mysql"]["charset"]

        # ==================== Milvus ====================
        self.DB_MILVUS_HOST = _raw["db"]["milvus"]["host"]
        self.DB_MILVUS_PORT = int(_raw["db"]["milvus"]["port"])
        self.DB_MILVUS_DB_NAME = _raw["db"]["milvus"]["db_name"]
        self.DB_MILVUS_COLLECTION = _raw["db"]["milvus"]["collection"]

        # ==================== Cache ====================
        self.CACHE_REDIS_HOST = _raw["cache"]["redis"]["host"]
        self.CACHE_REDIS_PORT = int(_raw["cache"]["redis"]["port"])
        self.CACHE_REDIS_DB = int(_raw["cache"]["redis"]["db"])
        self.CACHE_REDIS_PASSWORD = _raw["cache"]["redis"].get("password", None)
        self.CACHE_REDIS_KEY_PREFIX = _raw["cache"]["redis"]["key_prefix"]
        self.CACHE_REDIS_TTL = int(_raw["cache"]["redis"].get("ttl", 600))
        self.CACHE_MILVUS_HOST = _raw["cache"]["milvus"]["host"]
        self.CACHE_MILVUS_PORT = int(_raw["cache"]["milvus"]["port"])
        self.CACHE_MILVUS_DB_NAME = _raw["cache"]["milvus"]["db_name"]
        self.CACHE_MILVUS_COLLECTION = _raw["cache"]["milvus"]["cache_collection"]
        self.CACHE_SIMILARITY_THRESHOLD = float(_raw["cache"]["milvus"]["similarity_threshold"])
        self.CACHE_MILVUS_TTL = int(_raw["cache"]["milvus"].get("ttl", 600))

        # ==================== Logging ====================
        self.LOG_DIR = os.path.join(_project_root, _raw["logging"]["log_dir"])
        self.LOG_FILE = _raw["logging"]["log_file"]
        self.LOG_FILE_LEVEL = _raw["logging"]["file_level"]
        self.LOG_CONSOLE_LEVEL = _raw["logging"]["console_level"]

        # ==================== MCP Servers ====================
        self.MCP_WEATHER_HOST = _raw["mcp_servers"]["weather"]["host"]
        self.MCP_WEATHER_PORT = int(_raw["mcp_servers"]["weather"]["port"])
        self.MCP_WEATHER_NAME = _raw["mcp_servers"]["weather"]["name"]
        self.MCP_TICKET_HOST = _raw["mcp_servers"]["ticket"]["host"]
        self.MCP_TICKET_PORT = int(_raw["mcp_servers"]["ticket"]["port"])
        self.MCP_TICKET_NAME = _raw["mcp_servers"]["ticket"]["name"]
        self.MCP_TRIP_HOST = _raw["mcp_servers"]["trip"]["host"]
        self.MCP_TRIP_PORT = int(_raw["mcp_servers"]["trip"]["port"])
        self.MCP_TRIP_NAME = _raw["mcp_servers"]["trip"]["name"]
        self.MCP_EXTERNAL_HOST = _raw["mcp_servers"]["external"]["host"]
        self.MCP_EXTERNAL_PORT = int(_raw["mcp_servers"]["external"]["port"])
        self.MCP_EXTERNAL_NAME = _raw["mcp_servers"]["external"]["name"]

        # ==================== A2A Servers ====================
        self.A2A_WEATHER_HOST = _raw["a2a_servers"]["weather"]["host"]
        self.A2A_WEATHER_PORT = int(_raw["a2a_servers"]["weather"]["port"])
        self.A2A_WEATHER_NAME = _raw["a2a_servers"]["weather"]["name"]
        self.A2A_TICKET_HOST = _raw["a2a_servers"]["ticket"]["host"]
        self.A2A_TICKET_PORT = int(_raw["a2a_servers"]["ticket"]["port"])
        self.A2A_TICKET_NAME = _raw["a2a_servers"]["ticket"]["name"]
        self.A2A_TRIP_HOST = _raw["a2a_servers"]["trip"]["host"]
        self.A2A_TRIP_PORT = int(_raw["a2a_servers"]["trip"]["port"])
        self.A2A_TRIP_NAME = _raw["a2a_servers"]["trip"]["name"]
        self.A2A_EXTERNAL_HOST = _raw["a2a_servers"]["external"]["host"]
        self.A2A_EXTERNAL_PORT = int(_raw["a2a_servers"]["external"]["port"])
        self.A2A_EXTERNAL_NAME = _raw["a2a_servers"]["external"]["name"]

        # ==================== 和风天气数据采集工具 ====================
        self.QW_API_KEY = os.environ.get(_raw["weather"]["api_key_env"], "")
        self.QW_API_HOST = _raw["weather"]["api_host"]
        self.QW_TZ = _raw["weather"]["timezone"]


# 全局单例
CONFIG = Config()

# TODO 上边是原来的配置类
# --------------------------------------------------------
# TODO 下边新增：从环境变量读取属性，覆盖父类原属性
from urllib.parse import urlparse
class DockerConfig(Config):
    """Docker部署配置：从环境变量读取属性，覆盖父类原属性
    继承 Config，不重写 __init__
    通过 _apply_env_overrides() 方法仅覆盖需要从环境变量读取的属性
    未设置环境变量的属性保持 yaml 原值不变，本地也能直接运行
    """
    def _env_override(self, env_var: str, cast=None, default=None):
        """优先读取环境变量，读不到则返回当前属性值（yaml 默认值）
        env_var参数：环境变量中的变量名
        cast参数：类型转换函数，如int/float/bool；默认None
            字符串不用传入转换函数，环境变量读取出来的都是str
        """
        v = os.environ.get(env_var)
        if v:  # cast=str
            return cast(v) if cast else v
        return default

    def _override_url_attrs(self, env_var: str, attr_prefix: str):
        """从完整 URL 环境变量中解析host和port，覆盖对应属性
        env_var参数：环境变量中的变量名
        attr_prefix参数：配置项的属性名、没有_HOST、_PORT后缀
        """
        url = os.environ.get(env_var, "")
        if not url:
            return
        try:
            # urllib.parse.urlparse是python内置、解析URL的方法
            parsed = urlparse(url)
            if parsed.hostname: # 获取 host
                # setattr(obj, 属性名, 值)：
                # 设置类对象的{attr_prefix}_HOST属性
                setattr(self,
                        f"{attr_prefix}_HOST",
                        parsed.hostname)
            if parsed.port: # 获取 port
                setattr(self,
                        f"{attr_prefix}_PORT",
                        parsed.port)
        except Exception:
            pass # 报错就啥也不干，原属性用配置文件中的默认值

    def _apply_env_overrides(self):
        """重写覆盖：仅对需要从环境变量获取的属性进行重写覆盖
        读不到环境变量时保持父类 __init__ 从 yaml 读取的默认值
        """

        # --- Server ---
        # 读取环境变量中DOCKER_SERVER_HOST的值，转为str
        # 如果获取不到就用原来父类的
        self.SERVER_HOST = self._env_override("DOCKER_SERVER_HOST", str, self.SERVER_HOST)
        self.SERVER_PORT = self._env_override("DOCKER_SERVER_PORT", int, self.SERVER_PORT)

        # --- MySQL ---
        self.DB_MYSQL_HOST = self._env_override("DOCKER_DB_MYSQL_HOST", str, self.DB_MYSQL_HOST)
        self.DB_MYSQL_PORT = self._env_override("DOCKER_DB_MYSQL_PORT", int, self.DB_MYSQL_PORT)
        self.DB_MYSQL_USER = self._env_override("DOCKER_DB_MYSQL_USER", str, self.DB_MYSQL_USER)
        self.DB_MYSQL_PASSWORD = self._env_override("DOCKER_DB_MYSQL_PASSWORD", str, self.DB_MYSQL_PASSWORD)
        self.DB_MYSQL_DATABASE = self._env_override("DOCKER_DB_MYSQL_DATABASE", str, self.DB_MYSQL_DATABASE)

        # --- Milvus ---
        self.DB_MILVUS_HOST = self._env_override("DOCKER_DB_MILVUS_HOST", str, self.DB_MILVUS_HOST)
        self.DB_MILVUS_PORT = self._env_override("DOCKER_DB_MILVUS_PORT", int, self.DB_MILVUS_PORT)

        # --- Cache Redis ---
        self.CACHE_REDIS_HOST = self._env_override("DOCKER_CACHE_REDIS_HOST", str, self.CACHE_REDIS_HOST)
        self.CACHE_REDIS_PORT = self._env_override("DOCKER_CACHE_REDIS_PORT", int, self.CACHE_REDIS_PORT)
        self.CACHE_REDIS_PASSWORD = self._env_override("DOCKER_CACHE_REDIS_PASSWORD", str, self.CACHE_REDIS_PASSWORD)

        # --- Cache Milvus ---
        self.CACHE_MILVUS_HOST = self._env_override("DOCKER_CACHE_MILVUS_HOST", str, self.CACHE_MILVUS_HOST)
        self.CACHE_MILVUS_PORT = self._env_override("DOCKER_CACHE_MILVUS_PORT", int, self.CACHE_MILVUS_PORT)

        # --- MCP Servers（完整 URL，自动解析 host + port） ---
        self._override_url_attrs("DOCKER_MCP_WEATHER_URL", "MCP_WEATHER")
        self._override_url_attrs("DOCKER_MCP_TICKET_URL", "MCP_TICKET")
        self._override_url_attrs("DOCKER_MCP_TRIP_URL", "MCP_TRIP")
        self._override_url_attrs("DOCKER_MCP_EXTERNAL_URL", "MCP_EXTERNAL")

        # --- A2A Servers（完整 URL，自动解析 host + port） ---
        self._override_url_attrs("DOCKER_A2A_WEATHER_URL", "A2A_WEATHER")
        self._override_url_attrs("DOCKER_A2A_TICKET_URL", "A2A_TICKET")
        self._override_url_attrs("DOCKER_A2A_TRIP_URL", "A2A_TRIP")
        self._override_url_attrs("DOCKER_A2A_EXTERNAL_URL", "A2A_EXTERNAL")

        # --- API Keys ---
        ali_key = os.environ.get("DOCKER_ALI_API_KEY")
        if ali_key:
            self.LLM_API_KEY = ali_key
            self.EMBEDDING_API_KEY = ali_key

        # 和风天气三方接口API Key！
        qw_key = os.environ.get("DOCKER_QW_API_KEY")
        if qw_key:
            self.QW_API_KEY = qw_key

    @classmethod
    def create_self(cls):
        """工厂方法：创建实例并应用环境变量覆盖"""
        instance = cls() # 实例化类对象
        # 执行环境变量覆盖方法
        instance._apply_env_overrides()
        return instance # 返回实例对象


# TODO 覆盖父类单例，实现：
#   启动时自动应用环境变量覆盖，没有环境变量时，使用yaml默认值
#   父类的单例对象其实可以注释掉，为了教学演示，才保留
CONFIG = DockerConfig.create_self()

# TODO 新增代码结束
# ----------------------------------------------------

if __name__ == '__main__':
    # 测试
    print(CONFIG.SERVER_HOST)
    print(type(CONFIG.SERVER_PORT))
    print(CONFIG.QW_API_HOST)
    print(CONFIG.QW_TZ)