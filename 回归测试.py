#!/usr/bin/env python3
"""回归测试：把历史上修过的 bug 固化成断言，防止以后改代码又把规则弄丢。

用法：  python3 回归测试.py
退出码：全通过 0，有失败 1。

背景：这个项目的解析规则被改丢过两次——
  1) "收入" 两个字从识别词表里消失，导致建行"收入人民币X元"整条不记账；
  2) "向你转账" 没认，导致别人给你转账被记成支出；
  3) 拼多多"先用后付·确认收货后将自动付款X元"是预告，却被当成真实支出。
这个脚本把这些案例钉死，谁改完 parse.py / server.py 跑一遍就知道有没有改坏。
"""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from parse import parse          # noqa: E402
import server                    # noqa: E402

# (说明, 原文, 期望amount None表示应跳过, 期望direction, 期望kind)
PARSE_CASES = [
    # —— 这次修的：先用后付预告 / 0元通知，必须跳过 ——
    ("拼多多先用后付·将自动付款90元是预告→跳过",
     "【签收提醒】中通快递显示您的商品已签收。该订单为先用后付，确认收货后将自动付款90.00元，请您注意查收验货。",
     None, None, None),
    ("先用后付·将自动付款69元→跳过",
     "该订单为先用后付，确认收货后将自动付款69.00元，请您注意查收验货。",
     None, None, None),
    ("支付宝0元下单→跳过",
     "0元下单，确认收货后再扣款，查看详情>", None, None, None),
    ("退款0元→跳过",
     "“先用后付”订单实际退款0元。", None, None, None),
    ("移动话费账单提醒·消费总额40.10元是月度账单→跳过",
     "尊敬的182****1964客户您好，您2026年11月话费账单已更新，本期消费总额40.10元。点击立即查看详情>>",
     None, None, None),
    ("短信账单·共消费40.10元实际应付40.10元是账单→跳过",
     "【短信账单】尊敬的客户，您11月01日-11月30日共消费40.10元，实际应付40.10元。",
     None, None, None),
    ("京东红包广告·最高50元无门槛红包是营销文案→跳过",
     "抽中直接进京东账户，最高50元无门槛红包，0.01元抽一把。抽中就到账",
     None, None, None),
    # —— 之前修的：真实扣款不能误伤 ——
    ("已按时付款6元是真实扣款→保留",
     "已按时付款￥6.00，有助于提升芝麻分，查看详情>", 6.0, "out", "spend"),
    ("建行“收入”人民币1.33元→必须认（收入词表不能被改丢）",
     "您尾号1040的储蓄账户11月15日15时9分收入人民币1.33元。点击查看>>",
     1.33, "in", "income"),
    ("建行支出0.01元→保留",
     "您尾号1040的储蓄账户11月15日14时50分支出人民币0.01元", 0.01, "out", "spend"),
    ("拼多多免密扣款0.95→保留",
     "你在拼多多平台商户有一笔0.95元的免密/自动扣款支付", 0.95, "out", "spend"),
    ("别人向你转账200元→必须算进账（方向不能被改反）",
     "微信支付\n李娜向你转账200.00元", 200.0, "in", "transfer"),
    ("你向张伟转账200元→算支出",
     "微信支付\n你已向张伟转账200.00元", 200.0, "out", "transfer"),
    ("支付宝退款1.55元→算退款进账",
     "你收到一笔1.55元退款", 1.55, "in", "refund"),
    ("微信[转账]通知没有金额→跳过",
     "[转账] 已被接收", None, None, None),
]


def check_parse():
    passed = failed = 0
    print()
    print("=" * 66)
    print("A 组：parse() 解析规则")
    print("=" * 66)
    for name, text, want_amount, want_dir, want_kind in PARSE_CASES:
        result = parse(text)
        got_amount = result.get("amount")
        bad = []
        if want_amount is None:
            if got_amount is not None:
                bad.append(f"应跳过却解析出 amount={got_amount}")
        else:
            if got_amount is None or abs(float(got_amount) - want_amount) > 0.005:
                bad.append(f"amount 期望 {want_amount} 实得 {got_amount}")
            if want_dir and result.get("direction") != want_dir:
                bad.append(f"direction 期望 {want_dir} 实得 {result.get('direction')}")
            if want_kind and result.get("kind") != want_kind:
                bad.append(f"kind 期望 {want_kind} 实得 {result.get('kind')}")
        if bad:
            print(f"  [FAIL] {name} —— " + "；".join(bad))
            failed += 1
        else:
            tag = "跳过" if want_amount is None else f"{want_amount} {want_dir} {want_kind}"
            print(f"  [PASS] {name} —— {tag}")
            passed += 1
    return passed, failed


def check_summary():
    """总支出只累计真实支出，退款不能再把总额扣成负数。"""
    passed = failed = 0
    print()
    print("=" * 66)
    print("B 组：server.py 汇总（总支出不为负 / 退款不倒扣）")
    print("=" * 66)
    tmpdir = tempfile.mkdtemp(prefix="ledger-regression-")
    db_path = os.path.join(tmpdir, "test.db")
    server.initialize_database(db_path)
    # 构造：支出 1.95 + 退款 3.90。旧逻辑 1.95-3.90=-1.95（负数），新逻辑应得 1.95。
    events = [
        ("2026-12-06 14:22:03", {"amount": 1.95, "direction": "out", "kind": "spend", "merchant": "拼多多", "tail": None}),
        ("2026-12-06 14:21:37", {"amount": 3.90, "direction": "in", "kind": "refund", "merchant": None, "tail": None}),
    ]
    with sqlite3.connect(db_path) as con:
        for ts, parsed in events:
            con.execute(
                "INSERT INTO events (event_key, source, ts, parsed_json) VALUES (?,?,?,?)",
                (json.dumps(parsed, sort_keys=True), "notify", ts, json.dumps(parsed)),
            )
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(db_path))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        port = httpd.server_address[1]
        body = urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/summary?month=2026-12", timeout=5
        ).read().decode("utf-8")
        summary = json.loads(body)
    finally:
        httpd.shutdown()
        httpd.server_close()

    checks = [
        ("总支出 = 1.95（不被3.9退款扣成负数）",
         abs(summary.get("spend", -1) - 1.95) < 0.005, f"实得 spend={summary.get('spend')}"),
        ("总支出 >= 0", summary.get("spend", -1) >= 0, f"实得 spend={summary.get('spend')}"),
        ("退款不进总收入（income 仍为 0）",
         abs(summary.get("income", -1)) < 0.005, f"实得 income={summary.get('income')}"),
    ]
    for name, ok, detail in checks:
        if ok:
            print(f"  [PASS] {name}")
            passed += 1
        else:
            print(f"  [FAIL] {name} —— {detail}")
            failed += 1
    return passed, failed


def main():
    print()
    print("  回归测试：守住修过的 bug，防止改代码时又弄丢")
    a_pass, a_fail = check_parse()
    b_pass, b_fail = check_summary()
    total_pass, total_fail = a_pass + b_pass, a_fail + b_fail
    print()
    print("=" * 66)
    if total_fail == 0:
        print(f"  结果：{total_pass} 通过 / 0 失败 —— 全部守住，可以放心改代码了")
    else:
        print(f"  结果：{total_pass} 通过 / {total_fail} 失败 —— 有规则被改坏了！")
    print("=" * 66)
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
