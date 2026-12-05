#!/usr/bin/env python3
"""第 14 关考卷：看板「商户」栏不许全是杠杠

现状：真实通知里明明写着商户名，parse_merchant 却全是 None：
    「你在拼多多平台商户有一笔0.95元的免密/自动扣款支付」   → 拼多多 就在句子里！
    「向美宜佳便利店付款 25.80元」                          → 美宜佳便利店
    「快捷支付12.00元（美团平台商户）」                     → 美团
而银行动账提醒这类原文真没商户的，必须保持 None——不许瞎编。

同时：classify.py 的词表里没有「拼多多」，提取出来也会落「其他」。

验收标准（解析结果三件套：merchant / amount / kind 都要对）：

用法：  python3 check14.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from parse import parse           # noqa: E402
from classify import classify     # noqa: E402

# (说明, 原文, 期望merchant, 期望amount, 期望kind)
PARSE_CASES = [
    (
        "支付宝免密扣款带商户",
        "你在拼多多平台商户有一笔0.95元的免密/自动扣款支付，点击领取2个支付宝积分。",
        "拼多多", 0.95, "spend",
    ),
    (
        "向某商户付款",
        "向美宜佳便利店付款 25.80元",
        "美宜佳便利店", 25.80, "spend",
    ),
    (
        "银行快捷支付带括号商户（去掉'平台商户'尾巴）",
        "【招商银行】您账户1234于11月14日15:32快捷支付12.00元（美团平台商户）",
        "美团", 12.00, "spend",
    ),
    (
        "建行动账提醒原文没商户 → 保持 None",
        "您尾号1040的储蓄账户11月15日14时28分支出人民币1.10元。点击查看>>",
        None, 1.10, "spend",
    ),
    (
        "支付宝无商户支出 → 保持 None",
        "你有一笔1.10元的支出，点击领取2个支付宝积分。",
        None, 1.10, "spend",
    ),
]

# (说明, merchant, 期望分类)
CLASSIFY_CASES = [
    ("拼多多 要落进具体分类（不是'其他'）", "拼多多", "日用品"),
    ("美团 是餐饮",                        "美团",   "餐饮"),
    ("美宜佳便利店 是日用品",              "美宜佳便利店", "日用品"),
]


def main() -> int:
    print()
    print("  第 14 关验收：商户提取 + 分类词表")
    print("  " + "-" * 56)

    passed = failed = 0

    print()
    print("=" * 62)
    print("A 组：parse() 商户提取")
    print("=" * 62)
    for name, text, want_merchant, want_amount, want_kind in PARSE_CASES:
        result = parse(text)
        bad = []
        got_merchant = result.get("merchant")
        if got_merchant != want_merchant:
            bad.append(f"merchant 期望 {want_merchant!r} 实得 {got_merchant!r}")
        got_amount = result.get("amount")
        if got_amount is None or abs(float(got_amount) - want_amount) > 0.005:
            bad.append(f"amount 期望 {want_amount} 实得 {got_amount}")
        if result.get("kind") != want_kind:
            bad.append(f"kind 期望 {want_kind} 实得 {result.get('kind')}")
        if bad:
            print(f"  [FAIL] {name} —— " + "；".join(bad))
            failed += 1
        else:
            print(f"  [PASS] {name} —— 商户={got_merchant} 金额={want_amount}")
            passed += 1

    print()
    print("=" * 62)
    print("B 组：classify() 分类词表")
    print("=" * 62)
    for name, merchant, want in CLASSIFY_CASES:
        got = classify(merchant, "spend")
        if got != want:
            print(f"  [FAIL] {name} —— 期望 {want} 实得 {got}")
            failed += 1
        else:
            print(f"  [PASS] {name}")
            passed += 1

    print()
    print("=" * 62)
    if failed == 0:
        print(f"  结果：{passed} 通过 / 0 失败 —— 第 14 关通过！")
    else:
        print(f"  结果：{passed} 通过 / {failed} 失败")
    print("=" * 62)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
