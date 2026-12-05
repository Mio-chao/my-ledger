#!/usr/bin/env python3
"""第 3 关验收：分清钱的性质——退款不是收入，转账不是消费。

用法：python3 check3.py
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

CASES = [
    {
        "text": "微信支付凭证：瑞幸咖啡 消费¥19.90",
        "amount": 19.90, "direction": "out", "merchant": "瑞幸咖啡",
        "tail": None, "kind": "spend",
        "hint": "普通消费。这条是回归样例，确认你改新的没把旧的改坏。",
    },
    {
        "text": "微信支付凭证：瑞幸咖啡 退款¥19.90，已原路返回你的付款账户",
        "amount": 19.90, "direction": "in", "merchant": "瑞幸咖啡",
        "tail": None, "kind": "refund",
        "hint": "退款是把你之前花的钱退回来，不是收入。kind 必须是 refund，direction 是 in。",
    },
    {
        "text": "您尾号8823的卡11月09日18:00向张伟转账支出2000.00元，余额8,000.00元。",
        "amount": 2000.00, "direction": "out", "merchant": "张伟",
        "tail": "8823", "kind": "transfer",
        "hint": "给个人转账不是消费。张伟不是商户，但他是交易对手方，要填进 merchant；kind 必须是 transfer。",
    },
    {
        "text": "支付宝 您自动转入余额宝1000.00元成功",
        "amount": 1000.00, "direction": "out", "merchant": None,
        "tail": None, "kind": "transfer",
        "hint": "「转入余额宝」虽然带「转入」两个字，但那是你自己的钱从零钱搬去理财——不是收入，"
                "direction 是 out，性质是 transfer。零钱通同理。",
    },
]


def run_one(text: str):
    script = HERE / "parse.py"
    if not script.exists():
        return None, "找不到 parse.py（要和 check3.py 放在同一个文件夹里）"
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
    labels = {
        "amount": "金额", "direction": "收支", "merchant": "商户",
        "tail": "尾号", "kind": "性质",
    }

    try:
        amt = float(got.get("amount"))
    except (TypeError, ValueError):
        amt = None
    if amt is None or abs(amt - case["amount"]) > 0.005:
        bad.append(f"金额   期望 {case['amount']:.2f}   你给的是 {got.get('amount')!r}")

    for key in ("direction", "merchant", "tail", "kind"):
        got_v = got.get(key)
        if key == "merchant":
            got_v = got_v.strip() if isinstance(got_v, str) else got_v
        elif key == "tail":
            got_v = str(got_v).strip() if got_v is not None else None
        expect = case[key]
        if (expect is None and got_v not in (None, "")) or (expect is not None and got_v != expect):
            want = "null" if expect is None else repr(expect)
            got_show = "null" if got_v is None else repr(got_v)
            note = {"direction": "（out=花钱/ in=收钱）",
                    "kind": "（spend=消费/ income=收入/ refund=退款/ transfer=转账）"}.get(key, "")
            bad.append(f"{labels[key]}   期望 {want}{note}   你给的是 {got_show}")

    return bad


def main() -> int:
    print()
    print("  第 3 关验收：分清钱的性质（退款 / 转账 / 消费 / 收入）")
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
        print("  第 3 关通过。可以来找我要第 4 关。")
        print()
        return 0
    print("  还没过。改 parse.py，再跑一次 python3 check3.py。")
    print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
