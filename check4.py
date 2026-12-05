#!/usr/bin/env python3
"""第 4 关验收：去重——同一笔消费被报了两次，只许记一笔。

用法：python3 check4.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def p(amount, direction, merchant, tail, kind):
    return {"amount": amount, "direction": direction,
            "merchant": merchant, "tail": tail, "kind": kind}


def ev(source, ts, parsed):
    return {"source": source, "ts": ts, "parsed": parsed}


CASES = [
    {
        "name": "微信和银行短信报的是同一笔 → 合并成 1 笔",
        "events": [
            ev("wechat", "2026-11-09 20:16:05", p(19.9, "out", "瑞幸咖啡", None, "spend")),
            ev("bank_sms", "2026-11-09 20:16:20", p(19.9, "out", None, "8823", "spend")),
        ],
        "expect_n": 1,
        "expect": [{"amount": 19.9, "direction": "out", "kind": "spend",
                    "sources": ["wechat", "bank_sms"], "tail": "8823",
                    "merchant": "瑞幸咖啡", "ts": "2026-11-09 20:16:05"}],
        "hint": "同一笔钱间隔 15 秒出现两次，金额相同、都是花钱 → 合并。"
                "合并后 sources 要有两个来源，ts 取最早的，tail 和 merchant 都要保留。",
    },
    {
        "name": "金额不同 → 是两笔消费",
        "events": [
            ev("wechat", "2026-11-09 20:16:05", p(19.9, "out", "瑞幸咖啡", None, "spend")),
            ev("bank_sms", "2026-11-09 20:17:05", p(35.8, "out", None, "8823", "spend")),
        ],
        "expect_n": 2,
        "expect": [],
        "hint": "19.9 和 35.8 是两笔不同的消费，即使只隔 1 分钟也不能合并。",
    },
    {
        "name": "金额相同但隔了 14 分钟 → 是两笔消费",
        "events": [
            ev("wechat", "2026-11-09 20:16:00", p(19.9, "out", "瑞幸咖啡", None, "spend")),
            ev("bank_sms", "2026-11-09 20:30:00", p(19.9, "out", None, "8823", "spend")),
        ],
        "expect_n": 2,
        "expect": [],
        "hint": "同样买 19.9 的东西，一天买两次很正常。超过 5 分钟窗口就不能合并。",
    },
    {
        "name": "一笔消费 + 一笔退款（金额相同）→ 是两笔",
        "events": [
            ev("wechat", "2026-11-09 20:16:05", p(19.9, "out", "瑞幸咖啡", None, "spend")),
            ev("bank_sms", "2026-11-09 20:16:20", p(19.9, "in", None, "8823", "refund")),
        ],
        "expect_n": 2,
        "expect": [],
        "hint": "一个 out 一个 in，方向都不同，绝不可能是同一笔。",
    },
    {
        "name": "同一笔被三个渠道各报一次 → 合并成 1 笔",
        "events": [
            ev("wechat", "2026-11-09 12:00:00", p(19.9, "out", "瑞幸咖啡", None, "spend")),
            ev("bank_sms", "2026-11-09 12:00:10", p(19.9, "out", None, "8823", "spend")),
            ev("unionpay", "2026-11-09 12:00:30", p(19.9, "out", None, None, "spend")),
        ],
        "expect_n": 1,
        "expect": [{"amount": 19.9, "direction": "out", "kind": "spend",
                    "sources": ["wechat", "bank_sms", "unionpay"], "tail": "8823",
                    "merchant": "瑞幸咖啡", "ts": "2026-11-09 12:00:00"}],
        "hint": "三个渠道报同一笔，sources 要有三个，别合并完丢了第三个来源。",
    },
]


def run_dedupe(events: list) -> tuple:
    script = HERE / "dedupe.py"
    if not script.exists():
        return None, "找不到 dedupe.py（要和 check4.py 放在同一个文件夹里）"
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(events, f, ensure_ascii=False)
        tmp = f.name
    try:
        r = subprocess.run([sys.executable, str(script), tmp],
                           capture_output=True, text=True, timeout=15, cwd=HERE)
    except subprocess.TimeoutExpired:
        return None, "dedupe.py 跑了 15 秒还没结束，可能死循环了"
    finally:
        Path(tmp).unlink(missing_ok=True)

    if r.returncode != 0:
        lines = (r.stderr or "").strip().splitlines()
        return None, "dedupe.py 运行报错：\n      " + "\n      ".join(lines[-4:] or ["(没有错误信息)"])

    out = (r.stdout or "").strip()
    start, end = out.find("["), out.rfind("]")
    if start == -1 or end == -1:
        return None, f"打印的不是 JSON 数组：{out[:80]!r}"
    try:
        data = json.loads(out[start:end + 1])
    except json.JSONDecodeError as e:
        return None, f"打印的内容不是合法 JSON：{e}"
    if not isinstance(data, list):
        return None, "应该打印一个数组（用 [ ] 包起来）"
    return data, None


def verify(txns: list, case: dict) -> list[str]:
    bad = []
    if len(txns) != case["expect_n"]:
        bad.append(f"笔数   期望 {case['expect_n']} 笔   你给的是 {len(txns)} 笔")
        return bad

    for want in case["expect"]:
        found = None
        for t in txns:
            try:
                same_amt = abs(float(t.get("amount")) - want["amount"]) < 0.005
            except (TypeError, ValueError):
                same_amt = False
            if (same_amt and t.get("direction") == want["direction"]
                    and t.get("kind") == want["kind"]):
                found = t
                break
        if found is None:
            bad.append(f"找不到期望的交易：amount={want['amount']} direction={want['direction']} kind={want['kind']}")
            continue
        if sorted(found.get("sources") or []) != sorted(want["sources"]):
            bad.append(f"来源   期望 {want['sources']}   你给的是 {found.get('sources')}")
        if (found.get("tail") or None) != want["tail"]:
            bad.append(f"尾号   期望 {want['tail']!r}   你给的是 {found.get('tail')!r}")
        if (found.get("merchant") or None) != want["merchant"]:
            bad.append(f"商户   期望 {want['merchant']!r}   你给的是 {found.get('merchant')!r}")
        if found.get("ts") != want["ts"]:
            bad.append(f"时间   期望最早的 {want['ts']}   你给的是 {found.get('ts')}")
    return bad


def main() -> int:
    print()
    print("  第 4 关验收：去重（同一笔被报多次，只记一笔）")
    print("  " + "-" * 52)

    passed = 0
    for i, case in enumerate(CASES, 1):
        txns, err = run_dedupe(case["events"])
        print(f"\n  [{i}/{len(CASES)}] {case['name']}")
        if err:
            print(f"      失败  {err}")
            continue
        bad = verify(txns, case)
        if bad:
            print(f"      失败")
            for b in bad:
                print(f"      {b}")
            print(f"      提示：{case['hint']}")
            print(f"      你的输出：{json.dumps(txns, ensure_ascii=False)[:200]}")
        else:
            passed += 1
            print(f"      通过")

    print("\n  " + "-" * 52)
    print(f"  结果：{len(CASES)} 条里过了 {passed} 条")
    if passed == len(CASES):
        print("  第 4 关通过。可以来找我要第 5 关。")
        print()
        return 0
    print("  还没过。改 dedupe.py，再跑一次 python3 check4.py。")
    print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
