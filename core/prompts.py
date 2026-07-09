""" 核心推理配套提示词模板
1. 意图识别：intent_prompt
    —— 识别用户想做什么
2. 内容生成：attraction_prompt
    —— 直接生成景点推荐
3. 规划/反思：reflect_plan_prompt
    —— 首次规划（observations 为空）或反思补规划（有执行结果）
4. ReAct总结：react_summary_prompt
    —— 最终汇总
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
        意图识别提示模板 —— 让大模型分析用户输入，判断用户想做什么
        输入变量：
            - available_tools: 当前可用子代理及工具列表
            - intent_info: 意图标识→释义映射（如"weather: 解析自然语言查询天气..."），辅助LLM匹配意图
            - user_profile: 用户偏好（如"二等座"、"经济舱"）
            - task_context: 当前任务上下文（如之前查过什么）
            - conversation_history: 对话历史（最近几轮对话）
            - query: 用户本次输入
        输出格式（JSON）：
            {
                "intents": ["query weather", "query flight tickets"], # 识别到的意图列表
                "user_queries": {"query weather": "...", ...}, # 改写后的查询（可能结合历史补充信息）
                "follow_up_message": ""  # 追问消息（意图不明确时使用）
            }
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
""")

    # ==================== 内容生成 ====================
    @staticmethod
    def attraction_prompt():
        """
        景点推荐提示模板 —— 让大模型直接生成景点推荐内容
        输入变量：
            - query: 用户查询（如"推荐几个北京景点"）
        特点：
            景点推荐不需要调用外部 agent，大模型本身就有足够的知识来生成推荐。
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
        ReAct 最终汇总提示模板 —— 将所有步骤的结果整合成一条连贯回复
        输入变量：
            - query: 用户原始输入
            - all_observations: 所有步骤的执行结果
        使用场景：
            当 ReAct 循环中执行了多个步骤（如查机票 + 查天气 + 推荐景点），
            不能简单地把三个结果拼在一起返回，需要用这个 prompt 让大模型
            整合成一条连贯、通顺的回复。
        示例：
            输入：步骤1(查机票): 机票暂不可用
                 步骤2(查天气): 未找到数据
                 步骤3(推荐景点): 外滩、迪士尼...
            输出："您好！目前机票查询暂时遇到技术问题...不过我可以为您推荐上海的热门景点：外滩、迪士尼..."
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
