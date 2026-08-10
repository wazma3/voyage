"""系统集成测试：启动7个服务，测试 HTTP → A2A → MCP → DB 全链路
运行：python -m test.test_system
前提：MySQL/Milvus/Redis 在线 + 库表已建立（执行过 data_init/mysql_init.py 和 data_init/milvus_init.py）
       + LLM API Key 已设置 + 和风天气 API Key 已设置
注意：不清除测试数据，保留脏数据供后续分析
支持参数：--stop 仅停止所有服务（不执行测试）
"""
import subprocess
import sys
import os
import time
import json
import socket
import requests

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_URL = "http://127.0.0.1:8888"
TEST_USER = "system_test_user_001"

# 7个待启动服务：名称、端口、模块路径
SERVICES = [
    ("mcp_weather", 5001, "mcp_server.mcp_weather"),
    ("mcp_ticket",  5002, "mcp_server.mcp_ticket"),
    ("mcp_trip",    5003, "mcp_server.mcp_trip"),
    ("a2a_weather", 6001, "a2a_server.a2a_weather"),
    ("a2a_ticket",  6002, "a2a_server.a2a_ticket"),
    ("a2a_trip",    6003, "a2a_server.a2a_trip"),
    ("main_api",    8888, "main_http_api"),
]

_processes = []

# 检查端口是否空闲
def _port_free(host: str, port: int) -> bool:
    try:
        s = socket.create_connection((host, port), timeout=1.0)
        s.close()
        return False
    except (ConnectionRefusedError, OSError, socket.timeout):
        return True

# 启动单个服务进程
def _start_service(name: str, module: str) -> subprocess.Popen:
    print(f"【启动】{name} 模块：{module}")
    proc = subprocess.Popen(
        [sys.executable, "-m", module],
        cwd=PROJECT_ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc

# Windows强制杀掉占用端口进程
def _kill_port(port: int):
    try:
        for line in os.popen(f'netstat -ano | findstr :{port}').readlines():
            parts = line.split()
            if len(parts) >= 5 and "LISTENING" in parts:
                pid = parts[-1]
                os.system(f'taskkill /F /PID {pid} > nul 2>&1')
    except Exception:
        pass

# 停止所有服务、释放端口
def _stop_all():
    print("\n【清理】关闭所有服务，释放端口")
    # 先杀端口占用
    for name, port, _ in SERVICES:
        _kill_port(port)
    # 终止进程
    for proc in _processes:
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    _processes.clear()
    print("【清理完成】所有服务已关闭")

# 循环等待端口就绪，超时返回False
def _wait_ready(port: int, max_wait: int = 30) -> bool:
    print(f"【等待端口{port}】最长等待{max_wait}秒...")
    deadline = time.time() + max_wait
    while time.time() < deadline:
        if not _port_free("127.0.0.1", port):
            print(f"【就绪】端口 {port} 服务正常监听")
            return True
        time.sleep(1)
    print(f"【超时】端口 {port} 启动失败")
    return False

# 同步对话接口调用
def _call_api(msg: str, timeout: int = 120) -> dict:
    print(f"\n【调用同步接口】发送提问：{msg}")
    payload = {"user_id": TEST_USER, "message": msg}
    resp = requests.post(f"{BASE_URL}/api/chat", json=payload, timeout=timeout)
    print(f"【接口原始返回】{resp.json()}")
    return resp.json()

# 流式 SSE 接口（假流式逐字推送）
def _call_stream(msg: str, timeout: int = 120) -> str:
    print(f"\n【调用流式接口】发送提问：{msg}")
    payload = {"user_id": TEST_USER, "message": msg}
    resp = requests.post(f"{BASE_URL}/api/chat/stream", json=payload, stream=True, timeout=timeout)
    full = ""
    for line in resp.iter_lines(decode_unicode=True):
        if line and line.startswith("data: "):
            s = line[6:]
            if s == "[DONE]":
                break
            full += json.loads(s).get("chunk", "")
    print(f"【流式回复】{full[:80]}...")
    return full


# health 检查
def _check_health(name: str, url: str) -> bool:
    try:
        r = requests.get(f"{url}/health", timeout=5)
        ok = r.status_code == 200
        tag = "OK" if ok else "FAIL"
        print(f"【健康检查】{name} ({url}) -> {tag}")
        return ok
    except Exception as e:
        print(f"【健康检查】{name} ({url}) -> FAIL: {e}")
        return False


# 异步任务提交接口
def _call_async(msg: str) -> dict:
    print(f"\n【提交异步任务】提问：{msg}")
    payload = {"user_id": TEST_USER, "message": msg}
    resp = requests.post(f"{BASE_URL}/api/chat_async", json=payload, timeout=30)
    print(f"【异步提交返回】{resp.json()}")
    return resp.json()

# 轮询异步结果接口
def _poll_result(msg: str) -> dict:
    payload = {"user_id": TEST_USER, "message": msg}
    resp = requests.post(f"{BASE_URL}/api/chat_result", json=payload, timeout=10)
    return resp.json()

# 单条测试用例执行封装，打印完整过程，失败直接抛出异常终止
def run_test_case(test_name: str, test_func):
    print("\n========================================")
    print(f"开始执行测试：{test_name}")
    print("========================================")
    try:
        test_func()
        print(f"\n✅ {test_name} —— 执行通过")
    except Exception as err:
        print(f"\n❌ {test_name} —— 执行失败，错误信息：{str(err)}")
        raise err

# 全部测试逻辑
def main():
    print("==================== Voyage全链路集成测试开始 ====================")

    # 步骤1：清理残留服务
    print("\n步骤1：清理之前残留运行的服务")
    _stop_all()
    time.sleep(2)

    # 步骤2：循环启动7个服务
    print("\n步骤2：启动全部7个微服务")
    for name, port, module in SERVICES:
        if _port_free("127.0.0.1", port):
            proc = _start_service(name, module)
            _processes.append(proc)
            time.sleep(1)
        else:
            print(f"【跳过】{name}:{port} 端口已被占用，无需重复启动")

    # 步骤3：逐个等待所有服务端口就绪
    print("\n步骤3：检测所有服务是否正常启动")
    service_start_success = True
    for name, port, _ in SERVICES:
        ok = _wait_ready(port)
        if not ok:
            service_start_success = False

    if not service_start_success:
        print("\n❌ 存在服务启动超时，终止测试程序")
        _stop_all()
        sys.exit(1)
    print("\n✅ 全部7个服务启动完成，准备开始接口测试")

    # 测试1：天气查询（单意图——流式接口，测试 SS 假流式全链路）
    def test_weather_stream():
        full = _call_stream("北京明天天气怎么样")
        assert len(full) > 20, f"流式回复内容过短：{len(full)}字"
        print(f"  流式回复长度：{len(full)} 字")

    run_test_case("天气查询流式全链路测试", test_weather_stream)

    # 测试2：多意图 ReAct 循环（机票+天气，触发规划→执行→反思→汇总）
    def test_multi_intent():
        res = _call_api("帮我查2026年5月1日北京到成都的机票，再看下明天那边天气怎么样", timeout=180)
        assert res["status"] == "success", f"接口状态异常：{res['status']}"
        assert len(res["message"]) > 30, f"多意图回复内容过短：{len(res['message'])}字"

    run_test_case("多意图ReAct循环测试", test_multi_intent)

    # 测试3：票务查询（单意图，测试 TicketAssistant）
    def test_train_ticket():
        res = _call_api("帮我查北京到上海的高铁票，明天出发")
        assert res["status"] == "success", f"接口状态异常：{res['status']}"
        assert len(res["message"]) > 10

    run_test_case("高铁票务查询测试", test_train_ticket)

    # 测试4：行程查询（单意图，测试 TripAssistant——旅游团语义搜索）
    def test_tour_search():
        res = _call_api("成都出发看雪山的短途旅行团")
        assert res["status"] == "success", f"接口状态异常：{res['status']}"
        assert len(res["message"]) > 15

    run_test_case("旅游团语义搜索测试", test_tour_search)

    # 测试5：景点推荐（本地 LLM 处理，不经过 A2A）
    def test_attraction():
        res = _call_api("推荐几个北京必去景点")
        assert res["status"] == "success"
        assert len(res["message"]) > 30

    run_test_case("景点推荐（本地LLM）测试", test_attraction)

    # 测试6：双层缓存命中验证
    def test_cache_hit():
        # 使用简单天气查询（可缓存意图+不会触发追问→cacheable=True）
        test_msg = "帮我查一下北京明天的天气怎么样"
        # 第一次调用，缓存未命中
        res1 = _call_api(test_msg)
        # 第二次相同消息，应命中 Redis 精确缓存
        res2 = _call_api(test_msg)
        print(f"  第一次 cached={res1.get('cached')}，第二次 cached={res2.get('cached')}")
        assert res2.get("cached") == True, "第二次相同请求应命中缓存"
        assert res1["message"] == res2["message"], "缓存命中的消息应与原始一致"

    run_test_case("双层缓存读写命中测试", test_cache_hit)

    # 测试7：异步任务提交 + 轮询结果（测试 /api/chat_async + /api/chat_result）
    def test_async_flow():
        test_msg = "帮我查一下上海明天的天气怎么样"
        submit_res = _call_async(test_msg)
        if submit_res.get("cached"):
            print("  异步接口命中缓存，流程正常")
            return
        redis_key = submit_res.get("redis_key", "")
        assert redis_key, "异步提交未返回 redis_key"
        print(f"  任务标识 redis_key={redis_key}，开始轮询，最多 120 秒")
        for poll_times in range(1, 121):
            poll_data = _poll_result(test_msg)
            if poll_data.get("status") == "completed":
                assert "message" in poll_data, "异步结果缺少 message 字段"
                print(f"  第 {poll_times} 次轮询完成，回复长度：{len(poll_data['message'])} 字")
                return
            time.sleep(1)
        raise Exception("轮询 120 秒未拿到完成结果，异步任务超时")

    run_test_case("异步任务提交+轮询完整流程测试", test_async_flow)

    # 测试8：健康检查（验证各 A2A 服务 /health 端点）
    def test_health_endpoints():
        all_ok = True
        all_ok &= _check_health("A2A天气", f"http://127.0.0.1:{6001}")
        all_ok &= _check_health("A2A票务", f"http://127.0.0.1:{6002}")
        all_ok &= _check_health("A2A行程", f"http://127.0.0.1:{6003}")
        all_ok &= _check_health("API网关", f"http://127.0.0.1:{8888}")
        assert all_ok, "存在服务 health 检查失败"

    run_test_case("各服务健康检查测试", test_health_endpoints)

    # 所有用例全部执行完毕
    print("\n==================== 所有测试全部执行完成，无失败用例 ====================")
    print("\n自动关闭所有服务...")
    _stop_all()
    print("程序执行结束")

# 单独执行停止服务命令
if __name__ == "__main__":
    if "--stop" in sys.argv:
        _stop_all()
    else:
        main()