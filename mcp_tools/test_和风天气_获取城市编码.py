import requests
from utils import CONFIG
# 和风天气 密钥，从 控制台-项目管理-项目-凭据-API KEY 获取
QW_API_KEY = CONFIG.QW_API_KEY
# 和风天气 API Host，从 控制台-设置 获取
QW_HOST = CONFIG.QW_API_HOST
# 和风天气 获取城市编码接口
QW_GEO_URL = f"https://{QW_HOST}/geo/v2/city/lookup"
# QW_GEO_URL = f"https://{QW_HOST}/geo/v2/city/lookup?location=郑州"

headers = {"X-QW-Api-Key": f"{QW_API_KEY}"}
city_name = '郑州'
params = {"location": city_name}
response = requests.get(
    QW_GEO_URL,
    headers=headers,
    params=params,
)
ret_dict = response.json()
city_location_id = ret_dict["location"][0]["id"]

print(f'{city_name}的location_id➡️ ：{city_location_id}')

print('完整返回结果➡️ ：\n', ret_dict)

