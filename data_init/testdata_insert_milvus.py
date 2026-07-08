
# ==================== 旅游团测试数据 ====================
# desc_text: 用于调用 Embedding API 生成向量
# 数据覆盖：成都(含川西)/北京/西安/杭州/三亚等多城市、多主题
TOUR_GROUPS = [
    # ===== 成都及川西线 =====
    {
        "tour_id": "TG001",
        "tour_name": "成都大熊猫基地+宽窄巷子一日游",
        "city": "成都",
        "days": 1,
        "price": 198.00,
        "total_seats": 50,
        "remaining_seats": 32,
        "agency": "四川青旅",
        "rating": 4.8,
        "departure_dates": "2026-06-01,2026-06-05,2026-06-10,2026-06-15,2026-06-20",
        "highlights": "近距离观察大熊猫，品尝成都地道小吃，漫步宽窄巷子感受老成都文化",
        "desc_text": "成都市区一日游，大熊猫繁殖基地看国宝，宽窄巷子品茶吃小吃"
    },
    {
        "tour_id": "TG002",
        "tour_name": "川西小环线三日游（四姑娘山+丹巴藏寨）",
        "city": "成都",
        "days": 3,
        "price": 1680.00,
        "total_seats": 30,
        "remaining_seats": 12,
        "agency": "西部探险国旅",
        "rating": 4.9,
        "departure_dates": "2026-06-03,2026-06-08,2026-06-13,2026-06-18",
        "highlights": "四姑娘山双桥沟观雪山，丹巴甲居藏寨体验藏族文化，塔公草原骑马",
        "desc_text": "川西高原短途旅行，近距离看雪山四姑娘山，藏族村寨体验，草原骑马"
    },
    {
        "tour_id": "TG003",
        "tour_name": "九寨沟+黄龙四日深度游",
        "city": "成都",
        "days": 4,
        "price": 2580.00,
        "total_seats": 25,
        "remaining_seats": 8,
        "agency": "九寨天堂国旅",
        "rating": 4.7,
        "departure_dates": "2026-06-02,2026-06-07,2026-06-12,2026-06-17",
        "highlights": "九寨沟五彩池、诺日朗瀑布，黄龙钙华彩池，川主寺藏族风情",
        "desc_text": "九寨沟黄龙自然风光之旅，五彩池瀑布钙华池，雪山湖泊森林景观"
    },
    {
        "tour_id": "TG004",
        "tour_name": "峨眉山+乐山大佛两日朝圣之旅",
        "city": "成都",
        "days": 2,
        "price": 880.00,
        "total_seats": 40,
        "remaining_seats": 22,
        "agency": "四川青旅",
        "rating": 4.6,
        "departure_dates": "2026-06-01,2026-06-06,2026-06-11,2026-06-16,2026-06-21",
        "highlights": "峨眉山金顶云海日出，乐山大佛凌云栈道，报国寺禅修体验",
        "desc_text": "佛教名山峨眉山朝圣之旅，金顶云海日出，乐山大佛世界遗产"
    },
    {
        "tour_id": "TG005",
        "tour_name": "稻城亚丁五日绝美徒步线",
        "city": "成都",
        "days": 5,
        "price": 3980.00,
        "total_seats": 16,
        "remaining_seats": 5,
        "agency": "西部探险国旅",
        "rating": 4.9,
        "departure_dates": "2026-06-05,2026-06-12,2026-06-19",
        "highlights": "牛奶海、五色海徒步，央迈勇雪山日照金山，洛绒牛场星空露营",
        "desc_text": "稻城亚丁高原徒步，雪山湖泊牛奶海五色海，蓝色星球最后的净土"
    },

    # ===== 北京及周边 =====
    {
        "tour_id": "TG006",
        "tour_name": "北京故宫+长城+颐和园经典三日游",
        "city": "北京",
        "days": 3,
        "price": 1980.00,
        "total_seats": 45,
        "remaining_seats": 25,
        "agency": "中青旅总社",
        "rating": 4.7,
        "departure_dates": "2026-06-01,2026-06-05,2026-06-10,2026-06-15,2026-06-20",
        "highlights": "故宫博物院深度讲解，八达岭长城登城，颐和园昆明湖游船，全聚德烤鸭宴",
        "desc_text": "北京经典历史文化遗产之旅，故宫长城颐和园，感受皇家气派与古都风韵"
    },
    {
        "tour_id": "TG007",
        "tour_name": "北京胡同文化+后海一日体验",
        "city": "北京",
        "days": 1,
        "price": 298.00,
        "total_seats": 30,
        "remaining_seats": 18,
        "agency": "胡同文旅",
        "rating": 4.8,
        "departure_dates": "2026-06-02,2026-06-04,2026-06-07,2026-06-09,2026-06-14",
        "highlights": "什刹海三轮车游胡同，南锣鼓巷文创探店，后海酒吧街夜游，老北京炸酱面",
        "desc_text": "北京老胡同深度文化体验，三轮车游胡同，后海风情，老北京美食之旅"
    },
    {
        "tour_id": "TG008",
        "tour_name": "承德避暑山庄+木兰围场两日避暑之旅",
        "city": "北京",
        "days": 2,
        "price": 1280.00,
        "total_seats": 35,
        "remaining_seats": 20,
        "agency": "中青旅总社",
        "rating": 4.5,
        "departure_dates": "2026-06-03,2026-06-08,2026-06-13,2026-06-18",
        "highlights": "避暑山庄皇家园林，木兰围场草原风光，坝上烤全羊篝火晚会",
        "desc_text": "承德避暑山庄皇家园林之旅，木兰围场草原风光，夏日避暑好去处"
    },

    # ===== 西安 =====
    {
        "tour_id": "TG009",
        "tour_name": "西安兵马俑+华清池+古城墙两日游",
        "city": "西安",
        "days": 2,
        "price": 1280.00,
        "total_seats": 40,
        "remaining_seats": 16,
        "agency": "西安中旅",
        "rating": 4.8,
        "departure_dates": "2026-06-01,2026-06-06,2026-06-11,2026-06-16,2026-06-21",
        "highlights": "兵马俑一二三号坑，华清池骊山，古城墙骑行，回民街美食",
        "desc_text": "西安古都历史文化之旅，秦始皇兵马俑，华清池，古城墙上骑自行车"
    },
    {
        "tour_id": "TG010",
        "tour_name": "西安大唐不夜城+大雁塔夜游半日团",
        "city": "西安",
        "days": 1,
        "price": 158.00,
        "total_seats": 60,
        "remaining_seats": 45,
        "agency": "长安文旅",
        "rating": 4.6,
        "departure_dates": "2026-06-01,2026-06-03,2026-06-05,2026-06-08,2026-06-12,2026-06-15",
        "highlights": "大唐不夜城灯光秀，大雁塔北广场音乐喷泉，唐装体验拍照",
        "desc_text": "西安大唐不夜城夜游，盛唐文化沉浸式体验，大雁塔灯光喷泉秀"
    },

    # ===== 杭州及江南 =====
    {
        "tour_id": "TG011",
        "tour_name": "杭州西湖+灵隐寺+龙井茶园两日闲游",
        "city": "杭州",
        "days": 2,
        "price": 1080.00,
        "total_seats": 35,
        "remaining_seats": 19,
        "agency": "浙江中旅",
        "rating": 4.7,
        "departure_dates": "2026-06-02,2026-06-07,2026-06-12,2026-06-17",
        "highlights": "西湖苏堤春晓游船，灵隐寺祈福，龙井村采茶炒茶体验，楼外楼杭帮菜",
        "desc_text": "杭州西湖江南水乡之旅，灵隐寺禅意，龙井茶园采茶，江南韵味"
    },
    {
        "tour_id": "TG012",
        "tour_name": "苏州园林+周庄水乡两日江南古韵游",
        "city": "杭州",
        "days": 2,
        "price": 1180.00,
        "total_seats": 30,
        "remaining_seats": 13,
        "agency": "江苏国旅",
        "rating": 4.8,
        "departure_dates": "2026-06-01,2026-06-06,2026-06-11,2026-06-16",
        "highlights": "拙政园、留园园林艺术，周庄双桥乌篷船，苏绣体验，松鼠鳜鱼",
        "desc_text": "苏州园林江南水乡之旅，拙政园留园，周庄古镇乌篷船，江南古典美"
    },

    # ===== 三亚及海岛 =====
    {
        "tour_id": "TG013",
        "tour_name": "三亚亚龙湾+蜈支洲岛四日海岛度假",
        "city": "三亚",
        "days": 4,
        "price": 3280.00,
        "total_seats": 30,
        "remaining_seats": 10,
        "agency": "海南椰旅",
        "rating": 4.6,
        "departure_dates": "2026-06-01,2026-06-05,2026-06-10,2026-06-15",
        "highlights": "亚龙湾沙滩日光浴，蜈支洲岛潜水，南山海上观音，海鲜大排档",
        "desc_text": "三亚热带海岛度假，沙滩阳光潜水，碧海蓝天海岛风光，冬季避寒胜地"
    },
    {
        "tour_id": "TG014",
        "tour_name": "三亚亲子欢乐三日游（亚特兰蒂斯+森林公园）",
        "city": "三亚",
        "days": 3,
        "price": 3880.00,
        "total_seats": 20,
        "remaining_seats": 7,
        "agency": "海南椰旅",
        "rating": 4.7,
        "departure_dates": "2026-06-03,2026-06-08,2026-06-13,2026-06-18",
        "highlights": "亚特兰蒂斯水世界，亚龙湾热带天堂森林公园过江龙索桥，亲子赶海",
        "desc_text": "三亚亲子游乐园之旅，亚特兰蒂斯水世界，热带森林公园，带着孩子玩海岛"
    },

    # ===== 云南 =====
    {
        "tour_id": "TG015",
        "tour_name": "丽江古城+玉龙雪山+泸沽湖五日深度游",
        "city": "丽江",
        "days": 5,
        "price": 3680.00,
        "total_seats": 20,
        "remaining_seats": 6,
        "agency": "云南中旅",
        "rating": 4.8,
        "departure_dates": "2026-06-02,2026-06-07,2026-06-12,2026-06-17",
        "highlights": "玉龙雪山大索道登顶，泸沽湖猪槽船游湖，丽江古城四方街夜游，摩梭族篝火晚会",
        "desc_text": "云南丽江雪山湖泊深度游，玉龙雪山登顶，泸沽湖摩梭文化，古城慢生活"
    },
    {
        "tour_id": "TG016",
        "tour_name": "大理洱海骑行+苍山徒步两日文艺之旅",
        "city": "丽江",
        "days": 2,
        "price": 980.00,
        "total_seats": 25,
        "remaining_seats": 14,
        "agency": "云南中旅",
        "rating": 4.7,
        "departure_dates": "2026-06-01,2026-06-05,2026-06-09,2026-06-13,2026-06-17",
        "highlights": "洱海环湖骑行，苍山洗马潭索道，喜洲古镇白族扎染体验，大理古城民谣酒吧",
        "desc_text": "大理洱海苍山文艺之旅，环湖骑行苍山徒步，白族文化体验，风花雪月"
    },

    # ===== 张家界 =====
    {
        "tour_id": "TG017",
        "tour_name": "张家界国家森林公园+天门山三日仙境游",
        "city": "张家界",
        "days": 3,
        "price": 2180.00,
        "total_seats": 30,
        "remaining_seats": 11,
        "agency": "湖南国旅",
        "rating": 4.6,
        "departure_dates": "2026-06-02,2026-06-07,2026-06-12,2026-06-17",
        "highlights": "袁家界哈利路亚山，天门山玻璃栈道，金鞭溪徒步，百龙天梯",
        "desc_text": "张家界奇峰异石仙境之旅，悬浮山哈利路亚山，天门山玻璃栈道刺激体验"
    },

    # ===== 桂林 =====
    {
        "tour_id": "TG018",
        "tour_name": "桂林漓江+阳朔十里画廊三日山水画中游",
        "city": "桂林",
        "days": 3,
        "price": 1880.00,
        "total_seats": 35,
        "remaining_seats": 15,
        "agency": "桂林国旅",
        "rating": 4.7,
        "departure_dates": "2026-06-01,2026-06-06,2026-06-11,2026-06-16",
        "highlights": "漓江竹筏漂流，阳朔十里画廊骑行，印象刘三姐演出，西街啤酒鱼",
        "desc_text": "桂林山水甲天下，漓江竹筏阳朔骑行，喀斯特地貌山水画卷"
    },
]

"""Milvus 旅游团向量库测试数据插入
支持重复执行自动去重（基于 tour_id 主键）
建库建表由 milvus_init.py 负责"""

from utils import CONFIG
from utils import logger
from utils import MilvusManager

# ====== 向量生成（委托 MilvusManager） =======
def generate_embedding_safe(text: str) -> list:
    """调用 Embedding API 生成向量，失败时降级为随机向量"""
    try:
        mgr = MilvusManager()
        vec = mgr.generate_embedding(text)
        if vec:
            return vec
        raise RuntimeError("embedding returned None")
    except Exception as e:
        logger.warning("Embedding API 调用失败(%s)，使用随机向量替代", e)
        import random
        return [
            random.uniform(-1, 1)
            for _ in range(CONFIG.EMBEDDING_DIMENSION)
        ]


# ======插入测试数据（upsert） ======
def insert_tour_groups():
    """仅插入测试数据（建库建表由 milvus_init.py 负责）"""
    mgr = MilvusManager()
    mgr.ensure_database()

    # 为全部旅游团生成向量
    logger.info("共 %d 条旅游团数据，正在生成向量...", len(TOUR_GROUPS))
    insert_data = []
    for g in TOUR_GROUPS:
        vector = generate_embedding_safe(g["desc_text"])
        insert_data.append({
            "tour_id": g["tour_id"],
            "embedding": vector,
            "tour_name": g["tour_name"],
            "city": g["city"],
            "days": g["days"],
            "price": g["price"],
            "total_seats": g["total_seats"],
            "remaining_seats": g["remaining_seats"],
            "agency": g["agency"],
            "rating": g["rating"],
            "departure_dates": g["departure_dates"],
            "highlights": g["highlights"],
            "desc_text": g["desc_text"],
        })

    # upsert：主键不存在则插入，存在则更新
    result = mgr.insert(CONFIG.DB_MILVUS_COLLECTION, insert_data)
    logger.info(
        "upsert 完成，upsert_count=%s",
        result.get("upsert_count", len(TOUR_GROUPS))
    )


if __name__ == "__main__":
    insert_tour_groups()
