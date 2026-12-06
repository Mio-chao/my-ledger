#!/usr/bin/env python3
"""把微信/支付宝账单 CSV 里的「转账」补进公网看板。

微信好友转账通知不带金额，手机转发器抓不到；但微信账单 CSV 里
每一笔转账都有金额和对方。这个小工具只挑转账记录灌进看板，
普通消费不导入（那些手机推送已经记了，避免重复）。

用法：
    python3 导入微信转账.py 账单.csv            # 先预览，不写入
    python3 导入微信转账.py 账单.csv --go        # 真正导入
    python3 导入微信转账.py 账单.csv --go --all  # 连普通消费也导入（一般不用）

重复运行不会重复记账：同一笔交易的 event_key 相同，服务端会自动忽略。
"""
import argparse
import csv
import io
import json
import re
import sys
import urllib.request
from datetime import datetime
from decimal import Decimal, InvalidOperation

SERVER = "http://101.33.214.38:8787/ingest"
SOURCE = "wechat_import"
TIME_FMT = "%Y-%m-%d %H:%M:%S"

TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S",
    "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M",
)


def decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "gb18030", "utf-8"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def find_header(rows):
    """微信/支付宝两版模板列顺序不同，按列名找，不写死下标。"""
    for i, row in enumerate(rows[:40]):
        cells = [c.strip() for c in row]
        if not any("金额" in c for c in cells):
            continue
        if not any("交易时间" in c or "付款时间" in c for c in cells):
            continue
        idx = {}
        for j, c in enumerate(cells):
            if not c:
                continue
            if "交易时间" in c or "付款时间" in c or "交易创建时间" in c:
                idx.setdefault("time", j)
            elif "交易对方" in c:
                idx.setdefault("party", j)
            elif "商品" in c or "商品名称" in c:
                idx.setdefault("item", j)
            elif "金额" in c:
                idx.setdefault("amount", j)
            elif "收/支" in c or c in ("收支", "收支类型"):
                idx.setdefault("direction", j)
            elif "交易状态" in c or "当前状态" in c:
                idx.setdefault("status", j)
            elif "交易类型" in c:
                idx.setdefault("type", j)
            elif "交易单号" in c or "交易订单号" in c or c.strip() == "交易号":
                idx.setdefault("order", j)
        if "time" in idx and "amount" in idx:
            return i, idx
    raise ValueError("没找到表头：请确认这是微信/支付宝导出的原始 CSV")


def parse_ts(s):
    s = (s or "").strip()
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(s, fmt).strftime(TIME_FMT)
        except ValueError:
            continue
    return None


def parse_amount(s):
    s = re.sub(r"[¥￥,\s]", "", s or "")
    if not s:
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if d <= 0:
        return None
    return float(d)


PERSON_RE = re.compile(r"^[\u4e00-\u9fff]{2,4}$")
NON_PERSON = ("零钱", "余额", "银行", "财付通", "微信", "支付宝", "退款", "商家", "平台")


def is_transfer(trade_type, party):
    """转账判断：交易类型写明转账/红包，或对方是个人名字。"""
    ttype = trade_type or ""
    # 交易类型明确是消费/充值等，一律不算转账（哪怕对方名字像人名）
    if any(w in ttype for w in ("消费", "充值", "提现", "退款", "还款", "缴费")):
        return False
    if "转账" in ttype or "红包" in ttype or "收款" in ttype:
        return True
    if party and PERSON_RE.fullmatch(party) and not any(w in party for w in NON_PERSON):
        return True
    return False


def build_events(raw, only_transfer=True):
    rows = list(csv.reader(io.StringIO(decode(raw))))
    hi, idx = find_header(rows)
    events, stats = [], {"total": 0, "transfer": 0, "skipped": 0}
    for row in rows[hi + 1:]:
        if not row or len(row) <= max(idx.values()):
            continue
        stats["total"] += 1
        ts = parse_ts(row[idx["time"]])
        amount = parse_amount(row[idx["amount"]])
        if ts is None or amount is None:
            stats["skipped"] += 1
            continue
        status = row[idx["status"]] if "status" in idx else ""
        if any(w in status for w in ("已关闭", "交易失败", "已撤销", "未支付")):
            stats["skipped"] += 1
            continue
        dir_cell = (row[idx["direction"]] if "direction" in idx else "").replace(" ", "")
        if dir_cell not in ("支出", "收入"):
            stats["skipped"] += 1
            continue
        party = row[idx["party"]].strip() if "party" in idx else ""
        item = row[idx["item"]].strip() if "item" in idx else ""
        ttype = row[idx["type"]] if "type" in idx else ""
        transfer = is_transfer(ttype, party)
        if only_transfer and not transfer:
            continue
        merchant = party or item or None
        direction = "out" if dir_cell == "支出" else "in"
        if transfer:
            kind = "transfer"
        else:
            kind = "income" if direction == "in" else "spend"
        parsed = {
            "amount": amount,
            "direction": direction,
            "kind": kind,
            "merchant": merchant,
            "tail": None,
        }
        events.append({"source": SOURCE, "ts": ts, "parsed": parsed})
        stats["transfer"] += 1
    return events, stats


def send(events):
    payload = json.dumps({"events": events}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        SERVER, data=payload, headers={"Content-Type": "application/json"}
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    resp = opener.open(req, timeout=30)
    return resp.status, resp.read().decode("utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", help="微信/支付宝导出的账单 CSV 路径")
    ap.add_argument("--go", action="store_true", help="真正导入（不加则只预览）")
    ap.add_argument("--all", action="store_true", help="连普通消费也导入（默认只导转账）")
    args = ap.parse_args()

    with open(args.csv, "rb") as fh:
        events, stats = build_events(fh.read(), only_transfer=not args.all)

    print(f"账单共 {stats['total']} 行，选中 {stats['transfer']} 笔转账，跳过 {stats['skipped']} 行无效/中性记录。")
    if not events:
        print("没有需要导入的转账。")
        return 0
    print("\n将导入：")
    for e in events:
        p = e["parsed"]
        print(f"  {e['ts']} | {p['direction']} | ￥{p['amount']:.2f} | {p['kind']} | {p['merchant']}")

    if not args.go:
        print("\n（预览模式，未写入。确认无误后加 --go 真正导入）")
        return 0

    status, body = send(events)
    print(f"\n已提交，HTTP {status}，服务端返回：{body}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
