import os
from langchain_openai import ChatOpenAI
from langchain_core.messages import ToolMessage

from pydantic import BaseModel, Field
"""Pydantic 是一个 Python 三方包，用于数据验证和序列化。
它通过使用 Python 类型注解（类型声明）来定义数据模型，
并提供强大的数据验证功能。Pydantic 基于 Python 的 dataclasses 和 typing 模块，
允许开发者定义结构化的数据模型，并自动验证输入数据是否符合指定的类型和约束。
"""

# todo: 第1步：pydantic.v1.BaseModel 的方式定义工具函数
class Add(BaseModel):
    """
    将两个数字相加
    """
    # 定义参数，作用是做类型转换
    a: int = Field(..., description="第一个数字")
    b: int = Field(..., description="第二个数字")
    # 三个点 ... 表示参数是必填的，无默认值

    def invoke(self, args):
        # 规则触发 必须传俩参数，自动转换为int类型
        tool_instance = self.__class__(**args)  
        return tool_instance.a + tool_instance.b

class Multiply(BaseModel):
    """
    将两个数字相乘
    """
    a: int = Field(..., description="第一个数字")
    b: int = Field(..., description="第二个数字")

    def invoke(self, args):
        # 规则触发
        tool_instance = self.__class__(**args)  
        return tool_instance.a * tool_instance.b

# todo: 第2步：将工具函数类名（类定义）添加到工具列表中
tools = [Add, Multiply]

# todo: 第3步：初始化模型
api_key = os.environ.get("AliApiKey")
ali_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
llm = ChatOpenAI(base_url=ali_url,
                 api_key=api_key,
                 model='qwen3.7-flash-2026-07-15',
                 temperature=0.1)
# todo: 第4步：绑定工具，允许模型自动选择工具
llm_with_tools = llm.bind_tools(tools, tool_choice="auto")

# todo: 第5步：调用回复
query = "2+1等于多少？"
messages = [('human', query)]
try:
    # TODO: 第1次调用
    ai_msg = llm_with_tools.invoke(messages)
    messages.append(ai_msg)
    print(f"\n第一轮调用后结果：\n{messages}")

    # 处理工具调用
    # 判断AIMessag对象中是否有tool_calls属性，且不为空列表
    if hasattr(ai_msg, 'tool_calls') and ai_msg.tool_calls:
        # 大模型可能生成多个工具调用，需要遍历处理
        for tool_call in ai_msg.tool_calls:
            '''tool_call["name"] 就是大模型告诉我们要使用的工具函数名
            tool_call["args"] 是大模型返回的使用工具函数所需的参数字典'''
            # TODO: 处理工具调用
            # 工具函数字典，根据工具名称映射到对应的类
            tool_dict = {"add": Add, "multiply": Multiply}
            # 根据工具名称选择工具函数
            selected_tool_cls = tool_dict[tool_call["name"].lower()]
            # TODO: ➡️ 工具对象实例化(解包参数)
            # 参数基于定义的类属性自动做类型验证
            tool_obj = selected_tool_cls(**tool_call["args"])
            # TODO: ➡️ 工具对象.自定义invoke函数(传整体参数不解包！)
            tool_output = tool_obj.invoke(tool_call["args"])
            # 创建工具输出消息对象
            tool_message = ToolMessage(
                content=tool_output,
                tool_call_id=tool_call["id"]
            )
            # 将工具输出消息添加到消息列表中
            messages.append(tool_message)
        print(f"\n第一轮对话结束，message中增加tool_output之后：\n{messages}")

        # TODO: 第2次调用，将工具结果传回模型以生成最终回答
        final_response = llm_with_tools.invoke(messages)
        print(f"\n最终模型响应：\n{final_response.content}")
    else:
        print("模型未生成工具调用，直接返回文本:")
        print(ai_msg.content)
except Exception as e:
    print(f"模型调用失败: {str(e)}")
