#!/usr/bin/env python3
"""第 13 关考卷：银行退款是「收入」措辞，也要和支出相抵

事故还原（2026-11-15 真实数据）：
    14:28:46  建行「支出人民币1.10元」   → spend  ✅
    14:29:36  建行「收入人民币1.10元」   → income ❌ 这其实是退款！
    14:29:38  支付宝「0.95元免密扣款」   → spend  ✅
    14:30:01  支付宝「收到0.95元退款」   → refund ✅（支付宝会说"退款"两个字）

银行退钱不说"退款"，说"收入"。结果支出没被抵掉，收入还虚增。

规则（照这个来，别自己发挥）：
    在服务端入库管线（merge_events）里做「冲正配对」：
    一条 kind=income 的事件，若能与一条**更早**的 kind=spend 事件配对：
        - 同来源（source 相同）
        - 金额相同（容差 0.01）
        - 时间差 ≤ 5 分钟（0 秒也不行——同一笔不配自己）
        - **每笔支出最多被配对一次**
    则把该收入的 kind 改为 refund（汇总自动冲减支出、不进收入）。

    不满足配对条件的收入（发工资、真转账）一律保持 income。
    跨来源不配对（建行的退款回建行卡，来源一致；别的来源不碰）。
    超过时间窗不配对。

实现位置要求：
    必须改在 server.py 的 merge_events 管线里（/ingest 和 /hook 共用路径）。
    因为 read_transactions 每次都从 events 重新合并，改对了历史数据会自动修正。

用法：  python3 check13.py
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


CCB = "com.chinamworld.main"   # 建行 App 推送
ALIPAY = "alipay"              # 支付宝通知
BANK = "bank_sms"              # 银行短信

# 12 条事件，覆盖：正常配对 / 原生退款 / 真收入 / 超窗 / 跨来源 / 一笔支出只抵一笔
BATCH = [
    ev(CCB,    "2026-11-15 14:28:46", 1.10,  "out", "spend"),    # 建行花 1.10
    ev(CCB,    "2026-11-15 14:29:36", 1.10,  "in",  "income"),   # 50秒后建行"收入"1.10 → 应转 refund
    ev(ALIPAY, "2026-11-15 14:29:38", 0.95,  "out", "spend"),    # 支付宝花 0.95
    ev(ALIPAY, "2026-11-15 14:30:01", 0.95,  "in",  "refund"),   # 支付宝原生退款 → 本来就对
    ev(BANK,   "2026-11-15 16:00:00", 500.0, "in",  "income"),   # 真收入（发工资）→ 保持 income
    ev(BANK,   "2026-11-15 17:00:00", 8.00,  "out", "spend"),
    ev(BANK,   "2026-11-15 17:10:00", 8.00,  "in",  "income"),   # 超过5分钟 → 不配对，保持 income
    ev(BANK,   "2026-11-15 18:00:00", 3.00,  "out", "spend"),
    ev(ALIPAY, "2026-11-15 18:01:00", 3.00,  "in",  "income"),   # 跨来源 → 不配对，保持 income
    ev(BANK,   "2026-11-15 19:00:00", 2.00,  "out", "spend"),
    ev(BANK,   "2026-11-15 19:01:00", 2.00,  "in",  "income"),   # 配对 → refund
    ev(BANK,   "2026-11-15 19:03:00", 2.50,  "in",  "income"),   # 金额不同无对应支出 → 保持 income
]

# spend(out)=1.10+0.95+8+3+2=15.05；refund=1.10+0.95+2.00=4.05 → 净支出 11.00
# income=500+8+3+2.50=513.50；共 12 笔
EXPECT_SUMMARY = {"spend": 11.00, "income": 513.50, "count": 12}

# (说明, 时间戳, 期望kind)
EXPECT_KINDS = [
    ("建行「收入」1.10 配对成退款", "2026-11-15 14:29:36", "refund"),
    ("真收入 500 保持 income",      "2026-11-15 16:00:00", "income"),
    ("超窗的 8.00 保持 income",     "2026-11-15 17:10:00", "income"),
    ("跨来源的 3.00 保持 income",   "2026-11-15 18:01:00", "income"),
    ("金额不同的 2.50 保持 income", "2026-11-15 19:03:00", "income"),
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
    print("  第 13 关验收：银行「收入」措辞的退款也要冲减支出")
    print("  " + "-" * 56)

    port = free_port()
    tmpdir = tempfile.mkdtemp(prefix="ledger_exam13_")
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
        print("A 组：汇总（净支出 11.00 = 花15.05 − 退款4.05）")
        print("=" * 62)
        code, data = req(port, "GET", "/api/summary")
        if code != 200 or not isinstance(data, dict):
            print(f"  [FAIL] 汇总 —— 接口返回 {code}")
            failed += 1
        else:
            bad = []
            for key, expected in EXPECT_SUMMARY.items():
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
                print(f"  [FAIL] 汇总 —— " + "；".join(bad))
                failed += 1
            else:
                print(f"  [PASS] 汇总 —— 净支出 {EXPECT_SUMMARY['spend']:.2f}，"
                      f"收入 {EXPECT_SUMMARY['income']:.2f}，{EXPECT_SUMMARY['count']} 笔")
                passed += 1

        print()
        print("=" * 62)
        print("B 组：逐条事件的 kind 判定")
        print("=" * 62)
        code, data = req(port, "GET", "/api/transactions")
        rows = data.get("data") if isinstance(data, dict) else None
        if code != 200 or not isinstance(rows, list):
            print(f"  [FAIL] 流水 —— 接口返回 {code}")
            failed += 1
            rows = []
        for name, ts, want_kind in EXPECT_KINDS:
            row = next((r for r in rows if r.get("ts") == ts), None)
            if row is None:
                print(f"  [FAIL] {name} —— 找不到 {ts} 这笔")
                failed += 1
            elif row.get("kind") != want_kind:
                print(f"  [FAIL] {name} —— 期望 kind={want_kind}，实得 {row.get('kind')}")
                failed += 1
            else:
                print(f"  [PASS] {name}")
                passed += 1

        print()
        print("=" * 62)
        if failed == 0:
            print(f"  结果：{passed} 通过 / 0 失败 —— 第 13 关通过！")
        else:
            print(f"  结果：{passed} 通过 / {failed} 失败")
        print("=" * 62)
        return 0 if failed == 0 else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
