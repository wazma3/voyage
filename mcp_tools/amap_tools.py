"""
高德（Amap）本地生活工具集 —— 本地生活类

迭代改进新增：从新版 V8.2-beta 引入，按我们的规范重写
- 调用高德地图 REST API 提供本地生活服务
- 8 个工具：地理编码、逆地理编码、POI搜索、周边搜索、
  驾车/公交/步行/骑行路径规划
- API Key 从环境变量 AmapApiKey 读取

API 文档：https://lbs.amap.com/api/webservice/summary
"""
import json
import requests
from utils import logger

import os
AMAP_API_KEY = os.environ.get("AmapApiKey", "")
AMAP_BASE_URL = "https://restapi.amap.com"


def _amap_request(path: str, params: dict) -> dict:
    """高德 API 通用请求函数
    
    参数:
        path: API 路径（如 /v3/geocode/geo）
        params: 请求参数（自动附加 key）
    
    返回:
        dict: API 响应数据
    """
    if not AMAP_API_KEY:
        return {"status": "0", "info": "API Key 未配置，请设置环境变量 AmapApiKey"}

    params["key"] = AMAP_API_KEY
    url = f"{AMAP_BASE_URL}{path}"
    try:
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return data
    except Exception as e:
        logger.error(f"高德 API 请求失败: {path} - {e}")
        return {"status": "0", "info": f"请求失败: {e}"}


# ===================== 地理编码工具 =====================

def geocode(address: str, city: str = None) -> str:
    """地址文本转经纬度（地理编码）
    
    参数:
        address: 地址文本（如"北京市朝阳区阜通东大街6号"）
        city: 城市名称（可选，提高精度）
    """
    params = {"address": address}
    if city:
        params["city"] = city
    data = _amap_request("/v3/geocode/geo", params)
    if data.get("status") == "1" and data.get("geocodes"):
        geo = data["geocodes"][0]
        return json.dumps({
            "status": "success",
            "data": {
                "formatted_address": geo.get("formatted_address"),
                "province": geo.get("province"),
                "city": geo.get("city"),
                "district": geo.get("district"),
                "location": geo.get("location"),  # "经度,纬度"
            }
        }, ensure_ascii=False)
    return json.dumps({"status": "no_data", "message": "未找到该地址的地理编码"}, ensure_ascii=False)


def regeocode(location: str) -> str:
    """经纬度转结构化地址（逆地理编码）
    
    参数:
        location: 经纬度坐标（"经度,纬度"，如"116.481488,39.990464"）
    """
    data = _amap_request("/v3/geocode/regeo", {"location": location})
    if data.get("status") == "1" and data.get("regeocode"):
        regeo = data["regeocode"]
        addr = regeo.get("addressComponent", {})
        return json.dumps({
            "status": "success",
            "data": {
                "formatted_address": regeo.get("formatted_address"),
                "province": addr.get("province"),
                "city": addr.get("city"),
                "district": addr.get("district"),
                "township": addr.get("township"),
            }
        }, ensure_ascii=False)
    return json.dumps({"status": "no_data", "message": "逆地理编码失败"}, ensure_ascii=False)


# ===================== POI 搜索工具 =====================

def search_poi(keywords: str, city: str = None, types: str = None,
               limit: int = 20) -> str:
    """POI 关键字搜索
    
    参数:
        keywords: 搜索关键词（如"星巴克"、"万达广场"）
        city: 城市名称（可选）
        types: POI 类型编码（可选，如"050000"表示餐饮服务）
        limit: 返回数量上限（默认20，最大25）
    """
    params = {"keywords": keywords, "offset": min(limit, 25)}
    if city:
        params["city"] = city
    if types:
        params["types"] = types
    data = _amap_request("/v3/place/text", params)
    if data.get("status") == "1" and data.get("pois"):
        pois = []
        for poi in data["pois"][:limit]:
            pois.append({
                "name": poi.get("name"),
                "address": poi.get("address"),
                "location": poi.get("location"),
                "tel": poi.get("tel", ""),
                "type": poi.get("type"),
            })
        return json.dumps({"status": "success", "data": pois, "total": len(pois)}, ensure_ascii=False)
    return json.dumps({"status": "no_data", "message": "未找到相关POI"}, ensure_ascii=False)


def search_around(location: str, keywords: str, radius: int = 1000,
                  limit: int = 20) -> str:
    """周边 POI 搜索
    
    参数:
        location: 中心点经纬度（"经度,纬度"）
        keywords: 搜索关键词（如"美食"、"停车场"）
        radius: 搜索半径（米，默认1000）
        limit: 返回数量上限（默认20）
    """
    params = {
        "location": location,
        "keywords": keywords,
        "radius": radius,
        "offset": min(limit, 25),
        "sortrule": "distance",
    }
    data = _amap_request("/v3/place/around", params)
    if data.get("status") == "1" and data.get("pois"):
        pois = []
        for poi in data["pois"][:limit]:
            pois.append({
                "name": poi.get("name"),
                "address": poi.get("address"),
                "distance": poi.get("distance"),
                "location": poi.get("location"),
                "tel": poi.get("tel", ""),
            })
        return json.dumps({"status": "success", "data": pois, "total": len(pois)}, ensure_ascii=False)
    return json.dumps({"status": "no_data", "message": "周边未找到相关结果"}, ensure_ascii=False)


# ===================== 路径规划工具 =====================

def direction_driving(origin: str, destination: str) -> str:
    """驾车路径规划
    
    参数:
        origin: 起点经纬度（"经度,纬度"）
        destination: 终点经纬度（"经度,纬度"）
    """
    data = _amap_request("/v3/direction/driving", {
        "origin": origin,
        "destination": destination,
    })
    if data.get("status") == "1" and data.get("route"):
        route = data["route"]
        paths = route.get("paths", [])
        result = []
        for p in paths[:3]:  # 最多返回3条路线
            result.append({
                "distance": p.get("distance"),  # 米
                "duration": p.get("duration"),  # 秒
                "strategy": p.get("strategy"),
            })
        return json.dumps({"status": "success", "data": result}, ensure_ascii=False)
    return json.dumps({"status": "no_data", "message": "驾车路径规划失败"}, ensure_ascii=False)


def direction_transit(origin: str, destination: str, city: str = "北京") -> str:
    """公交路径规划
    
    参数:
        origin: 起点经纬度
        destination: 终点经纬度
        city: 城市名称（默认北京）
    """
    data = _amap_request("/v3/direction/transit/integrated", {
        "origin": origin,
        "destination": destination,
        "city": city,
    })
    if data.get("status") == "1" and data.get("route"):
        transits = data["route"].get("transits", [])
        result = []
        for t in transits[:5]:  # 最多返回5条路线
            segments = []
            for seg in t.get("segments", []):
                for bus in seg.get("bus", {}).get("buslines", []):
                    segments.append(bus.get("name", ""))
            result.append({
                "duration": t.get("duration"),
                "cost": t.get("cost"),
                "nightflag": t.get("nightflag"),
                "segments": segments,
            })
        return json.dumps({"status": "success", "data": result}, ensure_ascii=False)
    return json.dumps({"status": "no_data", "message": "公交路径规划失败"}, ensure_ascii=False)


def direction_walking(origin: str, destination: str) -> str:
    """步行路径规划
    
    参数:
        origin: 起点经纬度
        destination: 终点经纬度
    """
    data = _amap_request("/v3/direction/walking", {
        "origin": origin,
        "destination": destination,
    })
    if data.get("status") == "1" and data.get("route"):
        paths = data["route"].get("paths", [])
        result = []
        for p in paths[:3]:
            result.append({
                "distance": p.get("distance"),
                "duration": p.get("duration"),
            })
        return json.dumps({"status": "success", "data": result}, ensure_ascii=False)
    return json.dumps({"status": "no_data", "message": "步行路径规划失败"}, ensure_ascii=False)


def direction_bicycling(origin: str, destination: str) -> str:
    """骑行路径规划
    
    参数:
        origin: 起点经纬度
        destination: 终点经纬度
    """
    data = _amap_request("/v3/direction/bicycling", {
        "origin": origin,
        "destination": destination,
    })
    if data.get("status") == "1" and data.get("data"):
        paths = data["data"]
        result = []
        if isinstance(paths, list):
            for p in paths[:3]:
                result.append({
                    "distance": p.get("distance"),
                    "duration": p.get("duration"),
                })
        return json.dumps({"status": "success", "data": result}, ensure_ascii=False)
    return json.dumps({"status": "no_data", "message": "骑行路径规划失败"}, ensure_ascii=False)
