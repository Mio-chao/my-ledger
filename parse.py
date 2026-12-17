#!/usr/bin/env python3
import json
import re
import sys


NUMBER_RE = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
AMOUNT_RE = re.compile(
    rf"(?<![\d.,])(?:[¥￥]\s*[+-]?\s*{NUMBER_RE}|"
    rf"[+-]?\s*{NUMBER_RE}\s*元)"
)
ACTION_RE = re.compile(
    r"消费|支出|付款|支付|扣款|转出|购买|收入|收款|到账|入账|转入|"
    r"收到|已收|退款|返现|充值|提现|转账|缴费|还款|存入|代发"
)
IN_WORDS = ("收入", "收款", "到账", "入账", "转入", "收到", "已收", "退款", "返现")
OUT_WORDS = (
    "消费", "支出", "付款", "支付", "扣款", "转出", "购买", "充值", "提现",
    "还款",
)
BALANCE_RE = re.compile(r"余额(?!宝)")
COMPLETED_TRANSACTION_RE = re.compile(
    r"支付(?!宝)|付款|实付|扣款|消费|支出|收到|到账|转入|退款|"
    r"转账|转出|收款|入账|收入|充值|提现|还款|缴费|存入|代发"
)
# 预告、月度账单、营销广告都不是真实发生的交易，必须在解析前整条跳过。
# 注意不要误伤真实扣款通知（如建行"支出人民币X元"、支付宝"已付款X元"）。
SKIP_RE = re.compile(
    r"将自动付款|确认收货后再扣款|0元下单|"
    r"账单已更新|消费总额|本期消费|共消费|实际应付|话费账单|短信账单|"
    r"抽中|抽一把|无门槛红包|最高\d+(?:\.\d+)?元(?:无门槛)?红包|"
    r"参与抽奖|抽奖|等你来抽|未中奖|中奖有机会|手机大奖|低价参与|抽手机|"
    r"立减金|领取链接|员工代码|回复[“\"']?1[”\"']|送给您"
)
AMOUNT_POSITIVE_RE = re.compile(r"实付|实际支付|订单金额|支付(?!宝)|付款")
AMOUNT_NEGATIVE_RE = re.compile(r"券|红包|优惠|立减|额度")
NAME_STOP = r"(?:消费|支出|付款|支付|扣款|转账|转出|收款|收入|到账|入账|退款|充值|提现)"
NAME_END = rf"(?={NAME_STOP}|[¥￥]|[+-]?\s*{NUMBER_RE}\s*元)"
NAME_RE = re.compile(r"[A-Za-z0-9\u4e00-\u9fff·&().（）_ -]{1,30}\Z")
TAIL_RE = re.compile(r"(?:尾号|账户|卡号)\s*[:：]?\s*(\d{2,4})(?!\d)")
NON_MERCHANT_RE = re.compile(r"跨行转账|转账|消费|支出|付款|支付|扣款|入账|到账|收入|收款")
REFUND_RE = re.compile(r"退款|退货|原路返回")
TRANSFER_RE = re.compile(r"转账|转入|转出|余额宝|零钱通|信用卡还款|还信用卡")
PERSON_TRANSFER_PATTERNS = (
    re.compile(r"向\s*([\u4e00-\u9fff]{2,4})\s*转账"),
    re.compile(r"转账\s*给\s*([\u4e00-\u9fff]{2,4})"),
    re.compile(r"转给\s*([\u4e00-\u9fff]{2,4})"),
)
NON_PERSON_NAMES = re.compile(r"银行|账户|银行卡|信用卡|余额|零钱|个人|商户|公司|平台")

# 通知第一行是 App 包名。原文里大多没有真实商家名，用来源平台作为商户列的兜底。
APP_PLATFORM = {
    "com.chinamworld.main": "建设银行",
    "com.eg.android.AlipayGphone": "支付宝",
    "com.tencent.mm": "微信",
    "me.ele": "饿了么",
    "com.xunmeng.pinduoduo": "拼多多",
    "com.jingdong.app.mall": "京东",
    "com.ss.android.ugc.aweme": "抖音",
    "com.ss.android.ugc.aweme.lite": "抖音",
    "com.ss.android.ugc.livelite": "抖音",
    "com.greenpoint.android.mc10086.activity": "中国移动",
    "com.android.mms": "短信",
    "co.runner.app": "悦跑圈",
}


def parse_platform(text):
    """从通知首行的 App 包名识别来源平台；识别不了返回 None。"""
    first = text.split("\n", 1)[0].strip()
    return APP_PLATFORM.get(first)


def is_balance_amount(text, start, end):
    balance = None
    for match in BALANCE_RE.finditer(text, 0, start):
        balance = match
    if balance is None:
        return False
    between = text[balance.end():start]
    return len(between) <= 24 and not ACTION_RE.search(between)


def parse_amount(text):
    choices = []
    for match in AMOUNT_RE.finditer(text):
        if is_balance_amount(text, match.start(), match.end()):
            continue
        number = re.search(NUMBER_RE, match.group())
        if number is None:
            continue
        prefix = text[max(0, match.start() - 24):match.start()]
        score = 0
        if AMOUNT_POSITIVE_RE.search(prefix):
            score += 2
        if AMOUNT_NEGATIVE_RE.search(prefix):
            score -= 1
        choices.append((score, match.start(), float(number.group().replace(",", ""))))
    if not choices:
        return None, None
    _, start, amount = max(choices, key=lambda item: (item[0], -item[1]))
    return amount, start


def parse_direction(text, amount_start):
    if REFUND_RE.search(text):
        return "in"
    if re.search(r"转入(?:余额宝|零钱通)", text):
        return "out"
    if re.search(r"(?:向[你您]转账|转账给[你您])", text):
        return "in"

    actions = [(word, "in") for word in IN_WORDS]
    actions.extend((word, "out") for word in OUT_WORDS)
    matches = []
    for word, direction in actions:
        for match in re.finditer(re.escape(word), text):
            if match.start() <= amount_start:
                distance = amount_start - match.end()
            else:
                distance = match.start() - amount_start
            if distance <= 40:
                matches.append((distance, direction))
    return min(matches, default=(0, "out"))[1]


def parse_merchant(text):
    inline_patterns = (
        re.compile(r"你在(.{1,20}?)平台商户"),
        re.compile(r"向(.{1,20}?)付款"),
        re.compile(r"[（(]([^）)]{1,30}?)(?:平台)?商户?[）)]"),
    )
    for pattern in inline_patterns:
        match = pattern.search(text)
        if not match:
            continue
        name = match.group(1).strip(" \t\r\n:：,，;；。！？、\"'“”‘’()（）[]【】")
        if NAME_RE.fullmatch(name) and not NON_MERCHANT_RE.search(name):
            return name

    bracketed = re.compile(r"(?:【([^】]{1,30})】|\[([^\]]{1,30})\])")
    for match in bracketed.finditer(text):
        after = text[match.end():match.end() + 12]
        if not re.match(r"\s*(?:消费|支出|付款|支付|扣款|购买|收款|收入|到账|入账)", after):
            continue
        name = (match.group(1) or match.group(2)).strip()
        if NAME_RE.fullmatch(name) and not NON_MERCHANT_RE.search(name):
            return name

    patterns = (
        rf"(?:支付凭证|付款凭证|收款凭证|商户(?:名称)?)\s*[:：]\s*(.+?){NAME_END}",
        rf"(?:支付宝|微信支付|微信|云闪付|财付通|Apple\s*Pay)\s+(.+?)\s+{NAME_END}",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if not match:
            continue
        name = match.group(1).strip(" \t\r\n:：,，;；。")
        if NAME_RE.fullmatch(name) and not NON_MERCHANT_RE.search(name) and not re.search(
            r"已成功|成功支付|支付成功|付款成功|消费成功|请确认", name
        ):
            return name

    for pattern in PERSON_TRANSFER_PATTERNS:
        match = pattern.search(text)
        if match:
            name = match.group(1)
            if not NON_PERSON_NAMES.search(name):
                return name
    return None


def parse_tail(text):
    match = TAIL_RE.search(text)
    return match.group(1) if match else None


def parse_kind(text, direction):
    if REFUND_RE.search(text):
        return "refund"
    if TRANSFER_RE.search(text):
        return "transfer"
    return "income" if direction == "in" else "spend"


def parse(text):
    # 这些是“预告/账单/广告”，不是真实发生的交易，直接跳过
    if SKIP_RE.search(text):
        return {
            "amount": None,
            "direction": "out",
            "merchant": None,
            "tail": None,
            "kind": "spend",
            "app": None,
        }
    if not COMPLETED_TRANSACTION_RE.search(text):
        return {
            "amount": None,
            "direction": "out",
            "merchant": None,
            "tail": None,
            "kind": "spend",
            "app": None,
        }

    amount, amount_start = parse_amount(text)
    if amount is not None and amount <= 0:
        return {
            "amount": None,
            "direction": "out",
            "merchant": None,
            "tail": None,
            "kind": "spend",
            "app": None,
        }
    direction = parse_direction(text, amount_start) if amount_start is not None else "out"
    kind = parse_kind(text, direction)
    merchant = parse_merchant(text) or parse_platform(text)
    return {
        "amount": amount,
        "direction": "in" if kind == "refund" else direction,
        "merchant": merchant,
        "tail": parse_tail(text),
        "kind": kind,
        "app": parse_platform(text),
    }


def main():
    text = sys.argv[1] if len(sys.argv) > 1 else ""
    result = parse(text)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
