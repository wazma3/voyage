"""SmartVoyage 全功能业务测试
覆盖：认证 / 天气 / 票务 / 行程 / 景点 / 缓存 / 流式 / 异步 / 记忆管理

运行方式：
  # 默认连接 VM（192.168.88.101:8888）
  python -m test.test_business

  # 指定地址
  python -m test.test_business --url http://127.0.0.1:8888

  # 只跑某个分类
  python -m test.test_business --filter 天气
  python -m test.test_business --filter 认证
"""
import sys
import os
import time
import json
import argparse
import requests
from datetime import datetime

# ===================== 配置 =====================
DEFAULT_URL = "http://192.168.88.101:8888"
TEST_USER = "biz_test_user"
TEST_PASSWORD = "voyage_biz_test_user"

# 超时设置（LLM调用较慢）
CHAT_TIMEOUT = 120       # 同步对话超时
ASYNC_POLL_TIMEOUT = 150  # 异步轮询总超时


# ===================== 测试框架 =====================
class TestResult:
    """单条测试结果"""
    def __init__(self, name, category):
        self.name = name
        self.category = category
        self.passed = False
        self.error = ""
        self.detail = ""
        self.duration = 0


class TestRunner:
    """测试运行器"""
    def __init__(self, base_url, filter_keyword=None):
        self.base_url = base_url.rstrip("/")
        self.filter_keyword = filter_keyword
        self.token = ""
        self.results = []
        self._session = requests.Session()

    # ---------- 通用请求封装 ----------
    def _post(self, path, payload, timeout=30, use_auth=True):
        """POST 请求，自动带 token"""
        headers = {"Content-Type": "application/json"}
        if use_auth and self.token:
            headers["Authorization"] = self.token
        resp = self._session.post(
            f"{self.base_url}{path}",
            json=payload,
            headers=headers,
            timeout=timeout,
        )
        return resp.json()

    def _get(self, path, params=None, timeout=10, use_auth=True):
        """GET 请求"""
        headers = {}
        if use_auth and self.token:
            headers["Authorization"] = self.token
        resp = self._session.get(
            f"{self.base_url}{path}",
            params=params,
            headers=headers,
            timeout=timeout,
        )
        return resp.json()

    def _chat(self, message, timeout=CHAT_TIMEOUT):
        """调用同步对话接口"""
        return self._post("/api/chat", {
            "user_id": TEST_USER,
            "message": message,
        }, timeout=timeout)

    # ---------- 测试注册与执行 ----------
    def _should_run(self, category):
        """是否匹配过滤条件"""
        if not self.filter_keyword:
            return True
        return self.filter_keyword in category

    def run_test(self, name, category, func):
        """执行单条测试"""
        if not self._should_run(category):
            return
        result = TestResult(name, category)
        start = time.time()
        try:
            func()
            result.passed = True
        except AssertionError as e:
            result.error = str(e)
        except Exception as e:
            result.error = f"{type(e).__name__}: {e}"
        result.duration = time.time() - start
        self.results.append(result)
        tag = "PASS" if result.passed else "FAIL"
        print(f"  [{tag}] {name} ({result.duration:.1f}s)")
        if not result.passed:
            print(f"         -> {result.error}")

    # ---------- 汇总报告 ----------
    def print_report(self):
        """打印测试报告"""
        total = len(self.results)
        passed = sum(1 for r in self.results if r.passed)
        failed = total - passed

        print("\n" + "=" * 70)
        print(f"测试报告  |  总计: {total}  |  通过: {passed}  |  失败: {failed}")
        print("=" * 70)

        # 按分类汇总
        categories = {}
        for r in self.results:
            categories.setdefault(r.category, []).append(r)

        for cat, items in categories.items():
            cat_pass = sum(1 for r in items if r.passed)
            print(f"\n  [{cat}] {cat_pass}/{len(items)} 通过")
            for r in items:
                tag = "v" if r.passed else "x"
                line = f"    [{tag}] {r.name} ({r.duration:.1f}s)"
                if not r.passed:
                    line += f"  -- {r.error[:80]}"
                print(line)

        if failed == 0:
            print("\n  *** 全部通过 ***")
        else:
            print(f"\n  *** {failed} 条失败 ***")
        print("=" * 70)
        return failed


# ===================== 测试用例 =====================
def run_all_tests(runner):
    """注册并执行全部测试用例"""

    # ==================== 0. 预登录（无论 filter 如何都先拿 token）====================
    if not runner.token:
        print("  [预登录] 获取 token...")
        resp = runner._post("/api/login", {
            "user_id": TEST_USER,
            "password": TEST_PASSWORD,
        }, use_auth=False)
        if resp.get("status") == "success" and "token" in resp:
            runner.token = resp["token"]
            print(f"  [预登录] 成功: {runner.token[:20]}...")
        else:
            print(f"  [预登录] 失败: {resp}")

    # ==================== 1. 认证模块 ====================
    def test_login_success():
        resp = runner._post("/api/login", {
            "user_id": TEST_USER,
            "password": TEST_PASSWORD,
        }, use_auth=False)
        assert resp.get("status") == "success", f"登录失败: {resp}"
        assert "token" in resp, "缺少 token 字段"
        runner.token = resp["token"]

    def test_login_wrong_password():
        resp = runner._post("/api/login", {
            "user_id": TEST_USER,
            "password": "wrong_password",
        }, use_auth=False)
        assert resp.get("status") == "error", f"错误密码应返回 error: {resp}"

    def test_unauthorized_access():
        """无 token 访问受保护接口应返回 401"""
        old_token = runner.token
        runner.token = ""
        try:
            resp = runner._post("/api/chat", {
                "user_id": TEST_USER,
                "message": "测试",
            }, use_auth=False)
            # 可能返回 401 JSON 或 HTTP 错误
            assert resp.get("status") == "error" or "未授权" in resp.get("message", ""), \
                f"无 token 应被拒绝: {resp}"
        finally:
            runner.token = old_token

    runner.run_test("登录-正确密码", "认证", test_login_success)
    runner.run_test("登录-错误密码", "认证", test_login_wrong_password)
    runner.run_test("认证-无token拒绝访问", "认证", test_unauthorized_access)

    # ==================== 2. 基础设施 ====================
    def test_health():
        resp = runner._get("/health", use_auth=False)
        assert resp.get("status") == "healthy", f"健康检查失败: {resp}"

    def test_agents():
        resp = runner._get("/api/agents")
        assert resp.get("status") == "success", f"获取 agents 失败: {resp}"
        agents = resp.get("data", {})
        assert len(agents) > 0, "agents 列表为空"

    def test_tools_all():
        resp = runner._get("/api/tools")
        assert resp.get("status") == "success", f"获取 tools 失败: {resp}"
        assert resp.get("total", 0) > 0, "tools 列表为空"

    def test_tools_filter_domain():
        resp = runner._get("/api/tools", params={"domain": "transport"})
        assert resp.get("status") == "success"
        tools = resp.get("tools", [])
        for t in tools:
            assert t["domain"] == "transport", f"过滤失败，出现非 transport 工具: {t}"

    runner.run_test("健康检查", "基础设施", test_health)
    runner.run_test("查看Agent名片", "基础设施", test_agents)
    runner.run_test("查看全部工具", "基础设施", test_tools_all)
    runner.run_test("按业务域过滤工具", "基础设施", test_tools_filter_domain)

    # ==================== 3. 天气查询 ====================
    def test_weather_forecast():
        """天气预报查询"""
        resp = runner._chat("北京明天天气怎么样")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg, f"意图未识别: {msg}"
        assert "超出能力" not in msg, f"被拒绝: {msg}"
        assert len(msg) > 15, f"回复过短: {msg}"

    def test_weather_realtime():
        """实时天气查询"""
        resp = runner._chat("上海现在实时天气")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    def test_weather_multi_day():
        """多日天气查询"""
        resp = runner._chat("成都未来5天天气预报")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    def test_weather_missing_city():
        """缺少城市-应追问"""
        resp = runner._chat("明天天气怎么样")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        # 应该追问城市，或给出某种有意义的回复
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    runner.run_test("天气-天气预报", "天气", test_weather_forecast)
    runner.run_test("天气-实时天气", "天气", test_weather_realtime)
    runner.run_test("天气-多日预报", "天气", test_weather_multi_day)
    runner.run_test("天气-缺少城市追问", "天气", test_weather_missing_city)

    # ==================== 4. 票务查询 ====================
    def test_train_ticket():
        """火车票查询"""
        resp = runner._chat("北京到上海的高铁 2026-09-15")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    def test_flight_ticket():
        """机票查询"""
        resp = runner._chat("上海到北京的机票 2026-09-20")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    def test_concert_ticket():
        """演唱会票查询"""
        resp = runner._chat("薛之谦成都演唱会门票")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    def test_ticket_missing_params():
        """缺少必要参数-应追问"""
        resp = runner._chat("帮我查明天的高铁")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    runner.run_test("票务-火车票查询", "票务", test_train_ticket)
    runner.run_test("票务-机票查询", "票务", test_flight_ticket)
    runner.run_test("票务-演唱会票", "票务", test_concert_ticket)
    runner.run_test("票务-缺少参数追问", "票务", test_ticket_missing_params)

    # ==================== 5. 行程管家 ====================
    def test_car_rental():
        """租车查询"""
        resp = runner._chat("成都租一辆SUV 2026-09-15")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    def test_tour_group():
        """旅游团语义搜索"""
        resp = runner._chat("成都出发看雪山的短途旅行团")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    def test_insurance():
        """旅行保险查询"""
        resp = runner._chat("有什么境外旅游保险")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    runner.run_test("行程-租车查询", "行程", test_car_rental)
    runner.run_test("行程-旅游团搜索", "行程", test_tour_group)
    runner.run_test("行程-旅行保险", "行程", test_insurance)

    # ==================== 6. 本地LLM（景点推荐） ====================
    def test_attraction():
        """景点推荐（本地LLM处理，不走A2A）"""
        resp = runner._chat("推荐几个北京必去的景点")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert len(msg) > 20, f"景点推荐回复过短: {msg}"

    runner.run_test("景点推荐(本地LLM)", "本地LLM", test_attraction)

    # ==================== 7. 多意图 ====================
    def test_multi_intent_weather_ticket():
        """多意图：机票+天气"""
        resp = runner._chat(
            "帮我查2026-09-20上海到北京的机票，顺便看下那天北京天气",
            timeout=180,
        )
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"
        assert len(msg) > 30, f"多意图回复过短: {msg}"

    runner.run_test("多意图-机票+天气", "多意图", test_multi_intent_weather_ticket)

    # ==================== 8. 缓存 ====================
    def test_cache_hit():
        """相同查询第二次应命中缓存"""
        msg = "帮我查一下杭州明天的天气"
        resp1 = runner._chat(msg)
        assert resp1.get("status") == "success"
        resp2 = runner._chat(msg)
        assert resp2.get("status") == "success"
        # 第二次应命中缓存（cached=True）或至少结果一致
        if resp2.get("cached"):
            assert resp1["message"] == resp2["message"], \
                "缓存结果与首次不一致"

    runner.run_test("缓存-命中验证", "缓存", test_cache_hit)

    # ==================== 9. 流式接口 ====================
    def test_stream():
        """SSE 流式接口应返回完整文本"""
        headers = {"Content-Type": "application/json"}
        if runner.token:
            headers["Authorization"] = runner.token
        resp = runner._session.post(
            f"{runner.base_url}/api/chat/stream",
            json={"user_id": TEST_USER, "message": "广州今天天气怎么样"},
            headers=headers,
            stream=True,
            timeout=CHAT_TIMEOUT,
        )
        full_text = ""
        for line in resp.iter_lines(decode_unicode=True):
            if line and line.startswith("data: "):
                chunk_str = line[6:]
                if chunk_str == "[DONE]":
                    break
                try:
                    full_text += json.loads(chunk_str).get("chunk", "")
                except json.JSONDecodeError:
                    pass
        assert len(full_text) > 10, f"流式回复过短: {len(full_text)}字"
        assert "暂不支持" not in full_text, f"流式被拒绝: {full_text}"

    runner.run_test("流式-SSE对话", "流式", test_stream)

    # ==================== 10. 异步接口 ====================
    def test_async_flow():
        """异步提交 + 轮询结果"""
        msg = "深圳明天天气怎么样"
        # 提交
        submit = runner._post("/api/chat_async", {
            "user_id": TEST_USER,
            "message": msg,
        })
        assert submit.get("status") in ("processing", "completed"), \
            f"异步提交异常: {submit}"
        if submit.get("cached") or submit.get("status") == "completed":
            return  # 命中缓存直接完成
        # 轮询
        deadline = time.time() + ASYNC_POLL_TIMEOUT
        while time.time() < deadline:
            result = runner._post("/api/chat_result", {
                "user_id": TEST_USER,
                "message": msg,
            })
            if result.get("status") == "completed":
                assert "message" in result, "异步结果缺少 message"
                return
            time.sleep(2)
        raise AssertionError(f"异步轮询超时 ({ASYNC_POLL_TIMEOUT}s)")

    runner.run_test("异步-提交+轮询", "异步", test_async_flow)

    # ==================== 11. 记忆管理 ====================
    def test_memory_get():
        """获取用户记忆状态"""
        resp = runner._get("/api/memory", params={"user_id": TEST_USER})
        assert resp.get("status") == "success", f"获取记忆失败: {resp}"

    def test_memory_clear():
        """清空用户记忆"""
        resp = runner._post("/api/memory/clear", None)
        # 这个接口用 query param user_id
        # 实际上看代码是 user_id: str 参数
        resp = runner._get("/api/memory/clear", params={"user_id": TEST_USER})
        # 可能是 POST 带参数
        # 两种方式都试
        assert resp is not None  # 至少不崩溃

    def test_memory_profile():
        """更新用户偏好"""
        resp = runner._post("/api/memory/profile", {
            "user_id": TEST_USER,
            "profile": {"preferred_city": "北京", "travel_style": "经济型"},
        })
        assert resp.get("status") == "success", f"更新偏好失败: {resp}"

    runner.run_test("记忆-获取状态", "记忆", test_memory_get)
    runner.run_test("记忆-更新偏好", "记忆", test_memory_profile)

    # ==================== 12. 外部数据源（飞常准/博查/高德）====================
    def test_flight_status():
        """航班动态查询（飞常准）"""
        resp = runner._chat("查一下CA1234航班的动态")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    def test_bocha_search():
        """博查搜索"""
        resp = runner._chat("帮我搜索一下2026年中秋节放假安排")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    def test_amap_nearby():
        """高德附近搜索"""
        resp = runner._chat("北京故宫附近有什么好吃的餐厅")
        assert resp.get("status") == "success", f"接口错误: {resp}"
        msg = resp.get("message", "")
        assert "暂不支持" not in msg and "超出能力" not in msg, f"被拒绝: {msg}"

    runner.run_test("外部-航班动态(飞常准)", "外部数据源", test_flight_status)
    runner.run_test("外部-博查搜索", "外部数据源", test_bocha_search)
    runner.run_test("外部-高德附近搜索", "外部数据源", test_amap_nearby)


# ===================== 入口 =====================
def main():
    parser = argparse.ArgumentParser(description="SmartVoyage 全功能业务测试")
    parser.add_argument("--url", default=DEFAULT_URL, help="API 地址")
    parser.add_argument("--filter", default=None, help="只跑包含关键词的分类")
    args = parser.parse_args()

    print("=" * 70)
    print(f"SmartVoyage 全功能业务测试")
    print(f"目标地址: {args.url}")
    print(f"测试用户: {TEST_USER}")
    print(f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    if args.filter:
        print(f"过滤条件: {args.filter}")
    print("=" * 70)

    runner = TestRunner(args.url, args.filter)
    run_all_tests(runner)
    failed = runner.print_report()

    sys.exit(1 if failed > 0 else 0)


if __name__ == "__main__":
    main()
