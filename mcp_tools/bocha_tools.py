"""
Bocha（博查）搜索工具 —— 信息服务类

迭代改进新增：从新版 V8.2-beta 引入，按我们的规范重写
- 调用博查 AI 搜索 API 获取实时网络搜索结果
- 支持旅行攻略搜索、目的地信息查询
- API Key 从环境变量 BochaApiKey 读取
- 内置降级策略：API 不可用时返回样例数据

API 文档：https://bochaai.com
"""
import json
import requests
from utils import logger

import os
BOCHA_API_KEY = os.environ.get("BochaApiKey", "")
BOCHA_API_URL = "https://api.bochaai.com/v1/web-search"


def _call_bocha_api(query: str, count: int = 5) -> list:
    """调用博查搜索 API
    
    参数:
        query: 搜索关键词
        count: 返回结果数量（默认5）
    
    返回:
        list: 搜索结果列表，每条包含 name/url/siteName/summary
    """
    headers = {
        "Authorization": f"Bearer {BOCHA_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "query": query,
        "count": count,
        "summary": True,
    }
    try:
        resp = requests.post(BOCHA_API_URL, json=payload, headers=headers, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") == 200:
            return data.get("data", {}).get("webPages", {}).get("values", [])
        logger.warning(f"Bocha API 返回异常: code={data.get('code')}")
        return []
    except Exception as e:
        logger.error(f"Bocha API 调用失败: {e}")
        return []


def _format_search_results(query: str, results: list) -> str:
    """格式化搜索结果为 Markdown 文本"""
    if not results:
        return f"未找到关于「{query}」的搜索结果"

    lines = [f"## 「{query}」搜索结果\n"]
    for i, item in enumerate(results, 1):
        name = item.get("name", "无标题")
        url = item.get("url", "")
        site = item.get("siteName", "未知来源")
        summary = item.get("summary", "") or item.get("snippet", "")
        if len(summary) > 300:
            summary = summary[:300] + "..."
        lines.append(f"**{i}. {name}**")
        lines.append(f"   来源：{site}")
        lines.append(f"   摘要：{summary}")
        lines.append(f"   链接：{url}\n")
    return "\n".join(lines)


def _get_sample_data(query: str) -> list:
    """降级兜底：返回预置样例数据"""
    samples = {
        "丽江": [
            {"name": "丽江古城旅游攻略", "url": "https://example.com/lj", "siteName": "马蜂窝",
             "summary": "丽江古城位于云南省丽江市古城区，又名大研镇，始建于宋末元初。古城内街道依山傍水修建，以红色角砾岩铺就，有四方街、木府、五凤楼等景点。"},
            {"name": "丽江必去景点TOP10", "url": "https://example.com/lj2", "siteName": "携程旅行",
             "summary": "玉龙雪山、蓝月谷、泸沽湖、束河古镇、虎跳峡、拉市海湿地公园等是丽江最受欢迎的景点。"},
        ],
        "成都": [
            {"name": "成都三日游最佳路线", "url": "https://example.com/cd", "siteName": "穷游网",
             "summary": "Day1: 宽窄巷子→人民公园→春熙路；Day2: 武侯祠→锦里→九眼桥；Day3: 大熊猫繁育研究基地→东郊记忆。"},
        ],
        "三亚": [
            {"name": "三亚自由行攻略", "url": "https://example.com/sy", "siteName": "去哪儿",
             "summary": "亚龙湾、海棠湾、天涯海角、南山寺、蜈支洲岛是三亚最热门的景点。最佳旅游时间为10月至次年3月。"},
        ],
    }
    # 按关键词匹配城市
    for city, data in samples.items():
        if city in query:
            return data
    # 默认返回丽江数据
    return samples["丽江"]


def search_travel_guides(query: str, count: int = 5) -> str:
    """搜索旅行攻略和目的地信息
    
    参数:
        query: 搜索关键词（如"丽江旅游攻略"、"成都必去景点"）
        count: 返回结果数量（默认5）
    
    返回:
        str: Markdown 格式的搜索结果
    """
    # 降级策略：API Key 未配置 → 返回样例数据
    if not BOCHA_API_KEY:
        logger.info("Bocha API Key 未配置，使用样例数据降级")
        sample = _get_sample_data(query)
        return _format_search_results(query, sample)

    # 调用真实 API
    results = _call_bocha_api(query, count)

    # 降级策略：API 返回空 → 返回样例数据
    if not results:
        logger.info("Bocha API 返回空结果，使用样例数据降级")
        sample = _get_sample_data(query)
        return _format_search_results(query, sample)

    return _format_search_results(query, results)
