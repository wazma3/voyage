"""
===============================================================================
项目目标: SmartVoyage智途主Agent核心推理引擎——意图识别→路由分发→ReAct执行→结果汇总
===============================================================================

模块清单:
  - VoyageChatCore: 主Agent核心类，封装初始化、意图识别、路由、ReAct循环、结果汇总全流程
  - _llm (全局): 进程级单例LLM，所有VoyageChatCore实例共享

配置来源:
  - LLM_MODEL/LLM_BASE_URL/LLM_API_KEY/LLM_TEMPERATURE: utils/config.py -> CONFIG（config.yaml llm节）
  - A2A_WEATHER/TICKET/TRIP_HOST+PORT: utils/config.py -> CONFIG（DockerConfig支持环境变量覆盖）
  - 子Agent提示词: config.yaml -> a2a_servers[*].prompt
  - 子Agent名称/地址: config.yaml -> a2a_servers[*].name/host/port

数据流:
  用户输入 --> chat() --> _intent_agent(LLM意图识别) --> {intents, user_queries}
    单意图 --> _run_single_intent --> _local_agent(本地LLM) 或 A2A远程Agent --> 结果
    多意图 --> _plan_or_reflect(LLM规划) --> _react_loop(执行<->反思) --> _execute_all_stepgroups(组内并行/组间串行)
         --> react_summary_prompt(LLM汇总) --> 最终回复
  全程: ConversationMemory(MySQL) 持久化短期对话+用户偏好+长期记忆
===============================================================================
"""
import os
import re
import json
import uuid
import pytz
import yaml
import asyncio
from datetime import datetime
from collections import OrderedDict # 有序（插入）字典

from langchain_openai import ChatOpenAI # llm
from langchain_core.prompts import ChatPromptTemplate # 提示词模板
from python_a2a import (AgentNetwork, A2AClient, TextContent,
                        Message, MessageRole, Task) # A2A 协议
# 项目内部模块
from utils import CONFIG
from utils import logger
from core.prompts import SmartVoyagePrompts
from core.memory_manager import ConversationMemory

# 全局单例LLM（模块级变量）进程启动时仅初始化一次
_llm = ChatOpenAI(
    model=CONFIG.LLM_MODEL,
    api_key=CONFIG.LLM_API_KEY,
    base_url=CONFIG.LLM_BASE_URL,
    temperature=CONFIG.LLM_TEMPERATURE,
)

class VoyageChatCore:
    """底层核心基类：封装全部内部初始化与私有业务逻辑
    多用户隔离：每个实例绑定唯一 user_id（每个用户一个VoyageChatCore对象）
    llm/agent_network 支持外部注入全局单例，避免每请求重复初始化"""
    def __init__(self, user_id, llm=_llm):
        """
        ┌─ 作用 ─────────────────────────────────────────────┐
        │ 初始化主Agent：注册子Agent、加载提示词、构建记忆     │
        │ 多用户隔离：每个实例绑定唯一 user_id                 │
        └────────────────────────────────────────────────────┘

        ┌─ 入参 ─────────────────────────────────────────────┐
        │ user_id (str): 用户唯一标识                        │
        │ llm (ChatOpenAI): 大模型实例, 默认=全局单例_llm     │
        └────────────────────────────────────────────────────┘

        ┌─ 逻辑步骤 ─────────────────────────────────────────┐
        │ 1) 绑定 user_id、llm、创建 AgentNetwork             │
        │ 2) 读取 config.yaml，动态注册子Agent到网络           │
        │ 3) 获取子Agent提示词、构建意图路由映射               │
        │ 4) 生成可用工具描述文本                              │
        │ 5) 从 MySQL 加载用户记忆（偏好+实体+对话历史）       │
        └────────────────────────────────────────────────────┘

        ┌─ 边界与异常 ───────────────────────────────────────┐
        │ 失败: config.yaml 读取失败会抛异常（启动时致命错误） │
        │ 失败: 记忆加载失败由 _load_memory_from_db 内部捕获  │
        │ 资源: AgentNetwork 随实例生命周期，无需手动释放       │
        └────────────────────────────────────────────────────┘
        """
        self.user_id = user_id
        self.llm = llm
        self._network = AgentNetwork(name="Voyage智途agent网络")

        # 拼接 config.yaml 绝对路径
        project_root = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))
        yaml_path = os.path.join(project_root, "config.yaml")
        # 读取 config.yaml
        with open(yaml_path, "r", encoding="utf-8") as _f:
            cfg = yaml.safe_load(_f)

        # network 动态添加 agent server
        self._add_a2aserver(cfg)
        # 动态获取 子agent和对应提示词字典
        self.a2aprompt = self._get_a2aprompt(cfg)

        # self.intent_agentname_dict ⬇️
        # skill名称（意图标识） → 归属Agent名称（意图识别、路由用）
        # self._intent_info_text ⬇️
        # 构造意图识别提示词所需的文本：skill名（意图标识） → 描述
        self.intent_agentname_dict, self._intent_info_text = self._load_intent_info()

        # 生成所有子Agent、工具及描述文本，用于提示词
        self._available_tools_text = self._get_available_tools()

        logger.info(f'agent_network：skill→agent 映射：'
                    f'{self.intent_agentname_dict}')

        # ========== 记忆模块 ==========
        self.memory = ConversationMemory(user_id=user_id)
        self.messages = []  # 短期对话消息列表 ←从memory中获取
        self.conversation_history = ""  # 拼接式对话文本
        self._load_memory_from_db() # 加载持久化记忆

    # === agent network 动态添加 agent server ===✅
    def _add_a2aserver(self, cfg):
        """
        作用: 从config.yaml读取子Agent配置，逐一注册到AgentNetwork
        入参: cfg(dict) - yaml.safe_load(config.yaml) 的解析结果
        出参: 无（直接修改 self._network）
        步骤: 1) 构建host/port映射表（优先CONFIG，Docker环境变量覆盖） 2) 遍历a2a_servers逐一add
        边界: A2AClient timeout=120秒（覆盖默认30秒，给足LLM+MCP执行时间）
        """
        # 遍历获取，逐一添加
        # URL 从 CONFIG 对象读取（DockerConfig 环境变量覆盖后指向正确的容器地址）
        # name 仍从 cfg 读取（Agent 名称不受部署环境影响）
        _svc_config_map = {
            "weather": (CONFIG.A2A_WEATHER_HOST, CONFIG.A2A_WEATHER_PORT),
            "ticket":  (CONFIG.A2A_TICKET_HOST,  CONFIG.A2A_TICKET_PORT),
            "trip":    (CONFIG.A2A_TRIP_HOST,    CONFIG.A2A_TRIP_PORT),
        }
        for key, svc in cfg["a2a_servers"].items():
            host, port = _svc_config_map.get(key, (svc["host"], svc["port"]))
            a2a_url = f"http://{host}:{port}"
            self._network.add(
                svc["name"],
                A2AClient(a2a_url, timeout=120)
            )  # timeout=120秒，覆盖默认30秒，给足LLM+MCP执行时间

    # === 动态获取 子agent的 提示词 ===✅
    def _get_a2aprompt(self, cfg):
        """
        作用: 从config.yaml提取各子Agent的summary_prompt，构建 {agent_name: prompt} 字典
        入参: cfg(dict) - config.yaml解析结果
        出参: dict - {子Agent名称: 总结提示词模板}，无prompt则值为None
        步骤: 1) 遍历a2a_servers 2) 取svc["prompt"]（不存在则None）
        边界: 子Agent未配置prompt时值为None，调用方需处理
        """
        a2a_prompt = {}  # {子agent name: prompt}
        for _, svc in cfg["a2a_servers"].items():
            a2a_prompt[svc["name"]] = svc.get("prompt", None)
        return a2a_prompt

    # === 获取 意图↔️agent映射字典，意图识别提示词注入文本 ====✅
    def _load_intent_info(self):
        """
        ┌─ 作用 ─────────────────────────────────────────────┐
        │ 从AgentNetwork收集所有子Agent的技能名片，构建       │
        │ 意图路由映射 + 意图识别提示词注入文本                │
        └────────────────────────────────────────────────────┘

        ┌─ 入参 ─────────────────────────────────────────────┐
        │ 无（使用 self._network）                            │
        └────────────────────────────────────────────────────┘

        ┌─ 出参 ─────────────────────────────────────────────┐
        │ tuple: (                                            │
        │   intent_agentname_dict: {skill_name: agent_name},  │
        │     用于路由分发：意图标识 -> 归属Agent名称          │
        │     特殊值 "__local__" 表示本地LLM处理（如attraction）│
        │   _intent_info_text: str,                           │
        │     格式化后的意图描述文本，注入到意图识别Prompt      │
        │ )                                                   │
        └────────────────────────────────────────────────────┘

        ┌─ 逻辑步骤 ─────────────────────────────────────────┐
        │ 1) 遍历AgentNetwork所有agent，提取skill.name/desc   │
        │ 2) 构建 skill→agent 映射 + skill→desc 映射          │
        │ 3) 手动加入 "attraction" → "__local__"（本地LLM）   │
        │ 4) 拼接 "- skill_name: skill_desc" 格式的文本        │
        └────────────────────────────────────────────────────┘

        ┌─ 边界与异常 ───────────────────────────────────────┐
        │ 空值: 网络无agent时返回空dict+空字符串              │
        │ 幂等: 纯读取操作，无副作用                          │
        └────────────────────────────────────────────────────┘
        """
        # skill名称（意图标识） → 归属Agent名称（意图识别、路由用）
        intent_agentname_dict = {}
        # skill名称/意图标识 → 技能描述（塞进意图识别 Prompt）
        skillname_info_dict = {} # skill名称就是意图标识！
        # 遍历所有agent网络，生成技能与归属关系
        for agent_name in self._network.agents.keys():
            card = self._network.get_agent_card(agent_name)
            for skill in card.skills:
                intent_agentname_dict[skill.name] = agent_name
                skillname_info_dict[skill.name] = skill.description
        # 加入意图 景点推荐 "attraction" 本地LLM处理 不走远程A2A代理
        intent_agentname_dict["attraction"] = "__local__"
        skillname_info_dict["attraction"] = "__local__"
        # 构造意图识别提示词所需的文本：- skill名（意图标识）: 描述
        intent_lines = []
        for skill_name, skill_desc in skillname_info_dict.items():
            intent_lines.append(f"- {skill_name}: {skill_desc}")
        _intent_info_text = "\n".join(intent_lines)
        # 返回
        return intent_agentname_dict, _intent_info_text

    # ===生成所有子Agent、工具及描述文本，用于提示词===✅
    def _get_available_tools(self) -> str:
        """
        作用: 生成所有子Agent及技能的描述文本，注入到意图识别Prompt
        入参: 无（使用 self._network）
        出参: str - 格式化文本（"- Agent: xxx\n  Skill: yyy"），失败时返回"当前无可用agent及工具"
        步骤: 1) 获取所有agent名片 2) 拼接Agent+Skill描述 3) 异常时降级为提示文本
        边界: 获取失败不抛异常，返回兜底文本
        """
        try:
            cards = self._get_agent_cards()
            lines = []
            for card in cards:
                lines.append(f"- Agent: {card['name']}→{card['description']}")
                for skill_info in card['skills']:
                    lines.append(f"  Skill: {skill_info}")
            _available_tools_text = "\n".join(lines)
        except Exception:
            logger.exception(f"[user_id={self.user_id}] 获取可用工具列表失败")
            _available_tools_text = "当前无可用agent及工具"
        return _available_tools_text

    # ===记忆加载=== ✅
    def _load_memory_from_db(self):
        """
        ┌─ 作用 ─────────────────────────────────────────────┐
        │ 从 MySQL 加载用户全部记忆到内存                        │
        │ （用户偏好 + 长期实体历史 + 短期对话消息）               │
        └────────────────────────────────────────────────────┘

        ┌─ 逻辑步骤 ─────────────────────────────────────────┐
        │ 1) 加载用户偏好（保持连接）                           │
        │ 2) 加载长期实体历史（保持连接）                        │
        │ 3) 加载短期对话消息（最后一次关闭连接）                 │
        │ 4) 同步短期消息到 self.messages 列表                 │
        └───────────────────────────────────────────────────┘

        ┌─ 边界与异常 ───────────────────────────────────────┐
        │ 失败: 整体 try/except 捕获，仅记日志不中断初始化       │
        │ 资源: 前两次查询 close_after=False 复用连接，         │
        │       最后一次 close_after=True 释放连接             │
        └───────────────────────────────────────────────────┘
        """
        try:
            self.memory.load_profile_from_db(close_after=False)
            self.memory.load_entities_from_db(close_after=False)
            self.memory.load_messages_from_db(close_after=True)
            # 同步短期对话消息到内存列表
            for msg in self.memory.short_term_messages:
                self.messages.append({
                    "role": msg["role"],
                    "content": msg["content"]
                })
            logger.info(
                "[user_id=%s] 记忆加载完成: 偏好=%d项, 实体历史=%d条, 对话=%d条",
                self.memory.user_id,
                len(self.memory.user_profile),
                len(self.memory.entity_history),
                len(self.memory.short_term_messages),
            )
        except Exception:
            logger.exception(f"[user_id={self.user_id}] 记忆加载失败")

    # ===获取所有子agent名片，返回列表[{card}]===✅
    def _get_agent_cards(self) -> list:
        """
        作用: 获取所有子Agent名片，组装为标准字典列表
        入参: 无（使用 self._network）
        出参: list[dict] - [{"name","skills","description","url","status"}, ...]
        步骤: 1) 遍历网络中所有agent 2) 提取名片信息组装字典
        边界: 无
        """
        cards = []
        for agent_name in self._network.agents.keys():
            agent_card = self._network.get_agent_card(agent_name)
            cards.append({
                "name": agent_name,
                "skills": [
                    f"{s.name}: {s.description}"
                    for s in agent_card.skills
                ],
                "description": agent_card.description,
                "url": agent_card.url,
                "status": "在线",
            })
        return cards

    # ===本地 agent：LLM直接生成 [当前仅有attraction景点推荐]=== ✅
    async def _local_agent(self, user_input: str, intent='attraction'):
        """
        作用: 本地LLM直接生成内容（不走远程A2A），当前仅支持景点推荐
        入参: user_input(str) - 用户查询, intent(str) - 意图标识（默认"attraction"）
        出参: str - LLM生成的文本内容
        步骤: 1) 匹配intent 2) 构建prompt|llm链 3) ainvoke获取结果
        边界: 不支持的intent返回"暂不支持此意图。"
        """
        if intent == "attraction":
            chain = SmartVoyagePrompts.attraction_prompt() | self.llm
            result = await chain.ainvoke({"query": user_input})
            return result.content.strip()
        return "暂不支持此意图。"

    # ===意图识别 agent=== ✅
    async def _intent_agent(self, user_input: str):
        """
        ┌─ 作用 ─────────────────────────────────────────────┐
        │ 意图识别：调用LLM分析用户输入，识别意图并改写查询    │
        └────────────────────────────────────────────────────┘

        ┌─ 入参 ─────────────────────────────────────────────┐
        │ user_input (str): 用户本次输入文本                  │
        └────────────────────────────────────────────────────┘

        ┌─ 出参 ─────────────────────────────────────────────┐
        │ tuple: (                                            │
        │   intents: list[str] - 意图标识列表                 │
        │     如 ["query weather", "query flight tickets"]    │
        │   user_queries: dict - {意图: 改写后的查询}          │
        │   follow_up_message: str - 追问消息（无追问则为""） │
        │ )                                                   │
        └────────────────────────────────────────────────────┘

        ┌─ 逻辑步骤 ─────────────────────────────────────────┐
        │ 1) 构建 intent_prompt|llm 链                       │
        │ 2) 注入6个模板变量（工具清单/意图映射/历史/偏好等）  │
        │ 3) ainvoke 调用 LLM 获取 JSON                      │
        │ 4) 清洗 LLM 输出（去除 ```json 标记）               │
        │ 5) json.loads 解析为字典，提取三个字段返回           │
        └────────────────────────────────────────────────────┘

        ┌─ 边界与异常 ───────────────────────────────────────┐
        │ 失败: LLM输出非JSON时 json.loads 会抛异常           │
        │       （由上层 chat() 的 try/except 捕获）          │
        │ 空值: intents为空列表时上层走"暂无结果"分支          │
        └────────────────────────────────────────────────────┘
        """
        # 构建意图识别链(查询改写、用户的一个提问可能改为多个提问，以及对应的意图标识)
        chain = SmartVoyagePrompts.intent_prompt() | self.llm
        current_date = datetime.now(pytz.timezone('Asia/Shanghai')).strftime('%Y-%m-%d')
        # 推理获取结果
        intent_response = (await chain.ainvoke({
            "available_tools": self._available_tools_text,  # 子代理详细描述文本
            "intent_info": self._intent_info_text, # 意图标识（skill名称→描述，辅助意图匹配
            "conversation_history": self.memory.get_short_term_text(), # 短期对话记忆文本
            "query": user_input, # 当前用户输入
            "current_date": current_date, # 当前日期
            "user_profile": self.memory.get_profile_text(), # 用户偏好文本
            # 当前任务上下文（任务参数）
            "task_context": json.dumps(self.memory.current_task, ensure_ascii=False),
        })).content.strip()
        logger.info(f"[意图识别][user_id={self.user_id}] llm原始输出: {intent_response}")
        # 防备llm输出非json，去除json标记 ```json【正文】```
        intent_response = re.sub(r'^```json\s*|\s*```$', '', intent_response).strip()
        # 意图识别结果转字典
        intent_output = json.loads(intent_response)
        # 获取意图标识构成的 list
        intents = intent_output.get("intents", [])
        # 获取用户输入的改写字典 ，提示词中的 {} 要双写 {{}}
        # {"intent1": "user_query1", "intent2": "user_query2"}
        user_queries = intent_output.get("user_queries", {})
        # 获取大模型的追问字符串
        follow_up_message = intent_output.get("follow_up_message", "")
        logger.info(f"[意图识别][user_id={self.user_id}] "
                    f"[意图解析: {intents}] [查询改写: {user_queries}] [追问: {follow_up_message}]")
        # 返回意图标识列表、用户输入的改写字典、大模型追问字符串
        return intents, user_queries, follow_up_message

    # === 规划/反思（统一）=== ✅
    async def _plan_or_reflect(self, intents: list, user_queries: dict, observations: str = "") -> list:
        """
        ┌─ 作用 ─────────────────────────────────────────────┐
        │ 统一规划/反思：observations为空→首次规划，有内容→反思    │
        └────────────────────────────────────────────────────┘

        ┌─ 入参 ─────────────────────────────────────────────┐
        │ intents (list): 意图标识列表                        │
        │ user_queries (dict): {意图: 改写后查询}             │
        │ observations (str): 已完成步骤结果文本，默认空=首次  │
        └────────────────────────────────────────────────────┘

        ┌─ 出参 ─────────────────────────────────────────────┐
        │ list[dict]: [{"step","action","intent","depends_on"}, ...] │
        │ 空列表表示信息齐全、无需追加步骤                    │
        └────────────────────────────────────────────────────┘

        ┌─ 逻辑步骤 ─────────────────────────────────────────┐
        │ 1) 构建 reflect_plan_prompt|llm 链                 │
        │ 2) 注入5个模板变量                                  │
        │ 3) ainvoke + 清洗JSON标记 + json.loads 解析返回      │
        └────────────────────────────────────────────────────┘

        ┌─ 边界与异常 ───────────────────────────────────────┐
        │ 失败: LLM输出非JSON时 json.loads 抛异常             │
        │       （由上层 _react_loop 或 chat 捕获）           │
        └────────────────────────────────────────────────────┘
        """
        chain = SmartVoyagePrompts.reflect_plan_prompt() | self.llm
        raw = (await chain.ainvoke({
            "conversation_history": self.memory.get_short_term_text(), # 短期对话记忆文本
            "query": self.messages[-1]["content"] if self.messages else "", # 当前用户输入
            "intents": json.dumps(intents, ensure_ascii=False), # 意图标识列表转为json字符串
            "user_queries": json.dumps(user_queries, ensure_ascii=False), # 改写后查询转为json字符串
            "observations": observations, # 观察结果（已完成步骤的结果）文本
        })).content.strip()
        logger.info(f"[规划/反思][user_id={self.user_id}] 响应: {raw}")
        raw = re.sub(r'^```json\s*|\s*```$', '', raw).strip()
        return json.loads(raw)

    # === 执行单一意图 === ✅
    async def _run_single_intent(self, intent: str, query_str: str) -> str:
        """
        ┌─ 作用 ─────────────────────────────────────────────┐
        │ 统一执行单一意图：路由到本地LLM或远程A2A子Agent      │
        │ A2A结果再用config中的summary_prompt让本地LLM总结    │
        └────────────────────────────────────────────────────┘

        ┌─ 入参 ─────────────────────────────────────────────┐
        │ intent (str): 意图标识（如"query weather"）         │
        │ query_str (str): 改写后的用户查询                   │
        └────────────────────────────────────────────────────┘

        ┌─ 出参 ─────────────────────────────────────────────┐
        │ str: 最终处理后的回复文本                            │
        └────────────────────────────────────────────────────┘

        ┌─ 逻辑步骤 ─────────────────────────────────────────┐
        │ 1) 更新长期记忆 + 任务上下文                        │
        │ 2) 通过 intent_agentname_dict 查找归属Agent         │
        │ 3) __local__ → _local_agent 本地LLM处理             │
        │ 4) 其他 → 构造A2A Task，send_task_async 远程调用    │
        │    （asyncio.wait_for timeout=150秒 > A2A的120秒）  │
        │ 5) 根据任务状态提取结果（completed/input_required） │
        │ 6) 用config中的summary_prompt + 本地LLM总结结果     │
        └────────────────────────────────────────────────────┘

        ┌─ 边界与异常 ───────────────────────────────────────┐
        │ 空值: intent不在映射表中 → 返回"暂不支持此意图。"   │
        │ 失败: A2A调用异常 → except捕获，返回"暂不支持"      │
        │ 超时: wait_for 150秒超时 → asyncio.TimeoutError     │
        │       被 except Exception 捕获                      │
        │ 追问: 子Agent返回input_required → 透传追问文本      │
        └────────────────────────────────────────────────────┘
        """
        # 更新长期记忆
        self.memory.update_entities(intent, query_str)
        self.memory.update_task_context({"type": intent, "query": query_str})

        # 通过意图标识获取子代理名称
        agent_name = self.intent_agentname_dict.get(intent, None)
        if agent_name is None:
            return '暂不支持此意图。'

        # ── 本地agent直接处理（如attraction景点推荐） ──
        if agent_name == "__local__":
            # 调用本地agent并返回结果
            return await self._local_agent(query_str, intent)

        # ── A2A远程调用agent ──
        agent = self._network.get_agent(agent_name) # 获取agent对象
        # 构造 Task 对象
        msg = Message(content=TextContent(text=query_str), role=MessageRole.USER)
        task = Task(id="task-" + str(uuid.uuid4()), message=msg.to_dict())

        try:
            # 创建协程并执行：向 agent（a2a server）发送任务，并获取结果
            # 该协程任务总时长为150秒，超时就报错
            # ⚠️ 必须大于 A2AClient 的 timeout=120 秒，否则外层先切断，内层还没返回
            raw_response = await asyncio.wait_for(
                agent.send_task_async(task), timeout=150)
            logger.info(f"[执行单意图{intent}][user_id={self.user_id}] "
                        f"Agent-{agent_name}的原始响应: {raw_response}")
            # 根据agent返回的任务状态 构造返回结果
            if raw_response.status.state == 'completed' and raw_response.artifacts:
                # 任务完成 → 返回从任务成果中获取的结果
                agent_result = raw_response.artifacts[0]['parts'][0]['text']
            elif raw_response.status.state == 'input-required':
                # 追问状态 → 返回追问消息
                agent_result = raw_response.status.message['content']['text']
            else: # 其他情况 → 直接返回 '暂不支持此意图。'
                return '暂不支持此意图。'

            # 从配置中获取该 agent 的自定义总结提示词模板
            prompt_tpl = self.a2aprompt.get(agent_name, None)
            # 构造总结链，使用子agent在配置文件中的提示词
            # 子代理的 prompt 管"怎么查"，配置里的 prompt 管"怎么说"
            sum_chain = ChatPromptTemplate.from_template(prompt_tpl) | self.llm
            # 本地llm对子agent的结果进行总结
            result = await sum_chain.ainvoke({
                "query": query_str,
                "raw_response": agent_result
            })
            return result.content.strip()

        except Exception:
            logger.exception(f"[执行单意图{intent}][user_id={self.user_id}] "
                             f"Agent-{agent_name} 调用异常")
            return '暂不支持此意图。'

    # === ReAct执行一个步骤：调用_run_single_intent === ✅
    async def _execute_step(self, step: dict, user_queries: dict) -> str:
        """
        作用: ReAct单步执行：从步骤字典提取意图，调用_run_single_intent
        入参: step(dict) - {"intent","action","depends_on",...}, user_queries(dict) - {意图:改写查询}
        出参: str - 步骤执行结果文本
        步骤: 1) 从step取intent 2) 从user_queries取改写查询 3) 调_run_single_intent
        边界: intent不在user_queries中 → 降级用最后一条消息
        """
        intent = step.get("intent", "") # 意图标识
        # 从用户输入的改写中获取用户输入（此时只有一个输入改写）
        # 用户输入的改写：{"intent1": "user_query1", "intent2": "user_query2"}
        # 如果找不到，则使用用户最后一次输入，或者空字符串
        query_str = user_queries.get(
            intent,
            self.messages[-1]["content"] if self.messages else ""
        )
        logger.info(f"[ReAct执行][user_id={self.user_id}] "
                    f"当前步骤: {step.get('action', '')} → {intent}")
        # 执行单意图并返回结果
        ret_str = await self._run_single_intent(intent, query_str)
        return ret_str

    # === ReAct执行所有步骤组：调用ReAct单步执行 === ✅
    async def _execute_all_stepgroups(self, steps: list, user_queries: dict) -> list:
        """
        ┌─ 作用 ─────────────────────────────────────────────┐
        │ 按依赖分组执行步骤：组内并行，组间串行              │
        └────────────────────────────────────────────────────┘

        ┌─ 入参 ─────────────────────────────────────────────┐
        │ steps (list[dict]): 步骤列表，每个含                 │
        │   {step, action, intent, depends_on}                │
        │ user_queries (dict): {意图: 改写后查询}             │
        └────────────────────────────────────────────────────┘

        ┌─ 出参 ─────────────────────────────────────────────┐
        │ list[dict]: [{"step","description","result"}, ...]  │
        └────────────────────────────────────────────────────┘

        ┌─ 逻辑步骤 ─────────────────────────────────────────┐
        │ 1) 按 depends_on 分组 → OrderedDict 按key升序排列   │
        │ 2) 逐组遍历：每组内用 asyncio.gather 并发执行        │
        │ 3) 收集每步结果，异常转为"执行失败：{err}"文本       │
        └────────────────────────────────────────────────────┘

        ┌─ 边界与异常 ───────────────────────────────────────┐
        │ 失败: gather(return_exceptions=True) 单步异常不中断 │
        │       其他步骤，异常信息作为该步result返回           │
        │ 幂等: 步骤执行有副作用（A2A调用），不保证幂等        │
        └────────────────────────────────────────────────────┘
        """
        dep_groups = {}
        # 遍历步骤列表，把步骤字典添加到依赖编号对应的列表中
        for step_dict in steps:
            # 取出步骤的依赖编号 depends_on
            depends_on = step_dict.get("depends_on", 0)
            # 如果依赖序号不存在，则创建一个空列表
            if depends_on not in dep_groups.keys():
                dep_groups[depends_on] = []
            # 添加步骤到依赖编号对应的步骤列表中
            dep_groups[depends_on].append(step_dict)
        # 利用OrderedDict有序字典锁住排序后的顺序（有序字典：插入的顺序）
        # sorted(dep_groups.items()) 按 key排序、默认升序
        dep_groups = OrderedDict(sorted(dep_groups.items()))
        # 取出有序的步骤组，放到列表中
        step_group_list = list(dep_groups.values())
        '''step_group_list = [
            [   # 第1组：depends_on=0 的步骤（无依赖，并行跑）
                {"step": 1, "action": "查天气",   "intent": "query weather",        "depends_on": 0},
                {"step": 2, "action": "订机票",   "intent": "order flight tickets", "depends_on": 0},
            ],
            [   # 第2组：depends_on=1 的步骤（依赖step1，等第1组跑完再跑）
                {"step": 3, "action": "推荐景点", "intent": "attraction",           "depends_on": 1},
            ]
        ]'''

        step_results = [] # 存放完整步骤结果：{步骤序号，步骤描述，步骤结果}
        # 按依赖序号的顺序进行遍历，遍历每一个步骤组
        for step_list in step_group_list:
            '''这里是有可能只有一个step_dict步骤的！
            用户说："帮我查北京到上海的机票，也看看火车票"
            意图识别出 2 个：["query flight tickets", "query train tickets"]
            但大模型planner一看：都是查票、都归TicketAssistant管，于是返回：
            {"step": 1, "action": "查询北京到上海的机票和火车票", 
            "intent": "query flight tickets", "depends_on": 0}
            '''
            logger.info(f"[ReAct loop][user_id={self.user_id}] "
                        f"并行{len(step_list)}个步骤")
            # 构造并行任务列表
            # _execute_step是异步函数 这里还没有(await)执行
            group_step_lst = [self._execute_step(s, user_queries)
                              for s in step_list]
            # group_step_lst = [
            #     self._execute_step(s1, user_queries),
            #     self._execute_step(s2, user_queries),
            #     ...
            # ]
            # 同时（并发）启动多个异步任务，并等待它们全部完成后再收集结果
            # return_exceptions=True 某个任务报错，不中断其他任务
            # ret_list=[任务1的返回值, 任务2的返回值] ←列表中元素都是字符串
            ret_list = await asyncio.gather(*group_step_lst, return_exceptions=True)
            # ret_list = await asyncio.gather(
            #     self._execute_step(s1, user_queries),
            #     self._execute_step(s2, user_queries),
            #     ....,
            #     return_exceptions=True
            # )

            # 同时遍历步骤列表和结果列表
            # zip(step_list, ret_list)让它俩按下标匹配在一起
            for step, result in zip(step_list, ret_list):
                sn = step.get("step", 0) # 步骤序号
                sd = step.get("description", step.get("action", "")) # 步骤action
                # 如果步骤执行异常，则将异常信息作为结果
                if isinstance(result, Exception):
                    result = f"执行失败：{result}"
                # 添加步骤执行结果字典到列表中
                step_results.append(
                    # 步骤序号，步骤描述，步骤结果
                    {"step": sn, "description": sd, "result": result})
        logger.info(f"[ReAct execute_plan][user_id={self.user_id}] "
                    f"所有步骤执行完毕: {step_results}")
        # 返回步骤结果列表
        return step_results

    # === ReAct循环 === ✅
    async def _react_loop(self, steps: list, intents: list, user_queries: dict) -> str:
        """
        ┌─ 作用 ─────────────────────────────────────────────┐
        │ ReAct循环：执行步骤 → 反思 → 补规划 → 再执行       │
        │ 最多3轮，所有步骤互相独立时跳过反思直接汇总         │
        └────────────────────────────────────────────────────┘

        ┌─ 入参 ─────────────────────────────────────────────┐
        │ steps (list[dict]): 首次规划的步骤列表              │
        │ intents (list[str]): 意图标识列表（反思时传给LLM）  │
        │ user_queries (dict): {意图: 改写后查询}             │
        └────────────────────────────────────────────────────┘

        ┌─ 出参 ─────────────────────────────────────────────┐
        │ str: 最终汇总回复文本（单结果直接返回，多结果LLM汇总）│
        └────────────────────────────────────────────────────┘

        ┌─ 逻辑步骤 ─────────────────────────────────────────┐
        │ 1) 执行当前步骤组（_execute_all_stepgroups）         │
        │ 2) 优化：depends_on全为0 → 跳过反思直接汇总         │
        │ 3) 拼接所有累积结果为obs_text                       │
        │ 4) 反思（_plan_or_reflect）→ 新steps为空则结束      │
        │ 5) 循环1-4，最多max_rounds=3轮                      │
        │ 6) 汇总：无结果→"暂无结果"，单结果→直返，           │
        │    多结果→react_summary_prompt+LLM整合              │
        └────────────────────────────────────────────────────┘

        ┌─ 边界与异常 ───────────────────────────────────────┐
        │ 空值: all_results为空 → 返回"暂无结果"              │
        │ 单结果: 直接返回，不走LLM汇总（省一次LLM调用）      │
        │ 重试: 最多3轮反思，防止无限循环                     │
        └────────────────────────────────────────────────────┘
        """
        max_rounds = 3 # 最多三轮 反思-执行
        cur_rounds = 1 # 当前轮数
        '''放外边是所有轮次的累积结果（反思时能看到之前所有步骤的执行情况）
        放里边每轮只看到当轮的，反思就失去了上下文，可能重复规划已完成的步骤'''
        all_results = [] # 存放所有步骤结果，一定要放外边！

        # TODO react循环的流程：执行↔️反思（任务规划）
        while steps and cur_rounds <= max_rounds: # 有步骤 且 3轮及以内
            # 记录本轮步骤是否全部无依赖（用于跳过无效反思）
            all_independent = all(s.get("depends_on", 0) == 0 for s in steps)

            # 执行当前步骤，并把结果添加到步骤结果列表中
            step_results = await self._execute_all_stepgroups(steps, user_queries)
            all_results.extend(step_results)

            # 优化：所有步骤互相独立（depends_on全为0），第一轮已全部执行完毕，无需反思
            if all_independent:
                logger.info(f"[ReAct loop][user_id={self.user_id}] "
                            f"所有步骤互相独立，跳过反思，直接汇总")
                break

            # 构造当前步骤执行完毕的观察结果字符串，用于反思提示词模板注入
            obs_text = "\n".join(
                f"步骤{s['step']}({s['description']}): {s['result']}"
                for s in all_results
            )
            # 反思+规划：LLM 判断是否需要追加步骤
            steps = await self._plan_or_reflect(intents, user_queries, obs_text)

            logger.info(f"[ReAct loop][user_id={self.user_id}] "
                        f"第{cur_rounds}轮执行完毕，反思后新规划：{steps}")
            if not steps:
                break # 步骤列表为空，反思结束
            cur_rounds += 1 # 反思轮数加 1

        # 最终结果：三分支
        if not all_results:  # 1. 无结果
            return '暂无结果'
        if len(all_results) == 1:  # 2. 只有1个结果直接返回
            return all_results[0]["result"]
        # 3. 多个结果
        # 拼接多结果字符串，用于总结提示词模板注入
        text = "\n".join(
            f"步骤{s['step']}({s['description']}): {s['result']}"
            for s in all_results
        )
        # 构造总结链
        sum_chain = SmartVoyagePrompts.react_summary_prompt() | self.llm
        # 进行总结推理，并返回
        result = await sum_chain.ainvoke({
            "query": self.messages[-1]["content"] if self.messages else "",
            "all_observations": text,
        })
        return result.content.strip()

    # ===执行入口=== ✅
    async def chat(self, user_input: str) -> str:
        """
        ┌─ 作用 ─────────────────────────────────────────────┐
        │ 对外标准异步对话入口：意图识别 → 路由 → 执行 → 返回 │
        └────────────────────────────────────────────────────┘

        ┌─ 入参 ─────────────────────────────────────────────┐
        │ user_input (str): 用户本次输入文本                  │
        └────────────────────────────────────────────────────┘

        ┌─ 出参 ─────────────────────────────────────────────┐
        │ str: 最终回复文本（正常回复/追问/错误信息）          │
        └────────────────────────────────────────────────────┘

        ┌─ 逻辑步骤 ─────────────────────────────────────────┐
        │ 1) 用户输入写入记忆（MySQL + 内存）                  │
        │ 2) _intent_agent 意图识别                            │
        │ 3) 分支：out_of_scope/follow_up → 直接返回追问      │
        │ 4) 分支：单意图 → _run_single_intent 直接执行       │
        │ 5) 分支：多意图 → _plan_or_reflect 规划              │
        │              → _react_loop 执行+反思循环             │
        │ 6) 助手回复写入记忆，返回结果                        │
        └────────────────────────────────────────────────────┘

        ┌─ 边界与异常 ───────────────────────────────────────┐
        │ 空值: user_input为空串 → LLM正常处理（不会报错）    │
        │ 失败: 整体 try/except 捕获，返回错误信息并写入记忆  │
        │ 幂等: 每次调用都会写入记忆，重复调用产生重复记录    │
        │ 资源: 记忆写入是追加模式，连接由MySQLManager管理    │
        └────────────────────────────────────────────────────┘
        """
        # 用户输入添加到记忆中
        self.memory.add_message("user", user_input)
        self.messages.append({"role": "user", "content": user_input})
        self.conversation_history += f"\nUser: {user_input}"

        try:
            # 意图识别 返回意图标识列表、用户输入的改写字典、大模型追问字符串
            intents, user_queries, follow_up_message = await self._intent_agent(user_input)
            # 如果超出意图识别范围
            if "out_of_scope" in intents or follow_up_message:
                # 大模型的追问 添加到记忆中
                self.memory.add_message("assistant", follow_up_message)
                self.conversation_history += f"\nAssistant: {follow_up_message}"
                self.messages.append({"role": "assistant", "content": follow_up_message})
                logger.info(f"[AI response][user_id={self.user_id}] ："
                            f"{follow_up_message}")
                # 大模型的追问作为本次问答的回复结果
                return follow_up_message

            # 判断 单一意图 or 多个意图
            if len(intents) <= 1:
                # 单一意图 用户输入的改写只有一个
                qs = user_queries.get(intents[0], {}) # 用户输入的改写
                # 执行单一意图
                response = await self._run_single_intent(intents[0], qs)

            else: # 多个意图
                # 首次规划（observations 为空）
                plan = await self._plan_or_reflect(intents, user_queries)
                '''reflect_plan_prompt 直接返回 steps 数组：
                plan = [
                    {
                    "step": 1,  # 步骤序号（从1开始）
                    "action": "查询天气", # 具体动作（如"调用WeatherQueryAssistant查询北京天气"）
                    "intent": "意图标识", 
                    "depends_on": 0 # 依赖的前置步骤序号（无依赖则为0）
                    }, 
                    ...
                ] '''

                # 执行 ReAct 循环（传入 intents 用于反思阶段）
                response = await self._react_loop(plan, intents, user_queries)

            # assistant的输出 添加到记忆中
            self.memory.add_message("assistant", response)
            self.conversation_history += f"\nAssistant: {response}"
            self.messages.append({"role": "assistant", "content": response})
            logger.info(f"[AI response][user_id={self.user_id}] ："
                        f"{follow_up_message}")
            return response # 返回结果

        except Exception:
            err_msg = f"[AI response][user_id={self.user_id}] ：FAIL"
            self.memory.add_message("assistant", err_msg)
            self.messages.append({"role": "assistant", "content": err_msg})
            logger.exception(err_msg)
            return err_msg

