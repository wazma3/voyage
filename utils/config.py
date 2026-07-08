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

        # ==================== 和风天气数据采集工具 ====================
        self.QW_API_KEY = os.environ.get(_raw["weather"]["api_key_env"], "")
        self.QW_API_HOST = _raw["weather"]["api_host"]
        self.QW_TZ = _raw["weather"]["timezone"]


# 全局单例
CONFIG = Config()

if __name__ == '__main__':
    # 测试
    print(CONFIG.SERVER_HOST)
    print(type(CONFIG.SERVER_PORT))
    print(CONFIG.QW_API_HOST)
    print(CONFIG.QW_TZ)