import os
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

# ==================== 第1步：创建大模型（LLM） ====================
api_key = os.environ.get("AliApiKey")
ali_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"

llm = ChatOpenAI(
    base_url=ali_url,
    api_key=api_key,
    model="qwen3.8-max",
    temperature=0.1,
    # max_tokens=200,
)

# ==================== 第2步：搭第一条链（生成初步回答）
# 这条链做的事：把用户问题塞进模板 → 让大模型回答 → 把回答转成纯文本
initial_prompt = ChatPromptTemplate.from_template(
    "请根据以下问题给出你的初步回答: {question}"
)
# | 是 LCEL 的管道符号，意思是"把上一步的输出传给下一步"
initial_chain = initial_prompt | llm | StrOutputParser()

# ==================== 第3步：搭第二条链（反思后重新回答）
# 这条链做的事：把"之前的回答"和"用户的吐槽"塞进模板 → 让大模型反思 → 输出更好的回答
reflect_prompt = ChatPromptTemplate.from_template(
    """你是一个善于反思的AI助手。你之前给出了以下回答：
---
{previous_response}
---
用户对你的回答不满意，给了以下反馈：
---
{user_feedback}
---
请根据用户的反馈，认真反思，然后给出一个更准确、更完善的新回答。
新回答:"""
)
reflect_chain = reflect_prompt | llm | StrOutputParser()

# ==================== 第4步：把两步串起来，写成一个函数
def reflect_and_refine(question, feedback):
    """先让大模型回答一次，再根据用户反馈让它反思后重新回答"""
    print("--- 开启反思模式 ---")
    print(f"用户问题: {question}")

    # 第一轮：生成初步回答
    print("\n[第1步] 生成初步回答...")
    first_answer = initial_chain.invoke({"question": question})
    print(f"初步回答:\n{first_answer}")

    # 第二轮：收到反馈，反思后重新回答
    print(f"\n[第2步] 收到用户反馈:\n{feedback}")
    print("\n[第3步] 大模型反思中，生成改进后的回答...")
    better_answer = reflect_chain.invoke({
        "previous_response": first_answer,
        "user_feedback": feedback
    })

    print(f"\n--- 反思后的最终回答 ---")
    print(better_answer)
    return better_answer

# ==================== 第5步：运行
if __name__ == "__main__":
    question = "请用一句话介绍一下 LangChain。"
    feedback = "你的回答太简单了，请更详细地解释一下 LangChain 的核心概念，比如 Agent 和 Chain 的区别。"

    reflect_and_refine(question, feedback)
