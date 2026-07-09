"""
Voyage智途A2A 压力测试脚本
============================
测试 3 个对话接口：
  1. POST /api/chat         — 同步对话
  2. POST /api/chat/stream   — SSE 流式对话
  3. POST /api/chat_async + /api/chat_result — 异步提交 + 轮询

用法：
  python stress_test.py                    # 完整测试（单实例 + 双实例）
  python stress_test.py --round single     # 仅测单实例
  python stress_test.py --round scale      # 仅测双实例（水平扩展）
"""
import os
import sys
import json
import time
import uuid
import argparse
import requests
import statistics
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# ===================== 配置 =====================
BASE_URL = "http://192.168.88.101:8888"
SAMPLES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_samples.json")
RESULTS_DIR = os.path.dirname(os.path.abspath(__file__))

# 每个难度等级选取的样本 ID（各 1 条，共 4 条）
# 选择标准：覆盖不同意图组合，避免同类型重复
SELECTED_IDS = {
    "simple":    ["S03"],       # 单意图-天气
    "medium":    ["M13"],       # 双意图-机票+火车
    "difficult": ["D04"],       # 双意图-演唱会+天气
    "complex":   ["C01"],       # 五意图-标杆复杂请求
}

# 并发级别（1=基线串行, 2=并发压力, 4=极限并发）
CONCURRENCY_LEVELS = [1, 2, 4]

# 异步轮询配置
ASYNC_POLL_INTERVAL = 10   # 每 10 秒轮询一次
ASYNC_POLL_TIMEOUT = 600   # 最长等待 10 分钟

# 请求超时
REQUEST_TIMEOUT = 600      # 单次请求最长 10 分钟


# ===================== 工具函数 =====================
def load_samples() -> list:
    """加载并筛选测试样本"""
    with open(SAMPLES_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    selected = []
    for level, ids in SELECTED_IDS.items():
        for item in data[level]:
            if item["id"] in ids:
                item["difficulty"] = level
                selected.append(item)
    return selected


def gen_user_id(prefix: str) -> str:
    """生成唯一 user_id，避免缓存命中和记忆干扰"""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def clear_user_cache(user_id: str):
    """清空指定用户的记忆 + 缓存"""
    try:
        requests.post(f"{BASE_URL}/api/memory/clear",
                      params={"user_id": user_id}, timeout=10)
    except Exception:
        pass


# ===================== 接口测试函数 =====================
def test_sync_chat(user_id: str, message: str, sample_id: str) -> dict:
    """测试 POST /api/chat（同步对话）"""
    result = {
        "sample_id": sample_id,
        "endpoint": "/api/chat",
        "user_id": user_id,
        "message": message,
        "start_time": datetime.now().isoformat(),
    }
    try:
        t0 = time.time()
        resp = requests.post(
            f"{BASE_URL}/api/chat",
            json={"user_id": user_id, "message": message},
            timeout=REQUEST_TIMEOUT
        )
        elapsed = time.time() - t0
        result.update({
            "status_code": resp.status_code,
            "response_time_sec": round(elapsed, 2),
            "success": resp.status_code == 200,
            "response_body": resp.json(),
        })
    except Exception as e:
        result.update({
            "status_code": None,
            "response_time_sec": round(time.time() - t0, 2),
            "success": False,
            "error": str(e),
        })
    result["end_time"] = datetime.now().isoformat()
    return result


def test_stream_chat(user_id: str, message: str, sample_id: str) -> dict:
    """测试 POST /api/chat/stream（SSE 流式对话）"""
    result = {
        "sample_id": sample_id,
        "endpoint": "/api/chat/stream",
        "user_id": user_id,
        "message": message,
        "start_time": datetime.now().isoformat(),
    }
    try:
        t0 = time.time()
        resp = requests.post(
            f"{BASE_URL}/api/chat/stream",
            json={"user_id": user_id, "message": message},
            timeout=REQUEST_TIMEOUT,
            stream=True
        )
        # 收集完整 SSE 内容
        chunks = []
        first_chunk_time = None
        for line in resp.iter_lines(decode_unicode=True):
            if line and line.startswith("data: "):
                data_str = line[6:]  # 去掉 "data: "
                if data_str == "[DONE]":
                    break
                if first_chunk_time is None:
                    first_chunk_time = time.time() - t0
                try:
                    chunk_data = json.loads(data_str)
                    chunks.append(chunk_data.get("chunk", ""))
                except json.JSONDecodeError:
                    chunks.append(data_str)

        elapsed = time.time() - t0
        full_text = "".join(chunks)
        result.update({
            "status_code": resp.status_code,
            "response_time_sec": round(elapsed, 2),
            "first_chunk_sec": round(first_chunk_time, 2) if first_chunk_time else None,
            "total_chunks": len(chunks),
            "full_response_text": full_text,
            "success": resp.status_code == 200 and len(full_text) > 0,
            "response_body": {"status": "success", "message": full_text, "chunks": len(chunks)},
        })
    except Exception as e:
        result.update({
            "status_code": None,
            "response_time_sec": round(time.time() - t0, 2),
            "success": False,
            "error": str(e),
        })
    result["end_time"] = datetime.now().isoformat()
    return result


def test_async_chat(user_id: str, message: str, sample_id: str) -> dict:
    """测试 POST /api/chat_async + /api/chat_result（异步提交 + 轮询）"""
    result = {
        "sample_id": sample_id,
        "endpoint": "/api/chat_async",
        "user_id": user_id,
        "message": message,
        "start_time": datetime.now().isoformat(),
    }
    try:
        t0 = time.time()
        # Step 1: 提交异步任务
        submit_resp = requests.post(
            f"{BASE_URL}/api/chat_async",
            json={"user_id": user_id, "message": message},
            timeout=30
        )
        submit_data = submit_resp.json()
        submit_time = time.time() - t0

        # 如果缓存命中直接返回
        if submit_data.get("status") == "completed":
            result.update({
                "status_code": submit_resp.status_code,
                "response_time_sec": round(submit_time, 2),
                "success": True,
                "cached": True,
                "response_body": submit_data,
            })
            result["end_time"] = datetime.now().isoformat()
            return result

        # Step 2: 轮询结果
        poll_count = 0
        final_data = None
        while time.time() - t0 < ASYNC_POLL_TIMEOUT:
            time.sleep(ASYNC_POLL_INTERVAL)
            poll_count += 1
            poll_resp = requests.post(
                f"{BASE_URL}/api/chat_result",
                json={"user_id": user_id, "message": message},
                timeout=30
            )
            poll_data = poll_resp.json()
            if poll_data.get("status") == "completed":
                final_data = poll_data
                break

        elapsed = time.time() - t0
        result.update({
            "status_code": submit_resp.status_code,
            "response_time_sec": round(elapsed, 2),
            "submit_time_sec": round(submit_time, 2),
            "poll_count": poll_count,
            "success": final_data is not None,
            "response_body": final_data or {"status": "timeout"},
        })
    except Exception as e:
        result.update({
            "status_code": None,
            "response_time_sec": round(time.time() - t0, 2),
            "success": False,
            "error": str(e),
        })
    result["end_time"] = datetime.now().isoformat()
    return result


# ===================== 测试执行引擎 =====================
ENDPOINT_FUNCS = {
    "/api/chat": test_sync_chat,
    "/api/chat/stream": test_stream_chat,
    "/api/chat_async": test_async_chat,
}


def run_test_round(samples: list, endpoint: str, concurrency: int,
                   run_label: str) -> list:
    """
    执行一轮测试
    :param samples: 测试样本列表
    :param endpoint: 接口路径
    :param concurrency: 并发数
    :param run_label: 测试标签（如 "single_c1"）
    :return: 结果列表
    """
    test_func = ENDPOINT_FUNCS[endpoint]
    results = []

    print(f"\n{'='*60}")
    print(f"[{run_label}] 接口={endpoint}  并发={concurrency}  样本数={len(samples)}")
    print(f"{'='*60}")

    # 为每个请求生成独立 user_id 并清空缓存
    tasks = []
    for sample in samples:
        uid = gen_user_id(f"stress_{run_label}")
        clear_user_cache(uid)
        tasks.append((uid, sample["message"], sample["id"]))

    t_start = time.time()

    if concurrency == 1:
        # 串行执行
        for uid, msg, sid in tasks:
            print(f"  [{sid}] 发送请求...", end=" ", flush=True)
            r = test_func(uid, msg, sid)
            r["run_label"] = run_label
            r["concurrency"] = concurrency
            results.append(r)
            status = "OK" if r["success"] else "FAIL"
            print(f"{status} ({r['response_time_sec']}s)")
    else:
        # 并发执行
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            future_map = {}
            for uid, msg, sid in tasks:
                future = pool.submit(test_func, uid, msg, sid)
                future_map[future] = sid

            for future in as_completed(future_map):
                sid = future_map[future]
                r = future.result()
                r["run_label"] = run_label
                r["concurrency"] = concurrency
                results.append(r)
                status = "OK" if r["success"] else "FAIL"
                print(f"  [{sid}] {status} ({r['response_time_sec']}s)")

    total_time = time.time() - t_start
    print(f"  本轮总耗时: {total_time:.1f}s")

    return results


def compute_summary(results: list) -> dict:
    """计算统计摘要"""
    if not results:
        return {}

    times = [r["response_time_sec"] for r in results if r["success"]]
    all_times = [r["response_time_sec"] for r in results]
    success_count = sum(1 for r in results if r["success"])

    summary = {
        "total_requests": len(results),
        "success_count": success_count,
        "fail_count": len(results) - success_count,
        "success_rate": f"{success_count / len(results) * 100:.1f}%",
        "total_wall_time_sec": round(
            sum(r["response_time_sec"] for r in results), 2),
    }

    if times:
        summary["response_time"] = {
            "min_sec": round(min(times), 2),
            "max_sec": round(max(times), 2),
            "mean_sec": round(statistics.mean(times), 2),
            "median_sec": round(statistics.median(times), 2),
            "stdev_sec": round(statistics.stdev(times), 2) if len(times) > 1 else 0,
            "p50_sec": round(sorted(times)[len(times) // 2], 2),
            "p90_sec": round(sorted(times)[int(len(times) * 0.9)], 2) if len(times) >= 10 else None,
        }

    # 按难度统计
    by_difficulty = {}
    for r in results:
        # 从 sample_id 推断难度
        sid = r["sample_id"]
        if sid.startswith("S"):
            diff = "simple"
        elif sid.startswith("M"):
            diff = "medium"
        elif sid.startswith("D"):
            diff = "difficult"
        else:
            diff = "complex"
        by_difficulty.setdefault(diff, []).append(r)

    summary["by_difficulty"] = {}
    for diff, rs in by_difficulty.items():
        dtimes = [r["response_time_sec"] for r in rs if r["success"]]
        summary["by_difficulty"][diff] = {
            "total": len(rs),
            "success": sum(1 for r in rs if r["success"]),
            "avg_time_sec": round(statistics.mean(dtimes), 2) if dtimes else None,
        }

    return summary


# ===================== 主流程 =====================
def run_all_tests(round_name: str):
    """执行一轮完整测试（所有接口 × 所有并发级别）"""
    samples = load_samples()
    all_results = []
    all_summaries = {}

    print(f"\n{'#'*70}")
    print(f"# 开始测试: {round_name}")
    print(f"# 样本数: {len(samples)}  接口数: {len(ENDPOINT_FUNCS)}  并发级别: {CONCURRENCY_LEVELS}")
    print(f"# 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'#'*70}")

    for endpoint in ENDPOINT_FUNCS:
        for concurrency in CONCURRENCY_LEVELS:
            label = f"{round_name}_{endpoint.replace('/', '_')}_{concurrency}c"
            results = run_test_round(samples, endpoint, concurrency, label)
            all_results.extend(results)

            key = f"{endpoint}|concurrency={concurrency}"
            all_summaries[key] = compute_summary(results)

    # 打印汇总
    print(f"\n{'='*70}")
    print(f"  汇总: {round_name}")
    print(f"{'='*70}")
    for key, summary in all_summaries.items():
        rt = summary.get("response_time", {})
        print(f"\n  [{key}]")
        print(f"    成功: {summary['success_count']}/{summary['total_requests']} "
              f"({summary['success_rate']})")
        if rt:
            print(f"    响应时间: min={rt['min_sec']}s  max={rt['max_sec']}s  "
                  f"mean={rt['mean_sec']}s  median={rt['median_sec']}s")

    return all_results, all_summaries


def save_results(results: list, summaries: dict, round_name: str):
    """保存测试结果到 JSON 文件"""
    output = {
        "test_info": {
            "round_name": round_name,
            "timestamp": datetime.now().isoformat(),
            "base_url": BASE_URL,
            "samples_used": [s["id"] for ids in SELECTED_IDS.values() for s in
                             load_samples() if s["id"] in ids],
            "concurrency_levels": CONCURRENCY_LEVELS,
            "endpoints_tested": list(ENDPOINT_FUNCS.keys()),
        },
        "summaries": summaries,
        "detailed_results": results,
    }

    filename = f"stress_test_results_{round_name}.json"
    filepath = os.path.join(RESULTS_DIR, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2, default=str)

    print(f"\n结果已保存: {filepath}")
    return filepath


def main():
    parser = argparse.ArgumentParser(description="Voyage智途A2A 压力测试")
    parser.add_argument("--round", choices=["single", "scale", "all"],
                        default="all", help="测试轮次: single=单实例, scale=双实例, all=全部")
    args = parser.parse_args()

    print("=" * 70)
    print("  Voyage智途A2A 压力测试")
    print(f"  目标: {BASE_URL}")
    print(f"  时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 70)

    # 健康检查
    try:
        resp = requests.get(f"{BASE_URL}/health", timeout=10)
        print(f"  健康检查: {resp.json()}")
    except Exception as e:
        print(f"  健康检查失败: {e}")
        print("  请确认服务已启动！")
        sys.exit(1)

    all_results = []
    all_summaries = {}

    if args.round in ("single", "all"):
        results, summaries = run_all_tests("single_instance")
        all_results.extend(results)
        all_summaries.update(summaries)
        save_results(results, summaries, "single_instance")

    if args.round in ("scale", "all"):
        input("\n⚠️  请确认已完成水平扩展（7个服务各2实例），按 Enter 继续...")
        results, summaries = run_all_tests("scaled_instance")
        all_results.extend(results)
        all_summaries.update(summaries)
        save_results(results, summaries, "scaled_instance")

    # 保存合并结果
    if args.round == "all":
        save_results(all_results, all_summaries, "full_comparison")

    print("\n✅ 全部测试完成！")


if __name__ == "__main__":
    main()
