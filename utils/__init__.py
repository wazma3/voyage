# 项目根目录加入 sys.path
# import os, sys
# sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.config import CONFIG
from utils.log import logger
from utils.mysql_manager import MySQLManager
from utils.milvus_manager import MilvusManager
from utils.json_encoder import DateDecimalToString

# 初始化检查
# logger.info("Utils 模块加载完成，当前环境: %s", CONFIG.XXX)

'''
一、效果：
项目中其他代码使用这些工具的时候， 
从 ➡️ from utils.config import CONFIG
变成 ➡️ from utils import CONFIG

二、作用好处：
1. 提升代码的简洁度与可读性
2. 屏蔽内部目录结构（解耦）
    💡 假设未来你重构了代码
        - 把 config.py 移到了 utils/settings/config.py 下。
    👉 如果没有 __init__.py 统一导出：
        - 你需要去全项目搜索并修改成百上千个 
            【from utils.config import CONFIG】
    👉 如果有 __init__.py 统一导出：
        - 你只需要修改 __init__.py 里的这一行代码
3. 明确界定“公开 API”
4. 方便进行集中式的初始化或检查

三、说明：
    这种做法在Python中被称为
        “统一导出（Unified Export）”。
    在 Python 顶级开源项目中非常普遍。
    这是一种非常成熟且推荐的工程实践。
    它让 utils 变成了一个黑盒，
    对外提供干净、稳定的接口，
    对内保留了随时重构的自由。
'''

