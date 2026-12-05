#!/usr/bin/env python3
"""第 6 关验收：启动你的 server.py，发请求、重启、再发请求。

用法：python3 check6.py
"""
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def p(amount, direction, merchant, tail, kind):
    return {"amount": amount, "direction": direction,
            "merchant": merchant, "tail": tail, "kind": kind}


def ev(source, ts, parsed):
    return {"source": source, "ts": ts, "parsed": parsed}


# 5 条推送事件：其中两条是同一笔（应合并），一笔转账，一笔工资
BATCH_1 = [
    ev("wechat", "2026-11-09 20:16:05", p(19.9, "out", "瑞幸咖啡", None, "spend")),
    ev("bank_sms", "2026-11-09 20:16:20", p(19.9, "out", None, "8823", "spend")),
    ev("wechat", "2026-11-09 20:20:00", p(12.5, "out", "滴滴出行", None, "spend")),
    ev("bank_sms", "2026-11-09 18:00:00", p(2000.0, "out", "张伟", "8823", "transfer")),
    ev("bank_sms", "2026-11-05 10:00:00", p(18500.0, "in", None, "8823", "income")),
]


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_server(port: int, db_path: str):
    script = HERE / "server.py"
    if not script.exists():
        return None, "找不到 server.py（要和 check6.py 放在同一个文件夹里）"
    proc = subprocess.Popen(
        [sys.executable, str(script), "--port", str(port), "--db", db_path],
        cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    deadline = time.time() + 15
    while time.time() < deadline:
        if proc.poll() is not None:  # 进程退了 = 启动失败
            err = (proc.stderr.read() or b"").decode(errors="replace")
            lines = [l for l in err.strip().splitlines() if l.strip()][-5:]
            return None, "server.py 启动即退出：\n      " + "\n      ".join(lines or ["(无输出)"])
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return proc, None
        except OSError:
            time.sleep(0.3)
    proc.terminate()
    return None, "15 秒内没连上服务端口，启动超时"


def req(port: int, method: str, path: str, body=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception as e:  # noqa: BLE001
        return None, {"_error": str(e)}


def stop(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def find_txn(txns: list, amount: float, direction: str, kind: str):
    for t in txns:
        try:
            if abs(float(t.get("amount")) - amount) < 0.005 and \
               t.get("direction") == direction and t.get("kind") == kind:
                return t
        except (TypeError, ValueError):
            continue
    return None


def main() -> int:
    print()
    print("  第 6 关验收：存储 + 接口（服务启动 / 入库去重 / 分类 / 幂等 / 持久化）")
    print("  " + "-" * 56)
    bad_total = 0
    port = free_port()
    tmpdir = tempfile.mkdtemp(prefix="ledger_exam_")
    db_path = str(Path(tmpdir) / "exam.db")   # 每次考卷用全新库，不受上次运行影响
    proc, err = start_server(port, db_path)
    if err:
        print(f"\n  失败  {err}")
        print("\n  提示：先自己跑 python3 server.py --port 8787 --db /tmp/t.db 看看报什么错。")
        if "unrecognized arguments" in err or "--db" in err:
            print("      看起来 server.py 还没支持 --db 参数（题目里的第 3 条硬性要求）。")
        shutil.rmtree(tmpdir, ignore_errors=True)
        return 1
    try:
        # ── 1. 首批推送：5 条事件，其中 2 条是同一笔 → 应存 4 笔
        code, resp = req(port, "POST", "/ingest", {"events": BATCH_1})
        if code != 200 or not resp.get("ok"):
            print(f"\n  失败  POST /ingest 返回 {code} {json.dumps(resp, ensure_ascii=False)[:120]}")
            print("      接口要求：响应 {\"ok\": true}")
            return 1
        code, resp = req(port, "GET", "/api/transactions")
        txns = resp.get("data") if isinstance(resp, dict) else None
        if code != 200 or not isinstance(txns, list):
            print(f"\n  失败  GET /api/transactions 返回 {code}，data 应该是数组")
            return 1

        def step(name, bad):
            nonlocal bad_total
            bad_total += len(bad)
            print(f"\n  [{'通过' if not bad else '失败'}] {name}")
            for b in bad:
                print(f"      {b}")

        b = []
        if len(txns) != 4:
            b.append(f"5 条事件里有 2 条是同一笔，应存 4 笔，你存了 {len(txns)} 笔")
        lucky = find_txn(txns, 19.9, "out", "spend")
        if lucky is None:
            b.append("找不到那笔 19.9 的消费（amount/direction/kind 对不上）")
        else:
            if sorted(lucky.get("sources") or []) != ["bank_sms", "wechat"]:
                b.append(f"同一笔合并后 sources 应该是 ['wechat','bank_sms']，你的是 {lucky.get('sources')}")
            if lucky.get("category") != "餐饮":
                b.append(f"瑞幸咖啡应该被分类为「餐饮」，你给的是 {lucky.get('category')!r}（入库时要调用分类）")
        zz = find_txn(txns, 2000.0, "out", "transfer")
        if zz is not None and zz.get("category") != "转账":
            b.append(f"转账的 category 应该是「转账」，你给的是 {zz.get('category')!r}")
        step("入库与去重（5 条事件 → 4 笔，合并来源，自动分类）", b)

        # ── 2. summary
        code, s = req(port, "GET", "/api/summary")
        b = []
        if code != 200:
            b.append(f"GET /api/summary 返回 {code}")
        else:
            spend, income, count = s.get("spend"), s.get("income"), s.get("count")
            if spend is None or abs(float(spend) - 32.4) > 0.01:
                b.append(f"spend 应为 32.4（19.9+12.5，转账不算），你给的是 {spend!r}")
            if income is None or abs(float(income) - 18500.0) > 0.01:
                b.append(f"income 应为 18500.0，你给的是 {income!r}")
            if count != 4:
                b.append(f"count 应为 4，你给的是 {count!r}")
        step("汇总接口（transfer 不计入收支）", b)

        # ── 3. 幂等：原样重发同一批，不能多记
        req(port, "POST", "/ingest", {"events": BATCH_1})
        code, resp = req(port, "GET", "/api/transactions")
        txns2 = resp.get("data") or []
        step("幂等（原样重发同一批事件，仍是 4 笔）",
             [] if len(txns2) == 4 else
             [f"重发后变成 {len(txns2)} 笔，说明重复推送会产生重复记录"])

        # ── 4. 持久化：重启服务，数据还在
        stop(proc)
        time.sleep(0.5)
        proc, err = start_server(port, db_path)
        if err:
            print(f"\n  失败  重启失败：{err}")
            return 1
        code, resp = req(port, "GET", "/api/transactions")
        txns3 = resp.get("data") or []
        step("持久化（重启服务后数据还在）",
             [] if len(txns3) == 4 else
             [f"重启后只剩 {len(txns3)} 笔，说明没存进数据库或每次启动清库"])

        # ── 5. 新数据进来
        req(port, "POST", "/ingest", {"events": [
            ev("wechat", "2026-11-09 20:30:00", p(12.5, "out", "滴滴出行", None, "spend"))]})
        code, resp = req(port, "GET", "/api/transactions")
        txns4 = resp.get("data") or []
        b = []
        if len(txns4) != 5:
            b.append(f"追加一笔 10 分钟后的同额消费应为第 5 笔，现在是 {len(txns4)} 笔")
        step("增量入库（10 分钟后的同额消费是新一笔）", b)

    finally:
        stop(proc)
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("\n  " + "-" * 56)
    if bad_total == 0:
        print("  第 6 关通过。可以来找我要第 7 关。")
        print()
        return 0
    print(f"  有 {bad_total} 项没过。改 server.py，再跑一次 python3 check6.py。")
    print("  考卷用的是临时数据库，不会污染你自己的数据，可以反复跑。")
    print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
