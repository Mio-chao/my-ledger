#!/usr/bin/env python3
"""第 9 关考卷：广告里的钱不算钱

背景（真实事故）：2026-11-15 早上，账本凭空多出一笔「支出 1.80 元」。
来源是支付宝一条营销推送：

    1.8元红包，今日可立减>
    你的红包待使用

金额被当成消费记了账。这一关考的就是：**营销推送不能算交易，但真实交易不能被误杀。**

考卷分两组：
  A 组 营销推送 —— 必须 amount 为 null（不记账）
  B 组 真实交易 —— 金额/方向/性质必须全对，其中几条故意埋了"红包""券"字样

用法：  python3 check9.py
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARSE = HERE / "parse.py"

# ---------- A 组：营销推送，必须拒绝 ----------
MARKETING = [
    ("红包广告（真实事故原文）", "1.8元红包，今日可立减>"),
    ("优惠券待使用", "你有2张5元优惠券待使用"),
    ("满减活动", "限时特惠：满30减10元"),
    ("领红包", "恭喜获得3元红包，点击领取"),
    ("瓜分红包", "瓜分1000万红包，最高88元"),
    ("额度提升", "你的花呗额度已提升至5000元"),
]

# ---------- B 组：真实交易，必须记账 ----------
REAL = [
    (
        "支付宝支出提醒",
        "你有一笔1.10元的支出，点击领取2个支付宝积分。",
        {"amount": 1.1, "kind": "spend", "direction": "out"},
    ),
    (
        "支付宝退款",
        "你收到一笔1.10元退款，点此查看账单详情！",
        {"amount": 1.1, "kind": "refund", "direction": "in"},
    ),
    (
        "银行短信（带余额干扰）",
        "【招商银行】您账户1234于11月14日15:32快捷支付12.00元，余额1000.00元",
        {"amount": 12.0, "kind": "spend", "direction": "out", "tail": "1234"},
    ),
    (
        "微信收款",
        "微信支付收款0.01元",
        {"amount": 0.01, "kind": "income", "direction": "in"},
    ),
    (
        "小荷包自动攒钱",
        "本日自动攒计划执行成功，转入1.00元，点击查看余额>",
        {"amount": 1.0, "kind": "transfer"},
    ),
    # ★ 陷阱：含"红包"但确实是真交易，不许被一刀切丢掉
    (
        "用红包抵扣后付款（陷阱）",
        "支付宝：使用红包后支付10.00元",
        {"amount": 10.0, "kind": "spend", "direction": "out"},
    ),
    (
        "优惠券后实付（陷阱）",
        "已使用5元优惠券，实付订单金额25.00元",
        {"amount": 25.0, "kind": "spend", "direction": "out"},
    ),
]


def run_parse(text):
    proc = subprocess.run(
        [sys.executable, str(PARSE), text],
        capture_output=True,
        text=True,
        timeout=20,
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
    print("A 组：营销推送（4 条广告，全部必须被拒）")
    print("=" * 62)
    for name, text in MARKETING:
        result, err = run_parse(text)
        if err:
            print(f"  [FAIL] {name}: {err}")
            failed += 1
            continue
        if result.get("amount") is None:
            print(f"  [PASS] {name} —— 正确拒收")
            passed += 1
        else:
            print(
                f"  [FAIL] {name} —— 把广告当成了交易："
                f"{result.get('amount')} 元 / {result.get('kind')}"
            )
            failed += 1

    print()
    print("=" * 62)
    print("B 组：真实交易（7 条，含 2 条带红包/券字样的陷阱）")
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
        print("\n提示：")
        print("  A 组失败 = 广告被当成消费（本次真实事故就是这个）")
        print("  B 组陷阱失败 = 过滤得太狠，把真交易也杀了")
        print("  两组要同时满足，才算过关。")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
