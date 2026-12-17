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

from parse import parse, parse_platform  # noqa: E402
import classify                   # noqa: E402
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
    ("京东抽奖广告·花0.01元抽手机未中奖全额退款→跳过",
     "com.jingdong.app.mall\n花0.01元参与抽奖，中奖有机会得大牌手机，未中奖全额退款。\n🎉 你的手机好运到了\nUID：10332\n2026-12-17 13:20:55",
     None, None, None),
    ("京东抽奖广告·千元手机等你来抽→跳过",
     "参与仅需0.01元，千元大牌手机等你来抽，未中奖全额退款。\n抽手机活动进行中\nUID：10332\n2026-12-16 19:17:57",
     None, None, None),
    ("微信钓鱼·10元立减金回复1领取链接是诈骗→跳过",
     "com.tencent.mm\n平时和您互动较多，这边申请了10元微信立减金送给您，收到麻烦回复“1”，我发您领取链接。感谢您的长期支持~\n罗利萍（员工代码06632710）\nUID：10254\n2026-12-17 10:24:24",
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


PLATFORM_CASES = [
    ("建行动账→建设银行",
     "com.chinamworld.main\n您尾号1040的储蓄账户11月15日14时50分支出人民币0.01元。点击查看>>\n动账提醒\nUID：10310\n2026-11-15 14:50:00",
     "建设银行"),
    ("支付宝小荷包→支付宝",
     "com.eg.android.AlipayGphone\n本日自动攒计划执行成功，转入1.00元，点击查看余额>\n小荷包资金变动\nUID：10261\n2026-12-12 09:17:29",
     "支付宝"),
    ("饿了么红包→饿了么",
     "me.ele\n12元红包已经到账，快来打开看看吧\n亲~ 有一份惊喜在等待您\nUID：10273\n2026-12-07 11:35:15",
     "饿了么"),
    ("拼多多退款→拼多多",
     "com.xunmeng.pinduoduo\n因您是优质用户，本次售后拼多多已为您处理退款成功20.90元。钱款已退回至您的微信账户中。\n退款成功通知\nUID：10271\n2026-12-14 08:01:02",
     "拼多多"),
    ("未知来源→None不硬填",
     "some.unknown.app\n你有一笔5.00元的支出\nUID：1\n2026-12-14 10:00:00",
     None),
]


def check_platform():
    passed = failed = 0
    print()
    print("=" * 66)
    print("C 组：来源平台兜底（商户列具体化）")
    print("=" * 66)
    for name, text, want in PLATFORM_CASES:
        got = parse(text).get("merchant")
        if got == want:
            print(f"  [PASS] {name} —— merchant={got}")
            passed += 1
        else:
            print(f"  [FAIL] {name} —— 期望 {want} 实得 {got}")
            failed += 1
    return passed, failed


CATEGORY_CASES = [
    ("退款按性质归类，不受拼多多商户干扰", "拼多多", "refund", "退款"),
    ("转账按性质归类", "支付宝", "transfer", "转账"),
    ("建行入账→账户入账", "建设银行", "income", "账户入账"),
    ("建行支出无商户→银行卡支出", "建设银行", "spend", "银行卡支出"),
    ("支付宝支出无商户→支付宝支出", "支付宝", "spend", "支付宝支出"),
    ("拼多多支出→网购", "拼多多", "spend", "网购"),
    ("饿了么支出→餐饮", "饿了么", "spend", "餐饮"),
    ("麦当劳支出→餐饮（真实商户优先）", "麦当劳", "spend", "餐饮"),
    ("滴滴支出→交通", "滴滴", "spend", "交通"),
]


def check_category():
    passed = failed = 0
    print()
    print("=" * 66)
    print("D 组：分类细化（按交易性质 + 来源渠道）")
    print("=" * 66)
    for name, merchant, kind, want in CATEGORY_CASES:
        got = classify.classify(merchant, kind)
        if got == want:
            print(f"  [PASS] {name} —— {got}")
            passed += 1
        else:
            print(f"  [FAIL] {name} —— 期望 {want} 实得 {got}")
            failed += 1
    return passed, failed


APP_CASES = [
    ("建行通知→app=建设银行",
     "com.chinamworld.main\n您尾号1040的储蓄账户支出人民币1.00元。\n动账提醒\nUID：10310\n2026-11-15 14:50:00",
     "建设银行"),
    ("支付宝通知→app=支付宝",
     "com.eg.android.AlipayGphone\n本日自动攒计划执行成功，转入1.00元\n资金变动\nUID：10261\n2026-12-12 09:17:29",
     "支付宝"),
    ("饿了么通知→app=饿了么",
     "me.ele\n12元红包已经到账\n惊喜\nUID：10273\n2026-12-07 11:35:15",
     "饿了么"),
    ("未知来源→app=None",
     "some.unknown.app\n你有一笔5.00元的支出\nUID：1\n2026-12-14 10:00:00",
     None),
]


def check_app():
    passed = failed = 0
    print()
    print("=" * 66)
    print("E 组：来源渠道 app 字段（来源列细分）")
    print("=" * 66)
    for name, text, want in APP_CASES:
        got = parse(text).get("app")
        if got == want:
            print(f"  [PASS] {name} —— app={got}")
            passed += 1
        else:
            print(f"  [FAIL] {name} —— 期望 {want} 实得 {got}")
            failed += 1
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
    c_pass, c_fail = check_platform()
    d_pass, d_fail = check_category()
    e_pass, e_fail = check_app()
    total_pass, total_fail = (
        a_pass + b_pass + c_pass + d_pass + e_pass,
        a_fail + b_fail + c_fail + d_fail + e_fail,
    )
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
