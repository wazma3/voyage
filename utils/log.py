import logging
from logging.handlers import RotatingFileHandler
import os
import sys

from utils.config import CONFIG


def _setup_logger():
    """按启动脚本名配置 logger，文件 10KB 滚动分割"""
    # 提取启动脚本文件名（不含扩展名）作为日志文件标识和 logger 名称
    _startup_name = os.path.splitext(os.path.basename(sys.argv[0]))[0]

    # 创建日志存放目录，目录已存在不会报错
    os.makedirs(CONFIG.LOG_DIR, exist_ok=True)

    # 以启动脚本名命名 logger
    _logger = logging.getLogger(_startup_name)

    # 防止多次导入模块重复添加输出处理器，造成日志重复打印
    if _logger.handlers:
        return _logger

    # 设置日志整体最低输出等级
    _logger.setLevel(logging.DEBUG)

    # 日志输出格式：时间-日志级别-文件名-函数名-代码行号-日志内容
    _fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(filename)s %(funcName)s %(lineno)d: %(message)s",
        "%Y-%m-%d %H:%M:%S",
    )

    # 日志文件名：前缀_启动脚本.log
    log_path = os.path.join(CONFIG.LOG_DIR, f"{CONFIG.LOG_FILE}_{_startup_name}.log")
    # 文件滚动处理器：单个文件最大10KB，utf8编码
    _fh = RotatingFileHandler(log_path, maxBytes=10 * 1024, encoding="utf-8", backupCount=5)
    # 文件日志输出等级，读取配置文件配置，读取失败默认DEBUG
    _fh.setLevel(
        getattr(
            logging,
            CONFIG.LOG_FILE_LEVEL,
            logging.DEBUG
        )
    )
    _fh.setFormatter(_fmt) # 绑定日志格式
    _logger.addHandler(_fh) # 将文件处理器添加到日志实例

    # 控制台输出处理器
    _ch = logging.StreamHandler()
    # 控制台日志等级，读取配置，读取失败默认INFO
    _ch.setLevel(getattr(logging, CONFIG.LOG_CONSOLE_LEVEL, logging.INFO))
    _ch.setFormatter(_fmt) # 控制台日志输出格式
    _logger.addHandler(_ch) # 将控制台处理器添加到日志实例

    return _logger


# 按启动脚本命名的日志对象，各模块通过 from utils import logger 引用
logger = _setup_logger()


if __name__ == "__main__":
    # 模块自测，验证日志是否正常输出
    logger.info("日志模块初始化成功")