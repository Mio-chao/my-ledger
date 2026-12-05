#!/usr/bin/env python3
"""第 11 关考卷：退款要抵掉支出，而且按月看

你的要求原话：
    「退款退回来的金额，不要算在收入里面，与之前的支出相抵」
    「按月来」

所以核心是两件事：
    1. 净支出 = 支出合计 − 退款合计；退款不进收入。
    2. 所有统计按月份分组，每个月各算各的。

接口约定（照这个来，别自己改）：
    GET /api/summary                    → 全部数据
    GET /api/summary?month=YYYY-MM      → 只算该月
    GET /api/transactions               → 全部流水
    GET /api/transactions?month=YYYY-MM → 只返回该月

    返回字段仍然是 {"spend","income","count"}，其中 spend 是**净支出**。
    不传 month 时行为保持不变（全量），这样前九关不会被打破。

看板要求：
    <input type="month" id="month-picker">，默认当月，
    切换月份时用 ?month= 重新拉数据。

用法：  python3 check11.py
"""
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER = HERE / "server.py"


def ev(source: str, ts: str, amount: float, direction: str, kind: str):
    return {
        "source": source,
        "ts": ts,
        "parsed": {
            "amount": amount,
            "direction": direction,
            "kind": kind,
            "merchant": None,
            "tail": None,
        },
    }


# 跨两个月的账，含退款、收入、转账
BATCH = [
    ev("bank_sms", "2026-10-05 12:00:00", 100.0, "out", "spend"),
    ev("bank_sms", "2026-10-20 12:00:00", 20.0, "in", "refund"),
    ev("alipay", "2026-11-02 12:00:00", 30.0, "out", "spend"),
    ev("bank_sms", "2026-11-03 12:00:00", 500.0, "in", "income"),
    ev("bank_sms", "2026-11-04 12:00:00", 200.0, "out", "transfer"),
    ev("alipay", "2026-11-10 12:00:00", 50.0, "in", "refund"),
]

# 期望值：spend 是净支出（支出 − 退款），income 只算 kind=income
EXPECT = [
    ("全部（不传 month）", "/api/summary", {"spend": 60.0, "income": 500.0, "count": 6}),
    ("2026 年 10 月", "/api/summary?month=2026-10", {"spend": 80.0, "income": 0.0, "count": 2}),
    ("2026 年 11 月", "/api/summary?month=2026-11", {"spend": -20.0, "income": 500.0, "count": 4}),
]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port: int, db_path: str):
    proc = subprocess.Popen(
        [sys.executable, str(SERVER), "--port", str(port), "--db", db_path],
        cwd=str(HERE),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    for _ in range(100):
        if proc.poll() is not None:
            return proc, ((proc.stderr.read() or "").strip()[:200] or "服务启动即退出")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                time.sleep(0.3)
                return proc, None
        except OSError:
            time.sleep(0.1)
    return proc, "服务启动超时"


def req(port: int, method: str, path: str, body=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=8) as resp:
            raw = resp.read().decode()
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()[:200]
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc)


def main() -> int:
    print()
    print("  第 11 关验收：退款冲减支出 + 按月统计")
    print("  " + "-" * 56)

    port = free_port()
    tmpdir = tempfile.mkdtemp(prefix="ledger_exam11_")
    db_path = str(Path(tmpdir) / "exam.db")
    proc, err = start_server(port, db_path)
    if err:
        print(f"  [失败] 服务起不来：{err}")
        return 1

    passed = failed = 0
    try:
        code, resp = req(port, "POST", "/ingest", {"events": BATCH})
        if code != 200:
            print(f"  [失败] 写入测试数据失败：{code} {resp}")
            return 1

        print()
        print("=" * 62)
        print("A 组：汇总（spend 必须是净支出，退款不进收入）")
        print("=" * 62)
        for name, path, want in EXPECT:
            code, data = req(port, "GET", path)
            if code != 200 or not isinstance(data, dict):
                print(f"  [FAIL] {name} —— 接口返回 {code}")
                failed += 1
                continue
            bad = []
            for key, expected in want.items():
                got = data.get(key)
                if key == "count":
                    if got != expected:
                        bad.append(f"count 期望 {expected} 实得 {got}")
                else:
                    try:
                        if abs(float(got) - expected) > 0.005:
                            bad.append(f"{key} 期望 {expected:.2f} 实得 {got}")
                    except (TypeError, ValueError):
                        bad.append(f"{key} 不是数字：{got!r}")
            if bad:
                print(f"  [FAIL] {name} —— " + "；".join(bad))
                failed += 1
            else:
                print(f"  [PASS] {name} —— 净支出 {want['spend']:.2f}，收入 {want['income']:.2f}，{want['count']} 笔")
                passed += 1

        print()
        print("=" * 62)
        print("B 组：流水按月过滤")
        print("=" * 62)
        code, data = req(port, "GET", "/api/transactions?month=2026-10")
        rows = data.get("data") if isinstance(data, dict) else None
        if code != 200 or not isinstance(rows, list):
            print(f"  [FAIL] 2026 年 10 月流水 —— 接口返回 {code}")
            failed += 1
        elif len(rows) != 2:
            print(f"  [FAIL] 2026 年 10 月流水 —— 期望 2 条，实得 {len(rows)} 条")
            failed += 1
        elif any(not str(r.get("ts", "")).startswith("2026-10") for r in rows):
            print("  [FAIL] 2026 年 10 月流水 —— 混进了别的月份的数据")
            failed += 1
        else:
            print("  [PASS] 2026 年 10 月流水 —— 只有 10 月的 2 条")
            passed += 1

        code, data = req(port, "GET", "/api/transactions")
        rows = data.get("data") if isinstance(data, dict) else None
        if code == 200 and isinstance(rows, list) and len(rows) == 6:
            print("  [PASS] 不传 month 时仍然返回全部 6 条（兼容旧行为）")
            passed += 1
        else:
            got = len(rows) if isinstance(rows, list) else "非数组"
            print(f"  [FAIL] 不传 month 时应返回全部 6 条，实得 {got}")
            failed += 1

        print()
        print("=" * 62)
        print("C 组：看板有月份切换")
        print("=" * 62)
        code, html = req(port, "GET", "/")
        if code == 200 and isinstance(html, str):
            problems = []
            if 'id="month-picker"' not in html:
                problems.append('缺少 <input type="month" id="month-picker">')
            if "month=" not in html:
                problems.append("页面没有用 ?month= 参数去请求数据")
            if problems:
                print("  [FAIL] 月份切换 —— " + "；".join(problems))
                failed += 1
            else:
                print("  [PASS] 月份切换 —— 控件和 ?month= 请求都在")
                passed += 1
        else:
            print(f"  [FAIL] 首页返回 {code}")
            failed += 1

        print()
        print("-" * 62)
        print(f"  结果：{passed} 通过 / {failed} 失败")
        print("-" * 62)
        if failed:
            print()
            print("提示：")
            print("  A 组「全部」不对 → 退款没冲减支出，或退款被算进了收入")
            print("  A 组某个月不对 → month 参数没生效，或者过滤月份的方式不对")
            print("  11 月出现负数是对的：那个月退的比花的多，净支出就是负的")
            return 1
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
