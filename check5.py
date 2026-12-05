#!/usr/bin/env python3
"""第 5 关验收：把商户归到类目（餐饮/交通/…），转账和收入单独处理。

用法：python3 check5.py
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

CATEGORIES = ["餐饮", "交通", "日用品", "居住", "娱乐", "医疗",
              "学习", "通讯", "服饰", "其他", "转账", "收入"]

CASES = [
    {"args": ["瑞幸咖啡", "spend"], "category": "餐饮",
     "hint": "瑞幸是买咖啡的。"},
    {"args": ["滴滴出行", "spend"], "category": "交通",
     "hint": "打车软件，交通类。"},
    {"args": ["支付宝-滴滴出行", "spend"], "category": "交通",
     "hint": "前面挂了「支付宝-」前缀的也是滴滴，去掉前缀照样要认出来。"},
    {"args": ["全家便利店", "spend"], "category": "日用品",
     "hint": "便利店卖的是日用品和零食。"},
    {"args": ["中国移动话费充值", "spend"], "category": "通讯",
     "hint": "话费属于通讯。"},
    {"args": ["张伟", "transfer"], "category": "转账",
     "hint": "转账不是消费，不参与商户分类，固定归到「转账」。"},
]


def run_one(args: list):
    script = HERE / "classify.py"
    if not script.exists():
        return None, "找不到 classify.py（要和 check5.py 放在同一个文件夹里）"
    try:
        r = subprocess.run([sys.executable, str(script)] + args,
                           capture_output=True, text=True, timeout=15, cwd=HERE)
    except subprocess.TimeoutExpired:
        return None, "classify.py 跑了 15 秒还没结束"
    if r.returncode != 0:
        lines = (r.stderr or "").strip().splitlines()
        return None, "classify.py 运行报错：\n      " + "\n      ".join(lines[-4:] or ["(没有错误信息)"])

    out = (r.stdout or "").strip()
    start, end = out.find("{"), out.rfind("}")
    if start == -1 or end == -1:
        return None, f"打印的不是 JSON：{out[:80]!r}"
    try:
        return json.loads(out[start:end + 1]), None
    except json.JSONDecodeError as e:
        return None, f"不是合法 JSON：{e}"


def main() -> int:
    print()
    print("  第 5 关验收：商户分类")
    print("  " + "-" * 52)

    passed = 0
    for i, case in enumerate(CASES, 1):
        got, err = run_one(case["args"])
        label = f"[{i}/{len(CASES)}] classify.py {' '.join(case['args'])!r}"

        if err:
            print(f"\n  失败  {label}")
            print(f"      {err}")
            continue

        category = got.get("category")
        if category == case["category"]:
            passed += 1
            print(f"\n  通过  {label}")
        else:
            print(f"\n  失败  {label}")
            if category not in CATEGORIES:
                print(f"      你给的分类的「{category}」，不在规定类目里：")
                print(f"      {' / '.join(CATEGORIES)}")
            else:
                print(f"      期望 {case['category']!r}   你给的是 {category!r}")
            print(f"      提示：{case['hint']}")
            print(f"      你的输出：{json.dumps(got, ensure_ascii=False)}")

    print("\n  " + "-" * 52)
    print(f"  结果：{len(CASES)} 条里过了 {passed} 条")
    if passed == len(CASES):
        print("  第 5 关通过。可以来找我要第 6 关。")
        print()
        return 0
    print("  还没过。改 classify.py，再跑一次 python3 check5.py。")
    print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
