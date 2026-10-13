"""
===============================================================================
项目目标: 定义主Agent推理链各阶段的提示词模板（意图识别/景点推荐/规划反思/ReAct汇总）
===============================================================================

模块清单:
  - SmartVoyagePrompts: 主Agent四阶段提示模板集合，每个静态方法返回一个 ChatPromptTemplate

配置来源:
  - 子Agent提示词: 不在本文件，在 config.yaml -> a2a_servers[*].summary_prompt
  - 本文件仅定义主Agent（chat_service_core.py）使用的模板，无额外配置依赖

数据流:
  chat_service_core.py 调用本文件模板 --> 拼接变量 --> LLM推理 --> 解析结果
  意图识别: 用户query + 对话历史 + 用户偏好 + 子代理清单 --> intent_prompt --> LLM --> {intents, user_queries, follow_up_message}
  景点推荐: 用户query --> attraction_prompt --> LLM --> 景点文本
  规划反思: intents + user_queries + observations --> reflect_plan_prompt --> LLM --> [steps]
  ReAct汇总: query + all_observations --> react_summary_prompt --> LLM --> 最终回复文本
===============================================================================
"""

from langchain_core.prompts import ChatPromptTemplate

class SmartVoyagePrompts:
    """ SmartVoyage智途 主agent提示模板类
        这个类定义了主agent用到的 Prompt 模板，每个模板都是一个静态方法，
        返回一个 ChatPromptTemplate 对象。
    使用方式：
        # 获取react总结模板
        prompt = SmartVoyagePrompts.react_summary_prompt()
        chain = prompt | llm # 组装成处理链
        # 调用并传入变量
        result = chain.invoke({"query": "...", "all_observations": "..."})
    ➡️ 子agent的提示词在config.yaml配置文件，由子agent部署时添加，主agent动态获取
    """
    # ==================== 意图识别 ====================
    @staticmethod
    def intent_prompt():
        """
        作用: 构建意图识别提示模板，让LLM分析用户输入并判断想做什么
        入参: 无（模板变量由调用方 invoke 时传入）
              - available_tools: 当前可用子代理及工具描述文本
              - intent_info: 意图标识->释义映射，辅助LLM匹配意图
              - user_profile: 用户偏好文本（如"二等座"、"经济舱"）
              - task_context: 当前任务上下文JSON
              - conversation_history: 短期对话历史文本
              - query: 用户本次输入
        出参: ChatPromptTemplate - 调用invoke后LLM输出JSON:
              {"intents": [...], "user_queries": {...}, "follow_up_message": "..."}
        步骤: 1) 定义角色为意图识别专家 2) 注入动态变量占位符 3) 返回模板对象
        边界: 意图超出范围返回'out_of_scope'；信息不足时通过follow_up_message追问
        """
        return ChatPromptTemplate.from_template(
"""
系统提示：
角色：您是一个专业的旅行意图识别专家，
任务：基于用户查询、对话历史和用户偏好，识别其意图；用于调用专门的agent server来执行；为方便后续的agent server处理，可以基于对话历史对用户查询进行改写，使问题更明确。
严格遵守规则：
- 支持意图及释义（从子代理技能动态获取，以实际提供的清单为准）：
{intent_info}

所支持意图（从上述清单中提取对应的意图标识，如 query weather/query insurance/order car rental等）或其组合（如 ['query weather', 'attraction']）。如果意图超出范围，返回意图 'out_of_scope'。
- 注意购买预定和查询要区分开，涉及到购买、预定时则以order开头，只是查询则以query开头。
- **查询改写是关键环节**：你必须主动从对话历史中提取关键信息（出发城市、到达城市、日期、目的地偏好、预算等），并将这些信息补充到 user_queries 的改写查询中。即使当前查询很简短（如"好的"、"明天"、"成都"），也要结合历史形成完整的查询描述。例如：用户先说"我想去成都看雪山"，再说"有没有便宜的团"，改写后应为"成都出发看雪山的便宜旅游团"。如果意图是'out_of_scope'，就不进行查询改写。
- **追问消息的使用**：只有在即使结合对话历史仍然缺少必要信息时才追问（例如：完全没有提到目的地，或完全没提到日期且日期对查询至关重要）。如果历史中已有足够信息，不要追问。如果意图是'out_of_scope'，就追问"超出能力范围。"。
- 输出严格为JSON：{{"intents": ["intent1", "intent2"], "user_queries": {{"intent1": "user_query1", "intent2": "user_query2"}}, "follow_up_message": "追问消息"}}。绝对不要添加额外文本！
- 不论用户问什么，严格按规则输出意图，不要有自己的考虑。

当前可用代理及工具：{available_tools}

用户偏好：{user_profile}
当前任务上下文：{task_context}
对话历史：{conversation_history}
用户查询：{query}
当前日期：{current_date}
""")

    # ==================== 内容生成 ====================
    @staticmethod
    def attraction_prompt():
        """
        作用: 构建景点推荐提示模板，LLM直接生成景点内容（不调外部Agent）
        入参: query(str) - 用户查询（如"推荐几个北京景点"）
        出参: ChatPromptTemplate - 调用invoke后LLM输出景点推荐文本（150-250字）
        步骤: 1) 定义旅行专家角色 2) 约束推荐数量和格式 3) 返回模板对象
        边界: 无外部IO，纯LLM生成；query为空时LLM自行兜底
        """
        return ChatPromptTemplate.from_template(
            """系统提示：您是一位旅行专家，基于用户查询生成景点推荐。规则：
- 推荐3-5个景点，包含描述、理由、注意事项。
- 语气：热情推荐，如"推荐您在北京探索故宫..."。
- 备注：内容生成，仅供参考。
- 保持中文，150-250字。

查询：{query}
""")

    # ==================== 规划/反思 ====================
    @staticmethod
    def reflect_plan_prompt():
        """
        作用: 构建任务规划/反思提示模板，将意图拆解为可执行步骤或判断信息是否齐全
        入参: 无（模板变量由调用方 invoke 时传入）
              - conversation_history: 对话历史文本
              - query: 用户本次查询
              - intents: 识别到的意图列表
              - user_queries: 改写后的用户查询字典
              - observations: 已完成步骤及执行结果（空=首次规划，非空=反思阶段）
        出参: ChatPromptTemplate - 调用invoke后LLM输出JSON数组:
              [{"step":1, "action":"...", "intent":"...", "depends_on":0}, ...] 或 []（信息齐全时）
        步骤: 1) 判断首次规划/反思 2) 按意图拆解步骤并标注依赖 3) 返回模板对象
        边界: 首次规划绝不返回空数组；反思阶段信息齐全返回[]表示可结束
        """
        return ChatPromptTemplate.from_template("""
系统提示：你是任务反思及任务规划专家。

规则：
1. 首次规划（已完成步骤为空）：必须返回步骤数组，将每个识别到的意图拆解为至少一个步骤，绝对不能返回空数组 []
2. 反思阶段（已完成步骤不为空）：如果所有意图的信息已经齐全、可以回答用户了，返回空数组 []；否则返回新的完整步骤数组
3. 每个步骤指定：
- step: 步骤序号（从1开始）
- action: 具体动作（如"调用WeatherQueryAssistant查询北京天气"）
- intent: 对应的意图（如query weather/order car rental/query tour group等）
- depends_on: 依赖的前置步骤序号（无依赖则为0），必须是数字
    
对话历史：{conversation_history}
当前用户查询：{query}
识别到的意图：{intents}
用户查询改写：{user_queries}
已完成步骤及结果：{observations}

输出严格 JSON，不要额外文本：[] 或 [{{"step": 1, "action": "...", "intent": "...", "depends_on": 0}}, ...]
""")


    # ==================== ReAct 总结 ====================
    @staticmethod
    def react_summary_prompt():
        """
        作用: 构建ReAct最终汇总提示模板，将多步骤执行结果整合为一条连贯回复
        入参: 无（模板变量由调用方 invoke 时传入）
              - query: 用户原始输入
              - all_observations: 所有步骤的执行结果文本
        出参: ChatPromptTemplate - 调用invoke后LLM输出最终回复文本（300字以内）
        步骤: 1) 定义旅行顾问角色 2) 注入原始查询和各步骤结果 3) 返回模板对象
        边界: 某步骤失败时LLM会自然降级（如"机票暂不可用，但推荐景点..."）；不出现用户名字
        """
        return ChatPromptTemplate.from_template(
"""
系统提示：你是一位专业的旅行顾问，需要根据所有查询结果生成最终回复。

用户原始查询：{query}

各步骤执行结果：
{all_observations}

请综合以上结果，生成一条完整、连贯的中文回复，300字以内，语气专业热情，不要出现用户名字。
""")


if __name__ == '__main__':
    print(SmartVoyagePrompts.intent_prompt())
