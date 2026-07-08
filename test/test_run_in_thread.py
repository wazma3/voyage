""" A2A SERVER 参数run_in_thread
run_in_thread=False 有效性验证
================================
对比：串行执行（run_in_thread=False的效果）vs 多线程并发（run_in_thread=True的效果）

运行方式：
    python -m test.test_run_in_thread

前提：MySQL 在线，voyage 数据库存在
"""

import threading
import time
from utils import MySQLManager

NUM_OPS = 20                # 操作次数（串行=顺序执行，并发=线程数）


def sequential_test(db: MySQLManager):
    """
    模拟 run_in_thread=False：
    所有查询在同一条线程上顺序执行 —— 不会同时抢_db
    """
    print("\n[测试A] 串行执行（模拟 run_in_thread=False）")
    print(f"        同线程顺序执行 {NUM_OPS} 次查询...")
    errors = 0
    for i in range(NUM_OPS):
        try:
            result = db.fetch_all(f"SELECT {i} AS val")
            if result is None or len(result) == 0:
                errors += 1
        except Exception as e:
            print(f"    ❌ 第{i}次异常: {e}")
            errors += 1
    if errors == 0:
        print(f"    ✅ 全部 {NUM_OPS} 次成功，零异常")
    else:
        print(f"    ⚠️  {errors} 次异常")
    return errors


def concurrent_test(db: MySQLManager):
    """
    模拟 run_in_thread=True：
    多线程同时抢同一个 _db —— pymysql 连接不是线程安全的
    """
    print("\n[测试B] 多线程并发（模拟 run_in_thread=True）")
    print(f"        {NUM_OPS} 个线程同时抢同一个 _db...")
    barrier = threading.Barrier(NUM_OPS)
    errors = []

    def worker(i):
        barrier.wait()  # 所有线程同时释放
        try:
            db.fetch_all(f"SELECT SLEEP(0.2), {i} AS val")
        except Exception as e:
            errors.append(str(e))

    threads = [threading.Thread(target=worker, args=(i,), daemon=True)
               for i in range(NUM_OPS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    if errors:
        print(f"    ❌ {len(errors)} 个线程报错，典型错误：")
        for e in errors[:3]:
            print(f"      {e[:80]}...")
    else:
        print(f"    ✅ 全部成功（罕见，多跑几次可能触发）")
    return len(errors)


def main():
    print("=" * 60)
    print("  run_in_thread=False 有效性验证")
    print("=" * 60)

    # ── 串行测试 ────────────────────────────────────────
    db_a = MySQLManager()
    seq_err = sequential_test(db_a)

    # ── 并发测试 ────────────────────────────────────────
    time.sleep(0.5)
    db_b = MySQLManager()
    conc_err = concurrent_test(db_b)

    # ── 结论 ────────────────────────────────────────────
    print("\n" + "=" * 60)
    print(f"  串行异常={seq_err}    并发异常={conc_err}")
    print("=" * 60)

    if seq_err == 0 and conc_err > 0:
        print("\n✅ 结论：run_in_thread=False 有效。")
        print("   串行执行（同线程）→ 安全，共享 _db 没问题")
        print("   并发执行（多线程）→ 崩了，共享 _db 不安全")
        print("   FastMCP 设 run_in_thread=False 后所有查询跑在同一条线程上 → 安全")
    elif seq_err == 0 and conc_err == 0:
        print("\n并发测试未触发异常（竞争是概率性的），多跑几次即可。")
        print("串行始终安全。")
    else:
        print("\n串行也出错了，请检查 MySQL 连接。")


if __name__ == "__main__":
    main()
