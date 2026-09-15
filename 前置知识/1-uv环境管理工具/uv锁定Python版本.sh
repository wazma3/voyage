# 强制锁定（指定）要使用的python版本
uv python pin 3.10.20
# 如果不成功: 俩文件 .python-version  pyproject.toml  改python版本后再执行

# python位置：项目文件夹\.venv\Scripts\python.exe 

# 建立环境 
uv venv --clear 
uv sync
