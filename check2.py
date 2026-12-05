#!/usr/bin/env python3
"""第 2 关验收：银行短信比微信通知难，这一关考四个点。

用法：还是那个 parse.py，直接运行
    python3 check2.py
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

CASES = [
    {
        "text": "您账户8823于11月09日20:16在【瑞幸咖啡】消费人民币19.90元，余额1,234.56元。",
        "amount": 19.90,
        "direction": "out",
        "merchant": "瑞幸咖啡",
        "tail": "8823",
        "hint": "「余额1,234.56元」不是你花的钱，是你卡里剩的钱，绝对不能当成 amount。",
    },
    {
        "text": "您尾号1234的卡11月10日12:00跨行转账支出5000.00元，余额32,000.00元。",
        "amount": 5000.00,
        "direction": "out",
        "merchant": None,
        "tail": "1234",
        "hint": "这条没有【】，商户名就是 null；「跨行转账」这几个字不是商户，别填进去。",
    },
    {
        "text": "您账户8823于11月05日10:00入账人民币18500.00元，余额30,500.00元。",
        "amount": 18500.00,
        "direction": "in",
        "merchant": None,
        "tail": "8823",
        "hint": "「入账」是钱进来，direction 应该是 in。这条金额前面没有¥号，只有「人民币」三个字。",
    },
]


def run_one(text: str):
    script = HERE / "parse.py"
    if not script.exists():
        return None, "找不到 parse.py（要和 check2.py 放在同一个文件夹里）"
    try:
        p = subprocess.run([sys.executable, str(script), text],
                           capture_output=True, text=True, timeout=15, cwd=HERE)
    except subprocess.TimeoutExpired:
        return None, "parse.py 跑了 15 秒还没结束，可能死循环了"
    if p.returncode != 0:
        tail = (p.stderr or "").strip().splitlines()
        return None, "parse.py 运行报错：\n      " + "\n      ".join(tail[-4:] or ["(没有错误信息)"])

    out = (p.stdout or "").strip()
    start, end = out.find("{"), out.rfind("}")
    if start == -1 or end == -1:
        return None, f"parse.py 打印出来的不是 JSON：{out[:80]!r}"
    try:
        return json.loads(out[start:end + 1]), None
    except json.JSONDecodeError as e:
        return None, f"打印的内容不是合法 JSON：{e}"


def check(case: dict, got: dict) -> list[str]:
    bad = []

    try:
        amt = float(got.get("amount"))
    except (TypeError, ValueError):
        amt = None
    if amt is None or abs(amt - case["amount"]) > 0.005:
        bad.append(f"金额   期望 {case['amount']:.2f}   你给的是 {got.get('amount')!r}")

    direction = got.get("direction")
    if direction != case["direction"]:
        bad.append(f"收支   期望 {case['direction']!r}（out=花钱/ in=收钱）   你给的是 {direction!r}")

    merchant = got.get("merchant")
    norm = merchant.strip() if isinstance(merchant, str) else merchant
    expect = case["merchant"]
    if (expect is None and norm not in (None, "")) or (expect is not None and norm != expect):
        want = "null（这条没有商户）" if expect is None else repr(expect)
        bad.append(f"商户   期望 {want}   你给的是 {merchant!r}")

    tail = got.get("tail")
    tail = str(tail).strip() if tail is not None else None
    if tail != case["tail"]:
        bad.append(f"尾号   期望 {case['tail']!r}（银行卡后几位）   你给的是 {tail!r}")

    return bad


def main() -> int:
    print()
    print("  第 2 关验收：银行短信（余额干扰 / 千分位 / 卡号尾号 / 收入）")
    print("  " + "-" * 52)

    passed = 0
    for i, case in enumerate(CASES, 1):
        got, err = run_one(case["text"])
        label = f"[{i}/{len(CASES)}] {case['text'][:38]}…"

        if err:
            print(f"\n  失败  {label}")
            print(f"      {err}")
            continue

        bad = check(case, got)
        if bad:
            print(f"\n  失败  {label}")
            print(f"      原文：{case['text']}")
            for b in bad:
                print(f"      {b}")
            print(f"      提示：{case['hint']}")
            print(f"      你的完整输出：{json.dumps(got, ensure_ascii=False)}")
        else:
            passed += 1
            print(f"\n  通过  {label}")

    print("\n  " + "-" * 52)
    print(f"  结果：{len(CASES)} 条里过了 {passed} 条")
    if passed == len(CASES):
        print("  第 2 关通过。可以来找我要第 3 关。")
        print()
        return 0
    print("  还没过。改 parse.py，再跑一次 python3 check2.py。")
    print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
