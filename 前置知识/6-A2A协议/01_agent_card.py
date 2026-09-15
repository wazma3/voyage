# 6.3.1 AgentCard - 智能体名片
# a2a-sdk: AgentCard 是 Server Agent 的名片
# Client Agent 通过获取 AgentCard 了解 Server Agent 的能力

from a2a.types import AgentCard, AgentSkill, AgentCapabilities

# 定义技能
weather_skill = AgentSkill(
    id="query_weather",
    name="query weather",
    description="查询指定城市的天气",
    examples=["北京今天天气"],
)

# 创建智能体名片
agent_card = AgentCard(
    name="WeatherAgent",                          # 名称
    description="一个可以查询天气的智能体",          # 描述
    capabilities=AgentCapabilities(streaming=False),  # 能力配置
    skills=[weather_skill],                       # 技能列表
    default_input_modes=["text/plain"],           # 输入格式
    default_output_modes=["text/plain"],          # 输出格式
)

print(agent_card)
