"""
Voyage智途 - 底层核心逻辑模块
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
        # 动态获取 子agent 提示词
        self.a2aprompt = self._get_a2aprompt(cfg)

        # self.intent_agentname_dict ⬇️
        # skill名称（意图标识） → 归属Agent名称（意图识别、路由用）
        # self._intent_info_text ⬇️
        # 构造意图识别提示词所需的文本：skill名（意图标识） → 描述
        self.intent_agentname_dict, self._intent_info_text = (
            self._load_intent_info())

        # 生成所有子Agent、工具及描述文本，用于提示词
        self._available_tools_text = self._get_available_tools()

        logger.info(f'agent_network：skill→agent 映射：'
                    f'{self.intent_agentname_dict}')

        # ========== 记忆模块 ==========
        self.memory = ConversationMemory(user_id=user_id)
        self.messages = []  # 短期对话消息列表 ←从memory中获取
        self.conversation_history = ""  # 拼接式对话文本
        self._load_memory_from_db() # 加载持久化记忆

    # === agent network 动态添加 agent server ===
    def _add_a2aserver(self, cfg):
        """agent network 动态添加 agent server """
        # 遍历获取，逐一添加
        # URL 从 CONFIG 对象读取（DockerConfig 环境变量覆盖后指向正确的容器地址）
        # name 仍从 cfg 读取（Agent 名称不受部署环境影响）
        _svc_config_map = {
            "weather": (CONFIG.A2A_WEATHER_HOST, CONFIG.A2A_WEATHER_PORT),
            "ticket":  (CONFIG.A2A_TICKET_HOST,  CONFIG.A2A_TICKET_PORT),
            "trip":    (CONFIG.A2A_TRIP_HOST,    CONFIG.A2A_TRIP_PORT),
        }
        for key, svc in cfg["a2a_servers"].items():
            host, port = _svc_config_map.get(
                key, (svc["host"], svc["port"])
            )
            a2a_url = f"http://{host}:{port}"
            self._network.add(svc["name"], A2AClient(a2a_url, timeout=120))  # timeout=120秒，覆盖默认30秒，给足LLM+MCP执行时间

    # === 动态获取 子agent的 提示词 ===
    def _get_a2aprompt(self, cfg):
        """获取 子agent的提示词，默认为 None"""
        a2a_prompt = {}
        for _, svc in cfg["a2a_servers"].items():
            a2a_prompt[svc["name"]] = svc.get("prompt", None)
        return a2a_prompt

    # === 获取 意图↔️agent映射字典，意图识别提示词注入文本 ===
    def _load_intent_info(self):
        """从agent_network收集信息，构建意图识别所需的路由映射与提示词数据。
        :return:
        tuple: (
            intent_agentname_dict: dict, 技能名称 -> 归属Agent名称 (用于路由分发)
            _intent_info_text: str, 格式化后的意图描述文本 (用于拼接 Prompt)
        )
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
        # 构造意图识别提示词所需的文本：-skill名（意图标识）: 描述
        intent_lines = []
        for skill_name, skill_desc in skillname_info_dict.items():
            intent_lines.append(f"- {skill_name}: {skill_desc}")
        _intent_info_text = "\n".join(intent_lines)
        # 返回
        return intent_agentname_dict, _intent_info_text

    # ===生成所有子Agent、工具及描述文本，用于提示词===
    def _get_available_tools(self) -> str:
        """生成所有子Agent、工具及描述文本，用于提示词"""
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

    # ===记忆加载===
    def _load_memory_from_db(self):
        """从 MySQL 加载用户偏好、实体、对话历史（私有）
        前两次查询保持连接，最后一次关闭，避免反复连-关-连"""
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

    # ===获取所有子agent名片，返回列表[{card}]===
    def _get_agent_cards(self) -> list:
        """获取所有子agent名片，返回列表[{card}]"""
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

    # ===本地 agent：LLM直接生成 [当前仅有attraction景点推荐]===
    async def _local_agent(self, user_input: str, intent='attraction'):
        """本地 agent: 不进行远程A2A，本地直接处理；当前有：
            attraction：景点推荐
        """
        if intent == "attraction":
            chain = SmartVoyagePrompts.attraction_prompt() | self.llm
            result = await chain.ainvoke({"query": user_input})
            return result.content.strip()
        return "暂不支持此意图。"

    # ===意图识别 agent===
    async def _intent_agent(self, user_input: str):
        """意图识别：根据用户输入，返回意图标识列表、用户输入的改写字典、大模型追问字符串
        用户输入的改写字典：{"intent1": "user_query1", "intent2": "user_query2"}
        每个意图标识对应一个用户输入的改写
        """
        # 构建意图识别链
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

    # === 规划/反思（统一）===
    async def _plan_or_reflect(self, intents: list, user_queries: dict, observations: str = "") -> list:
        """统一规划/反思：observations 为空 → 首次规划，有内容 → 反思+补规划"""
        chain = SmartVoyagePrompts.reflect_plan_prompt() | self.llm
        raw = (await chain.ainvoke({
            "conversation_history": self.memory.get_short_term_text(),
            "query": self.messages[-1]["content"] if self.messages else "",
            "intents": json.dumps(intents, ensure_ascii=False),
            "user_queries": json.dumps(user_queries, ensure_ascii=False),
            "observations": observations,
        })).content.strip()
        logger.info(f"[规划/反思][user_id={self.user_id}] 响应: {raw}")
        raw = re.sub(r'^```json\s*|\s*```$', '', raw).strip()
        return json.loads(raw)

    # === 执行单一意图 ===
    async def _run_single_intent(self, intent: str, query_str: str) -> str:
        """内部统一调用子代理/本地LLM，通过 self.intent 统一分发"""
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

    # === ReAct执行一个步骤：调用_run_single_intent ===
    async def _execute_step(self, step: dict, user_queries: dict) -> str:
        """ ReAct单步执行：调用单意图执行（一个步骤↔️一个意图）"""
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

    # === ReAct执行所有步骤组：调用ReAct单步执行 ===
    async def _execute_all_stepgroups(self, steps: list, user_queries: dict) -> list:
        """按步骤组执行：按依赖分组，组内并行，组间串行
        返回 [{step, description, result}, ...]"""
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
            # 同时（并发）启动多个异步任务，并等待它们全部完成后再收集结果
            # return_exceptions=True 某个任务报错，不中断其他任务
            # ret_list=[任务1的返回值, 任务2的返回值] ←列表中元素都是字符串
            ret_list = await asyncio.gather(*group_step_lst, return_exceptions=True)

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

    # === ReAct循环 ===
    async def _react_loop(self, steps: list, intents: list, user_queries: dict) -> str:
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

    # ===执行入口===
    async def chat(self, user_input: str) -> str:
        """对外标准同步对话入口"""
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

