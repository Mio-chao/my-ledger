#!/usr/bin/env python3
"""第 10 关考卷：考卷过了，线上没生效

背景（真实事故）：
    第 9 关 13 条全过，13 条全绿，你以为修好了。
    结果线上照样被一条支付宝红包广告记了 1.80 元。

原因：
    你把拦截写在了 main() 里。main() 是"命令行入口"。
    check9.py 用 `python3 parse.py "文本"` 跑，走的就是 main()，所以全过。
    但 server.py 第 388 行直接调 notification_parser.parse_amount(text)，
    走的是"函数入口"，压根不经过 main()，拦截形同虚设。

这一关不比 parse.py 的解析聪明程度，比的是：
    你验收的那条路，和你线上跑的那条路，是不是同一条。

本考卷全部通过 HTTP /hook 测试 —— 和手机推送走的完全同一条路。

用法：  python3 check10.py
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

# ---------- A 组：营销推送，服务端必须拒收 ----------
MARKETING = [
    ("红包广告（真实事故原文）", "1.8元红包，今日可立减>"),
    ("优惠券待使用", "你有2张5元优惠券待使用"),
    ("满减活动", "限时特惠：满30减10元"),
    ("领红包", "恭喜获得3元红包，点击领取"),
    ("瓜分红包", "瓜分1000万红包，最高88元"),
    ("额度提升", "你的花呗额度已提升至5000元"),
]

# ---------- B 组：真实交易，服务端必须记账 ----------
REAL = [
    ("支付宝支出", "你有一笔1.10元的支出，点击领取2个支付宝积分。", 1.1, "spend"),
    ("支付宝退款", "你收到一笔1.10元退款，点此查看账单详情！", 1.1, "refund"),
    ("银行短信", "【招商银行】您账户1234于11月14日15:32快捷支付12.00元，余额1000.00元", 12.0, "spend"),
    ("微信收款", "微信支付收款0.01元", 0.01, "income"),
    ("小荷包自动攒钱", "本日自动攒计划执行成功，转入1.00元，点击查看余额>", 1.0, "transfer"),
    ("红包抵扣后付款（陷阱）", "支付宝：使用红包后支付10.00元", 10.0, "spend"),
    ("优惠券后实付（陷阱）", "已使用5元优惠券，实付订单金额25.00元", 25.0, "spend"),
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
            err = (proc.stderr.read() or "").strip()
            return proc, err[:200] or "服务启动即退出"
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                time.sleep(0.3)
                return proc, None
        except OSError:
            time.sleep(0.1)
    return proc, "服务启动超时"


def get_json(port: int, path: str):
    url = f"http://127.0.0.1:{port}{path}"
    with urllib.request.urlopen(url, timeout=5) as resp:
        return json.loads(resp.read().decode())


def post_hook(port: int, text: str, ts_ms: int):
    url = f"http://127.0.0.1:{port}/hook"
    payload = json.dumps(
        {"text": text, "title": "支付宝", "from": "支付宝",
         "pkg": "com.eg.android.AlipayGphone", "ts": ts_ms},
        ensure_ascii=False,
    ).encode()
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, {"error": exc.read().decode()[:120]}


def main() -> int:
    print()
    print("  第 10 关验收：端到端（走手机同一条 HTTP /hook 通道）")
    print("  " + "-" * 56)

    port = free_port()
    tmpdir = tempfile.mkdtemp(prefix="ledger_exam10_")
    db_path = str(Path(tmpdir) / "exam.db")
    proc, err = start_server(port, db_path)
    if err:
        print(f"  [失败] 服务起不来：{err}")
        print("         （先确保 python3 server.py 能在项目目录正常启动）")
        return 1

    passed = failed = 0
    base_ts = int(time.time() * 1000) - 3600_000

    try:
        print()
        print("=" * 62)
        print("A 组：营销推送（6 条广告，必须 0 记账）")
        print("=" * 62)
        for index, (name, text) in enumerate(MARKETING):
            status, body = post_hook(port, text, base_ts + index * 1000)
            count = get_json(port, "/api/summary")["count"]
            if count == 0:
                ignored = body.get("ignored", "-") if isinstance(body, dict) else "-"
                print(f"  [PASS] {name} —— 拒收（ignored={ignored}）")
                passed += 1
            else:
                print(f"  [FAIL] {name} —— 广告被记账了！账本已 {count} 笔")
                failed += 1

        print()
        print("=" * 62)
        print("B 组：真实交易（7 条，必须全部记账且金额正确）")
        print("=" * 62)
        for index, (name, text, want_amount, want_kind) in enumerate(REAL):
            post_hook(port, text, base_ts + 100_000 + index * 1000)
            data = get_json(port, "/api/transactions")["data"]
            hit = [
                t for t in data
                if abs(float(t["amount"]) - want_amount) < 0.001
                and t["kind"] == want_kind
            ]
            if hit:
                print(f"  [PASS] {name} —— {want_amount} 元 / {want_kind}")
                passed += 1
            else:
                got = [
                    f"{t['amount']}/{t['kind']}" for t in data
                ]
                print(f"  [FAIL] {name} —— 期望 {want_amount}/{want_kind}，账本实际：{got}")
                failed += 1

        total = get_json(port, "/api/summary")["count"]
        expect_total = len(REAL)
        print()
        print("-" * 62)
        if total == expect_total:
            print(f"  账本净结果：{total} 笔（期望 {expect_total} 笔）—— 对")
        else:
            print(f"  账本净结果：{total} 笔（期望 {expect_total} 笔）—— 不对")
            failed += 1
        print(f"  结果：{passed} 通过 / {failed} 失败")
        print("-" * 62)
        if failed:
            print()
            print("提示：")
            print("  如果命令行跑 check9 全过，这里 A 组全挂 —— 那就是经典问题：")
            print("  拦截写在了 main() 里，而 server.py 调用的是里面的函数，")
            print("  两条入口不是同一条。修法是让两边调同一个函数。")
        return 0 if failed == 0 else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
