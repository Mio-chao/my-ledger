#!/usr/bin/env python3
"""第 1 关验收脚本。

用法：把 parse.py 放在这个文件旁边，然后运行
    python3 check1.py

它不会告诉你答案，只会告诉你哪一项不对。
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# 每条 = 一个输入 + 三个必须对上的字段 + 一条出错时的提示
CASES = [
    {
        "text": "微信支付凭证：瑞幸咖啡 消费¥19.90",
        "amount": 19.90,
        "direction": "out",
        "merchant": "瑞幸咖啡",
        "hint": "商户名在「凭证：」后面、「消费」前面。",
    },
    {
        "text": "你已成功支付¥28.00",
        "amount": 28.00,
        "direction": "out",
        "merchant": None,
        "hint": "这条通知里没有商户。认不出来时必须输出 null，"
                "别把「你已成功支付」这种半句话当成商户名。",
    },
    {
        "text": "支付宝 叮咚买菜 付款成功 -35.80元",
        "amount": 35.80,
        "direction": "out",
        "merchant": "叮咚买菜",
        "hint": "金额前面有个负号，别把它读成 -35.80。",
    },
]


def run_one(text: str):
    """调用你的 parse.py，返回它输出的字典；失败时返回错误说明。"""
    script = HERE / "parse.py"
    if not script.exists():
        return None, "找不到 parse.py（要和 check1.py 放在同一个文件夹里）"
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
        return None, f"parse.py 打印出来的不是 JSON：{out[:80]!r}\n      应该打印类似 {{\"amount\": 19.9}} 的内容"
    try:
        return json.loads(out[start:end + 1]), None
    except json.JSONDecodeError as e:
        return None, f"打印的内容不是合法 JSON：{e}"


def check(case: dict, got: dict) -> list[str]:
    """返回这条错的字段说明；空列表表示全对。"""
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

    return bad


def main() -> int:
    print()
    print("  第 1 关验收：从一段支付通知里认出 金额 / 收支 / 商户")
    print("  " + "-" * 52)

    passed = 0
    for i, case in enumerate(CASES, 1):
        got, err = run_one(case["text"])
        label = f"[{i}/{len(CASES)}] {case['text']}"

        if err:
            print(f"\n  失败  {label}")
            print(f"      {err}")
            continue

        bad = check(case, got)
        if bad:
            print(f"\n  失败  {label}")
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
        print("  第 1 关通过。可以来找我要第 2 关。")
        print()
        return 0
    print("  还没过。改 parse.py，再跑一次 python3 check1.py。")
    print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
