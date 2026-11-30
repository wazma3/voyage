"""
VariFlight（飞常准）航空数据工具集 —— 出行交通类

迭代改进新增：从新版 V8.2-beta 引入，按我们的 tool_base 规范重写
- 通过 MCP JSON-RPC 协议调用飞常准航空数据 API
- 5 个工具：航班搜索、机票价格、航班行程、舒适度指数、中转信息
- API Key 从环境变量 VariFlightApiKey 读取

API 文档：https://ai.variflight.com
"""
import json
import requests
from utils import logger
from utils import CONFIG
from core.tool_config import TOOL_CONFIG

# ===================== VariFlight MCP 客户端 =====================
VARIFLIGHT_MCP_URL = "https://ai.variflight.com/servers/aviation/mcp"
VARIFLIGHT_API_KEY = TOOL_CONFIG.get_api_key("variflight_search") if hasattr(TOOL_CONFIG, 'get_api_key') else ""
# 兜底：从环境变量直接读取
import os
if not VARIFLIGHT_API_KEY:
    VARIFLIGHT_API_KEY = os.environ.get("VariFlightApiKey", "")

class VariFlightClient:
    """飞常准 MCP 客户端 —— JSON-RPC 2.0 over HTTP POST"""

    def __init__(self, url: str = VARIFLIGHT_MCP_URL, api_key: str = VARIFLIGHT_API_KEY):
        self.url = url
        self.api_key = api_key
        self._request_id = 0

    def call_tool(self, tool_name: str, arguments: dict) -> str:
        """调用飞常准 MCP 工具
        
        参数:
            tool_name: 远程工具名称（如 searchFlightsByDepArr）
            arguments: 工具参数字典
        
        返回:
            str: 工具返回的文本结果
        """
        self._request_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments,
            },
        }
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "X-API-Key": self.api_key,
        }
        try:
            resp = requests.post(
                self.url,
                json=payload,
                headers=headers,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            # 提取 result.content[0].text
            content = data.get("result", {}).get("content", [])
            if content:
                return content[0].get("text", "")
            return json.dumps(data.get("result", {}), ensure_ascii=False)
        except requests.exceptions.Timeout:
            logger.error(f"VariFlight 请求超时: {tool_name}")
            return json.dumps({"error": "请求超时，请稍后重试"}, ensure_ascii=False)
        except Exception as e:
            logger.exception(f"VariFlight 请求异常: {tool_name}")
            return json.dumps({"error": f"请求失败: {e}"}, ensure_ascii=False)


# 全局客户端实例（API Key 未配置时为 None，工具返回提示信息）
_client = VariFlightClient() if VARIFLIGHT_API_KEY else None


# ===================== 5 个工具函数 =====================

def search_flights(date: str, depcity: str = "", dep: str = "",
                   arrcity: str = "", arr: str = "") -> str:
    """搜索航班（按出发到达城市）
    
    参数:
        date: 日期（YYYY-MM-DD）
        depcity/depcity: 出发城市（中文名或三字码）
        arrcity/arr: 到达城市（中文名或三字码）
    """
    if not _client:
        return json.dumps({"error": "VariFlight API Key 未配置，请设置环境变量 VariFlightApiKey"}, ensure_ascii=False)
    args = {"date": date}
    if depcity:
        args["depcity"] = depcity
    elif dep:
        args["dep"] = dep

    if arrcity:
        args["arrcity"] = arrcity
    elif arr:
        args["arr"] = arr
    return _client.call_tool("searchFlightsByDepArr", args)


def get_flight_price(dep_city: str, arr_city: str, dep_date: str) -> str:
    """查询航班机票价格
    
    参数:
        dep_city: 出发城市
        arr_city: 到达城市
        dep_date: 出发日期（YYYY-MM-DD）
    """
    if not _client:
        return json.dumps({"error": "VariFlight API Key 未配置"}, ensure_ascii=False)
    return _client.call_tool("getFlightPriceByCities", {
        "dep_city": dep_city,
        "arr_city": arr_city,
        "dep_date": dep_date,
    })


def search_flight_itineraries(depCityCode: str, arrCityCode: str,
                              depDate: str) -> str:
    """搜索航班行程（含中转方案）
    
    参数:
        depCityCode: 出发城市三字码（如 PEK）
        arrCityCode: 到达城市三字码（如 SHA）
        depDate: 出发日期（YYYY-MM-DD）
    """
    if not _client:
        return json.dumps({"error": "VariFlight API Key 未配置"}, ensure_ascii=False)
    return _client.call_tool("searchFlightItineraries", {
        "depCityCode": depCityCode,
        "arrCityCode": arrCityCode,
        "depDate": depDate,
    })


def get_flight_comfort(fnum: str, date: str, dep: str = "", arr: str = "") -> str:
    """查询航班舒适度指数
    
    参数:
        fnum: 航班号（如 CA1234）
        date: 日期（YYYY-MM-DD）
        dep: 出发城市（可选）
        arr: 到达城市（可选）
    """
    if not _client:
        return json.dumps({"error": "VariFlight API Key 未配置"}, ensure_ascii=False)
    args = {"fnum": fnum, "date": date}
    if dep:
        args["dep"] = dep
    if arr:
        args["arr"] = arr
    return _client.call_tool("flightHappinessIndex", args)


def search_flights_transfer(depdate: str, depcity: str, arrcity: str) -> str:
    """查询航班中转信息
    
    参数:
        depdate: 出发日期（YYYY-MM-DD）
        depcity: 出发城市
        arrcity: 到达城市
    """
    if not _client:
        return json.dumps({"error": "VariFlight API Key 未配置"}, ensure_ascii=False)
    return _client.call_tool("getFlightTransferInfo", {
        "depdate": depdate,
        "depcity": depcity,
        "arrcity": arrcity,
    })
