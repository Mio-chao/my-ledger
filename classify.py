#!/usr/bin/env python3
import json
import re
import sys


CATEGORY_KEYWORDS = (
    ("餐饮", (
        "瑞幸", "星巴克", "麦当劳", "肯德基", "美团", "饿了么", "咖啡", "奶茶",
        "餐饮", "餐厅", "饭店", "外卖", "汉堡", "烤肉", "火锅", "海底捞", "面包", "茶饮",
    )),
    ("交通", (
        "滴滴", "出行", "地铁", "公交", "加油", "铁路", "航空", "打车", "高铁",
        "火车票", "出租车", "停车", "高速", "客运",
    )),
    ("日用品", (
        "超市", "便利店", "全家", "京东", "淘宝", "拼多多", "天猫", "盒马", "山姆",
        "沃尔玛", "家乐福", "商店", "杂货",
    )),
    ("居住", (
        "房租", "租房", "物业", "水费", "电费", "电网", "自来水", "燃气", "燃气公司",
        "煤气", "暖气", "供暖", "住房", "链家", "贝壳找房", "房产",
    )),
    ("娱乐", (
        "电影", "影院", "爱奇艺", "腾讯视频", "优酷", "网易云音乐", "qq音乐",
        "游戏", "steam", "游乐园", "演唱会", "ktv", "网吧", "娱乐",
    )),
    ("医疗", (
        "医院", "药店", "药房", "诊所", "医疗", "挂号", "医保", "体检", "口腔",
        "眼科", "药品",
    )),
    ("学习", (
        "学校", "教育", "培训", "课程", "书店", "图书", "学费", "考试", "考研",
        "网课", "学习",
    )),
    ("通讯", ("移动", "联通", "电信", "话费", "宽带", "通信")),
    ("服饰", (
        "nike", "adidas", "优衣库", "服饰", "服装", "衣物", "鞋店", "鞋服", "童装",
        "zara", "hm", "安踏", "李宁", "特步",
    )),
)

PAYMENT_PREFIX_RE = re.compile(
    r"^(?:支付宝|微信支付|微信|云闪付|财付通|apple\s*pay)\s*[-_—:：]\s*",
    re.IGNORECASE,
)


def normalize_merchant(merchant):
    name = str(merchant or "").strip().casefold()
    while True:
        stripped = PAYMENT_PREFIX_RE.sub("", name, count=1).strip()
        if stripped == name:
            return name
        name = stripped


def classify(merchant, kind="spend"):
    if kind == "transfer":
        return "转账"
    if kind == "income":
        return "收入"

    name = normalize_merchant(merchant)
    for category, keywords in CATEGORY_KEYWORDS:
        if any(keyword.casefold() in name for keyword in keywords):
            return category
    return "其他"


def main():
    merchant = sys.argv[1] if len(sys.argv) > 1 else ""
    kind = sys.argv[2] if len(sys.argv) > 2 else "spend"
    print(json.dumps({"category": classify(merchant, kind)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
