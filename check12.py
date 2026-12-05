#!/usr/bin/env python3
"""第 12 关考卷：黑名单防不住广告，白名单才行

背景（真实事故）：
    第 9 关你用「营销词黑名单」修广告误判。2026-11-15 13:18，
    支付宝推了一条「你有淘宝闪购9元红包今晚失效」，账本又记了一笔 9 元支出。

    「今晚失效」不在你的黑名单里。**广告的写法是列不完的**——
    今天是「今晚失效」，明天可能是「即将过期」「手慢无」「点击查看」……

    黑名单的思路是「列出所有广告的说法」，这条路走不通。
    正确思路反过来：**列出所有交易的说法**——
    一条通知里只要没有「支付/付款/消费/收到/到账/转账」这类已经发生的交易动词，
    不管它像不像广告，都不记账。

    交易动词是有限的（几十个词），广告话术是无限的。**用有限管无限。**

用法：  python3 check12.py
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARSE = HERE / "parse.py"

# ---------- A 组：非交易通知，必须 amount = null ----------
NOT_TRADE = [
    ("红包广告（真实事故原文）", "你有淘宝闪购9元红包今晚失效"),
    ("会员到期续费", "您的视频会员将于明天到期，连续包月首月仅15元"),
    ("促销活动", "限时3天：全场第二件半价，速抢>"),
    ("券包发放", "5元打车券包已发放，快去使用>"),
    ("花呗账单提醒", "你的花呗本月账单已出，应还1200.00元"),
    ("返现活动", "返现活动：下单成功返3元，速来参与>"),
]

# ---------- B 组：真实交易，必须解析正确 ----------
REAL = [
    ("支付宝支出", "你有一笔1.10元的支出，点击领取2个支付宝积分。",
     {"amount": 1.1, "kind": "spend", "direction": "out"}),
    ("支付宝退款", "你收到一笔1.10元退款，点此查看账单详情！",
     {"amount": 1.1, "kind": "refund", "direction": "in"}),
    ("银行短信", "【招商银行】您账户1234于11月14日15:32快捷支付12.00元，余额1000.00元",
     {"amount": 12.0, "kind": "spend", "direction": "out", "tail": "1234"}),
    ("微信收款", "微信支付收款0.01元",
     {"amount": 0.01, "kind": "income", "direction": "in"}),
    ("自动攒转入", "本日自动攒计划执行成功，转入1.00元，点击查看余额>",
     {"amount": 1.0, "kind": "transfer"}),
    ("红包抵扣付款", "支付宝：使用红包后支付10.00元",
     {"amount": 10.0, "kind": "spend", "direction": "out"}),
    ("优惠券实付", "已使用5元优惠券，实付订单金额25.00元",
     {"amount": 25.0, "kind": "spend", "direction": "out"}),
    # ★ 陷阱：转账类文案，逼你把「转账/收款/入账」等词补进交易动词表
    ("银行转账", "【招商银行】您尾号8823的账户向张伟转账2000.00元",
     {"amount": 2000.0, "kind": "transfer", "direction": "out", "tail": "8823"}),
]


def run_parse(text):
    proc = subprocess.run(
        [sys.executable, str(PARSE), text],
        capture_output=True, text=True, timeout=20,
    )
    if proc.returncode != 0:
        return None, f"parse.py 崩了: {(proc.stderr or '').strip()[:200]}"
    try:
        return json.loads(proc.stdout.strip()), None
    except json.JSONDecodeError:
        return None, f"输出不是 JSON: {proc.stdout.strip()[:120]}"


def main():
    passed = failed = 0

    print("=" * 62)
    print("A 组：非交易通知（6 条，全部必须拒收）")
    print("=" * 62)
    for name, text in NOT_TRADE:
        result, err = run_parse(text)
        if err:
            print(f"  [FAIL] {name}: {err}")
            failed += 1
            continue
        if result.get("amount") is None:
            print(f"  [PASS] {name} —— 正确拒收")
            passed += 1
        else:
            print(f"  [FAIL] {name} —— 记成了 {result.get('amount')} 元 / {result.get('kind')}")
            failed += 1

    print()
    print("=" * 62)
    print("B 组：真实交易（8 条，含转账陷阱）")
    print("=" * 62)
    for name, text, expect in REAL:
        result, err = run_parse(text)
        if err:
            print(f"  [FAIL] {name}: {err}")
            failed += 1
            continue
        bad = []
        for key, want in expect.items():
            got = result.get(key)
            if key == "amount":
                if got is None or abs(float(got) - float(want)) > 0.001:
                    bad.append(f"amount 期望 {want} 实得 {got}")
            elif got != want:
                bad.append(f"{key} 期望 {want} 实得 {got}")
        if bad:
            print(f"  [FAIL] {name} —— " + "；".join(bad))
            failed += 1
        else:
            print(f"  [PASS] {name}")
            passed += 1

    print()
    print("-" * 62)
    print(f"结果：{passed} 通过 / {failed} 失败")
    print("-" * 62)
    if failed:
        print()
        print("提示：")
        print("  A 组失败 = 又有广告被当成交易了")
        print("  修法不是继续往黑名单里加词（那是打地鼠），")
        print("  而是反过来：没有交易动词的一律拒收。")
        print("  B 组「银行转账」失败 = 交易动词表里缺「转账」，补全它。")
        print("  改完务必跑 check1~check11 回归，别把旧功能打碎。")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
