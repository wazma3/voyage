# ============================================================
# Voyage 智途 A2A —— 统一 Python 服务镜像
# 所有 7 个 Python 服务共用同一个镜像，启动命令由 docker-compose 指定
# ============================================================

FROM python:3.10-slim

# 设置工作目录
WORKDIR /app

# 系统依赖（pymysql 编译等可能需要）
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# 先复制依赖文件，利用 Docker 缓存层
COPY deploy/requirements.txt requirements.txt

# 安装 Python 依赖
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目全部代码
COPY . .

# 设置 Python 模块搜索路径，确保 from utils import CONFIG 等导入正常
ENV PYTHONPATH=/app

# 默认命令（会被 docker-compose.yml 的 command 覆盖）
CMD ["python", "--version"]
