import requests
from utils import CONFIG
# 和风天气 密钥，从 控制台-项目管理-项目-凭据-API KEY 获取
QW_API_KEY = CONFIG.QW_API_KEY
# 和风天气 API Host，从 控制台-设置 获取
QW_HOST = CONFIG.QW_API_HOST
# 预报天数，支持3 7 10 15 30天
DAYS = 3
# 城市的 location id
location_id = '101180101' # 郑州
# 和风天气 天气预报接口
QW_URL = f"https://{QW_HOST}/v7/weather/{DAYS}d?location={location_id}"
headers = {"X-QW-Api-Key": QW_API_KEY,
           "Accept-Encoding": "gzip"}
resp = requests.get(QW_URL,
                    headers=headers)
if resp.status_code == 200:
    print('返回结果➡️ ：\n', resp.json())
else:
    print('请求失败➡️ ：\n', resp.json())

