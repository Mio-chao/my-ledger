#!/usr/bin/env python3
import argparse
import json
import math
import os
import re
import sqlite3
from datetime import datetime
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import classify as merchant_classifier
import parse as notification_parser


TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
MATCH_WINDOW_SECONDS = 5 * 60
AMOUNT_TOLERANCE = Decimal("0.01")
DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ledger.db")
INDEX_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>记账看板</title>
<style>
:root {
  color-scheme: light;
  --ink: #202a29;
  --muted: #71807c;
  --line: #e4e9e6;
  --paper: #ffffff;
  --canvas: #f3f6f4;
  --green: #147a57;
  --green-soft: #e7f4ee;
  --red: #c34d45;
  --red-soft: #fbefed;
  --accent: #d8ef62;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--canvas);
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
               "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  font-size: 14px;
}
button { font: inherit; }
.topbar {
  height: 62px;
  background: var(--paper);
  border-bottom: 1px solid var(--line);
}
.topbar-inner, main {
  width: min(1120px, calc(100% - 48px));
  margin: 0 auto;
}
.topbar-inner {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.brand { display: flex; align-items: center; gap: 10px; font-weight: 700; }
.brand-mark {
  display: grid;
  width: 29px;
  height: 29px;
  place-items: center;
  color: var(--ink);
  background: var(--accent);
  border-radius: 7px;
  font-size: 17px;
}
.brand-name { font-size: 15px; }
.topbar-note { color: var(--muted); font-size: 12px; }
main { padding: 34px 0 56px; }
.page-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 24px;
}
h1 { margin: 0; font-size: 25px; line-height: 1.25; font-weight: 700; }
.subtitle { margin: 7px 0 0; color: var(--muted); font-size: 13px; }
.refresh {
  min-height: 36px;
  padding: 0 12px;
  border: 1px solid #d5deda;
  border-radius: 6px;
  color: var(--ink);
  background: var(--paper);
  cursor: pointer;
}
.refresh:hover { background: #f7faf8; border-color: #aebbb5; }
.refresh:focus-visible { outline: 3px solid #a9d9c4; outline-offset: 2px; }
.heading-actions { display: flex; align-items: center; gap: 8px; }
.month-control { display: flex; align-items: center; gap: 7px; color: var(--muted); font-size: 12px; }
.month-control input {
  min-height: 36px;
  max-width: 160px;
  padding: 0 8px;
  border: 1px solid #d5deda;
  border-radius: 6px;
  background: var(--paper);
  color: var(--ink);
  font: inherit;
}
.month-control input:focus-visible { outline: 3px solid #a9d9c4; outline-offset: 2px; }
.metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin-bottom: 30px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--paper);
}
.metric { min-width: 0; padding: 21px 24px 23px; }
.metric + .metric { border-left: 1px solid var(--line); }
.metric-label { color: var(--muted); font-size: 13px; }
.metric-value {
  margin-top: 10px;
  font-size: 27px;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
  font-weight: 650;
}
.metric-value.spend { color: var(--red); }
.metric-value.income { color: var(--green); }
.currency { margin-right: 4px; font-size: 15px; font-weight: 500; }
.section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line);
}
h2 { margin: 0; font-size: 17px; font-weight: 700; }
.row-count { color: var(--muted); font-size: 12px; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; text-align: left; }
thead th {
  padding: 12px 14px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}
thead th:first-child, tbody td:first-child { padding-left: 4px; }
thead th:last-child, tbody td:last-child { padding-right: 4px; text-align: right; }
tbody tr { border-top: 1px solid var(--line); }
tbody td { padding: 15px 14px; vertical-align: middle; }
.date { color: #66736f; white-space: nowrap; font-size: 13px; font-variant-numeric: tabular-nums; }
.merchant { min-width: 150px; font-weight: 600; }
.category {
  display: inline-block;
  padding: 4px 8px;
  border-radius: 4px;
  background: #edf2ef;
  color: #53635d;
  font-size: 12px;
  white-space: nowrap;
}
.sources { color: #66736f; font-size: 12px; white-space: nowrap; }
.amount { white-space: nowrap; font-weight: 650; font-variant-numeric: tabular-nums; }
.amount.out { color: var(--red); }
.amount.in { color: var(--green); }
.amount.neutral { color: #56635f; }
.state-row td { padding: 42px 12px; color: var(--muted); text-align: center; }
.error { color: var(--red) !important; }
@media (max-width: 680px) {
  .topbar { height: 56px; }
  .topbar-inner, main { width: min(100% - 32px, 560px); }
  main { padding-top: 25px; }
  .page-heading { align-items: flex-start; flex-direction: column; }
  .heading-actions { width: 100%; justify-content: space-between; }
  h1 { font-size: 22px; }
  .metrics { margin-bottom: 25px; }
  .metric { padding: 16px 12px 18px; }
  .metric-label { font-size: 12px; }
  .metric-value { margin-top: 9px; font-size: 20px; }
  .currency { margin-right: 2px; font-size: 12px; }
  .table-wrap { overflow: visible; }
  table, tbody { display: block; width: 100%; }
  thead { display: none; }
  tbody tr:not(.state-row) {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 4px 12px;
    padding: 13px 0;
  }
  tbody td { display: block; min-width: 0; padding: 0; }
  tbody td:first-child { grid-column: 1; grid-row: 1; }
  tbody td:nth-child(2) { grid-column: 1; grid-row: 2; }
  tbody td:nth-child(3) { grid-column: 1; grid-row: 3; }
  tbody td:nth-child(4) { grid-column: 1; grid-row: 4; }
  tbody td:last-child {
    grid-column: 2;
    grid-row: 1 / span 2;
    align-self: center;
    padding: 0;
    text-align: right;
  }
  .merchant { min-width: 0; }
  .sources { padding-top: 2px !important; }
  .state-row { display: table-row !important; }
  .state-row td { padding: 38px 8px !important; }
}
@media (max-width: 360px) {
  .topbar-inner, main { width: calc(100% - 24px); }
  .metric { padding-right: 8px; padding-left: 8px; }
  .metric-value { font-size: 18px; }
  .subtitle { font-size: 12px; }
}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand"><span class="brand-mark" aria-hidden="true">￥</span><span class="brand-name">Ledger</span></div>
    <span class="topbar-note">个人账本</span>
  </div>
</header>
<main>
  <section class="page-heading" aria-labelledby="page-title">
    <div>
      <h1 id="page-title">记账看板</h1>
      <p class="subtitle">收支概览与近期流水</p>
    </div>
    <div class="heading-actions">
      <label class="month-control">月份 <input type="month" id="month-picker"></label>
      <button class="refresh" id="refresh" type="button" title="重新加载数据">↻ 刷新</button>
    </div>
  </section>
  <section class="metrics" aria-label="收支汇总">
    <div class="metric">
      <div class="metric-label">总支出</div>
      <div class="metric-value spend"><span class="currency">￥</span><span id="spend">--</span></div>
    </div>
    <div class="metric">
      <div class="metric-label">总收入</div>
      <div class="metric-value income"><span class="currency">￥</span><span id="income">--</span></div>
    </div>
    <div class="metric">
      <div class="metric-label">交易笔数</div>
      <div class="metric-value"><span id="count">--</span><span class="currency">笔</span></div>
    </div>
  </section>
  <section aria-labelledby="transactions-title">
    <div class="section-head">
      <h2 id="transactions-title">交易流水</h2>
      <span class="row-count" id="row-count">加载中</span>
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr><th>时间</th><th>商户</th><th>分类</th><th>来源</th><th>金额</th></tr></thead>
        <tbody id="transactions"><tr class="state-row"><td colspan="5">正在加载流水…</td></tr></tbody>
      </table>
    </div>
  </section>
</main>
<script>
const money = value => new Intl.NumberFormat('zh-CN', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2
}).format(Number(value) || 0);

function makeCell(className, text) {
  const cell = document.createElement('td');
  if (className) cell.className = className;
  cell.textContent = text;
  return cell;
}

function renderTransactions(items) {
  const body = document.getElementById('transactions');
  body.replaceChildren();
  document.getElementById('row-count').textContent = `${items.length} 笔记录`;
  if (!items.length) {
    const row = document.createElement('tr');
    row.className = 'state-row';
    const cell = makeCell('', '暂无交易记录');
    cell.colSpan = 5;
    row.append(cell);
    body.append(row);
    return;
  }

  [...items].sort((a, b) => String(b.ts).localeCompare(String(a.ts))).forEach(item => {
    const row = document.createElement('tr');
    const direction = item.direction === 'out' ? 'out' : item.direction === 'in' ? 'in' : 'neutral';
    row.append(
      makeCell('date', item.ts || '—'),
      makeCell('merchant', item.merchant || '—'),
      makeCell('', '')
    );
    const categoryCell = row.lastElementChild;
    const category = document.createElement('span');
    category.className = 'category';
    category.textContent = item.category || '其他';
    categoryCell.append(category);
    const sourceText = item.app ? item.app + '通知' : (Array.isArray(item.sources) && item.sources.length ? item.sources.join('、') : '—');
    row.append(makeCell('sources', sourceText));
    const amountCell = makeCell(`amount ${direction}`, `${direction === 'out' ? '−' : direction === 'in' ? '+' : ''}￥${money(item.amount)}`);
    row.append(amountCell);
    body.append(row);
  });
}

async function loadDashboard() {
  const button = document.getElementById('refresh');
  const month = document.getElementById('month-picker').value;
  const query = month ? `?month=${encodeURIComponent(month)}` : '';
  const body = document.getElementById('transactions');
  button.disabled = true;
  button.textContent = '加载中…';
  try {
    const [summaryResponse, transactionsResponse] = await Promise.all([
      fetch(`/api/summary${query}`),
      fetch(`/api/transactions${query}`)
    ]);
    if (!summaryResponse.ok || !transactionsResponse.ok) {
      throw new Error('接口暂时不可用，请稍后重试');
    }
    const [summary, transactionPayload] = await Promise.all([
      summaryResponse.json(),
      transactionsResponse.json()
    ]);
    document.getElementById('spend').textContent = money(summary.spend);
    document.getElementById('income').textContent = money(summary.income);
    document.getElementById('count').textContent = String(summary.count ?? 0);
    renderTransactions(Array.isArray(transactionPayload.data) ? transactionPayload.data : []);
  } catch (error) {
    body.replaceChildren();
    const row = document.createElement('tr');
    row.className = 'state-row';
    const cell = makeCell('error', error.message || '加载失败，请重试');
    cell.colSpan = 5;
    row.append(cell);
    body.append(row);
    document.getElementById('row-count').textContent = '加载失败';
  } finally {
    button.disabled = false;
    button.textContent = '↻ 刷新';
  }
}

document.getElementById('refresh').addEventListener('click', loadDashboard);
const monthPicker = document.getElementById('month-picker');
const now = new Date();
monthPicker.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
monthPicker.addEventListener('change', loadDashboard);
loadDashboard();
</script>
</body>
</html>
"""


def parse_timestamp(value):
    if not isinstance(value, str):
        raise ValueError("ts must be a timestamp string")
    parsed = datetime.strptime(value, TIME_FORMAT)
    if parsed.strftime(TIME_FORMAT) != value:
        raise ValueError("ts must use YYYY-MM-DD HH:MM:SS format")
    return parsed


def hook_timestamp(value):
    if value is None:
        return datetime.now().strftime(TIME_FORMAT)
    if isinstance(value, bool):
        raise ValueError("ts must be a timestamp or formatted date string")
    if isinstance(value, int):
        epoch = value / 1000 if abs(value) >= 1_000_000_000_000 else value
        return datetime.fromtimestamp(epoch).strftime(TIME_FORMAT)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("ts must be finite")
        epoch = value / 1000 if abs(value) >= 1_000_000_000_000 else value
        return datetime.fromtimestamp(epoch).strftime(TIME_FORMAT)
    if isinstance(value, str):
        value = value.strip()
        if re.fullmatch(r"[+-]?\d+", value):
            return hook_timestamp(int(value))
        parse_timestamp(value)
        return value
    raise ValueError("ts must be a timestamp or formatted date string")


def hook_source(payload):
    package = payload.get("pkg")
    if package == "com.tencent.mm":
        return "wechat"
    if package == "com.eg.android.AlipayGphone":
        return "alipay"
    if package == "com.unionpay":
        return "unionpay"

    sender = payload.get("from")
    if isinstance(sender, str) and sender and sender.isascii() and sender.isdigit():
        return "bank_sms"
    if isinstance(sender, int) and not isinstance(sender, bool):
        return "bank_sms"
    return "notify"


def parse_hook_text(text):
    parsed = notification_parser.parse(text)
    return None if parsed.get("amount") is None else parsed


def validate_events(events):
    if not isinstance(events, list):
        raise ValueError("events must be a list")
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("each event must be an object")
        if "source" not in event:
            raise ValueError("event source is required")
        timestamp = event.get("ts")
        parse_timestamp(timestamp)
        parsed = event.get("parsed")
        if not isinstance(parsed, dict):
            raise ValueError("event parsed data must be an object")
        amount = parsed.get("amount")
        if isinstance(amount, bool) or not isinstance(amount, (int, float)):
            raise ValueError("parsed amount must be numeric")
        if parsed.get("direction") is None or parsed.get("kind") is None:
            raise ValueError("parsed direction and kind are required")


def event_key(event):
    canonical = {
        "source": event.get("source"),
        "ts": event["ts"],
        "parsed": event["parsed"],
    }
    return json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def log_raw_hook(db_path, payload):
    """把每条 /hook 原始报文留档，方便排查手机端到底发了什么。"""
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(db_path)), "hook-raw.jsonl")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        pass


def initialize_database(db_path):
    parent = os.path.dirname(os.path.abspath(db_path))
    os.makedirs(parent, exist_ok=True)
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                event_key TEXT PRIMARY KEY,
                source TEXT,
                ts TEXT NOT NULL,
                parsed_json TEXT NOT NULL
            )
            """
        )


def same_transaction(left, right):
    if left["direction"] != right["direction"] or left["kind"] != right["kind"]:
        return False
    if abs((left["datetime"] - right["datetime"]).total_seconds()) > MATCH_WINDOW_SECONDS:
        return False
    try:
        difference = abs(Decimal(str(left["amount"])) - Decimal(str(right["amount"])))
    except (InvalidOperation, TypeError, ValueError):
        return False
    return difference < AMOUNT_TOLERANCE


def merge_events(events):
    ordered = sorted(
        events,
        key=lambda event: (parse_timestamp(event["ts"]), event["_order"]),
    )
    groups = []
    for event in ordered:
        timestamp = parse_timestamp(event["ts"])
        current = {
            "source": event.get("source"),
            "ts": event["ts"],
            "datetime": timestamp,
            **event["parsed"],
        }
        matches = [
            group for group in groups
            if all(same_transaction(current, member) for member in group["members"])
        ]
        if not matches:
            groups.append({
                "members": [current],
                "amount": current.get("amount"),
                "direction": current.get("direction"),
                "merchant": current.get("merchant"),
                "tail": current.get("tail"),
                "kind": current.get("kind"),
                "app": current.get("app"),
                "sources": [current["source"]],
                "ts": current["ts"],
                "datetime": current["datetime"],
            })
            continue

        group = min(
            matches,
            key=lambda candidate: min(
                abs((timestamp - member["datetime"]).total_seconds())
                for member in candidate["members"]
            ),
        )
        group["members"].append(current)
        if group["merchant"] is None and current.get("merchant") is not None:
            group["merchant"] = current["merchant"]
        if group.get("app") is None and current.get("app") is not None:
            group["app"] = current["app"]
        if group["tail"] is None and current.get("tail") is not None:
            group["tail"] = current["tail"]
        if current["source"] not in group["sources"]:
            group["sources"].append(current["source"])

    groups.sort(key=lambda group: group["datetime"])
    pending_spends = []
    for group in groups:
        if group["kind"] == "spend" and group["direction"] == "out":
            pending_spends.append(group)
            continue
        if group["kind"] != "income" or group["direction"] != "in":
            continue

        for index, spend in enumerate(pending_spends):
            if not spend["sources"] or not group["sources"]:
                continue
            if spend["sources"][0] != group["sources"][0]:
                continue
            seconds = (group["datetime"] - spend["datetime"]).total_seconds()
            if not 0 < seconds <= MATCH_WINDOW_SECONDS:
                continue
            try:
                amount_difference = abs(
                    Decimal(str(group["amount"])) - Decimal(str(spend["amount"]))
                )
            except (InvalidOperation, TypeError, ValueError):
                continue
            if amount_difference <= AMOUNT_TOLERANCE:
                group["kind"] = "refund"
                pending_spends.pop(index)
                break

    transactions = []
    for group in groups:
        transaction = {
            "amount": group["amount"],
            "direction": group["direction"],
            "merchant": group["merchant"],
            "tail": group["tail"],
            "kind": group["kind"],
            "category": merchant_classifier.classify(group["merchant"], group["kind"]),
            "app": group.get("app"),
            "sources": group["sources"],
            "ts": group["ts"],
        }
        transactions.append(transaction)
    return transactions


def read_transactions(db_path):
    with sqlite3.connect(db_path) as connection:
        rows = connection.execute(
            "SELECT source, ts, parsed_json FROM events ORDER BY rowid"
        ).fetchall()
    events = []
    for index, (source, timestamp, parsed_json) in enumerate(rows):
        events.append({
            "source": source,
            "ts": timestamp,
            "parsed": json.loads(parsed_json),
            "_order": index,
        })
    return merge_events(events)


def make_handler(db_path):
    class LedgerHandler(BaseHTTPRequestHandler):
        def send_json(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def send_html(self, status, html):
            body = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path == "/hook":
                try:
                    content_length = int(self.headers.get("Content-Length", "0"))
                    if content_length <= 0:
                        raise ValueError("request body is required")
                    payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
                    if not isinstance(payload, dict):
                        raise ValueError("request body must be an object")

                    log_raw_hook(db_path, payload)

                    text = payload.get("text")
                    if text is None or text == "":
                        self.send_json(200, {"ok": True, "ignored": "empty"})
                        return
                    if not isinstance(text, str):
                        raise ValueError("text must be a string")

                    parsed = parse_hook_text(text)
                    if parsed is None:
                        self.send_json(200, {"ok": True, "ignored": "unparsed"})
                        return

                    event = {
                        "source": hook_source(payload),
                        "ts": hook_timestamp(payload["ts"]) if "ts" in payload else hook_timestamp(None),
                        "parsed": parsed,
                    }
                    validate_events([event])
                    with sqlite3.connect(db_path) as connection:
                        connection.execute(
                            "INSERT OR IGNORE INTO events (event_key, source, ts, parsed_json) "
                            "VALUES (?, ?, ?, ?)",
                            (
                                event_key(event),
                                event["source"],
                                event["ts"],
                                json.dumps(event["parsed"], ensure_ascii=False,
                                           sort_keys=True, separators=(",", ":")),
                            ),
                        )
                    self.send_json(200, {"ok": True})
                except Exception as error:
                    self.send_json(200, {"ok": False, "error": str(error)})
                return

            if self.path != "/ingest":
                self.send_json(404, {"ok": False, "error": "not found"})
                return
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
                if content_length <= 0:
                    raise ValueError("request body is required")
                payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("request body must be an object")
                events = payload.get("events")
                validate_events(events)
                with sqlite3.connect(db_path) as connection:
                    for event in events:
                        key = event_key(event)
                        connection.execute(
                            "INSERT OR IGNORE INTO events (event_key, source, ts, parsed_json) "
                            "VALUES (?, ?, ?, ?)",
                            (
                                key,
                                event.get("source"),
                                event["ts"],
                                json.dumps(event["parsed"], ensure_ascii=False,
                                           sort_keys=True, separators=(",", ":")),
                            ),
                        )
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError) as error:
                self.send_json(400, {"ok": False, "error": str(error)})
                return
            self.send_json(200, {"ok": True})

        def do_GET(self):
            request_url = urlparse(self.path)
            path = request_url.path
            query = parse_qs(request_url.query)
            month_values = query.get("month")
            month = month_values[0] if month_values else None

            if path == "/":
                self.send_html(200, INDEX_HTML)
                return
            if path == "/api/transactions":
                transactions = read_transactions(db_path)
                if month:
                    transactions = [
                        transaction for transaction in transactions
                        if str(transaction.get("ts", "")).startswith(month)
                    ]
                self.send_json(200, {"data": transactions})
                return
            if path == "/api/summary":
                transactions = read_transactions(db_path)
                if month:
                    transactions = [
                        transaction for transaction in transactions
                        if str(transaction.get("ts", "")).startswith(month)
                    ]
                spend = Decimal("0")
                income = Decimal("0")
                for transaction in transactions:
                    amount = Decimal(str(transaction["amount"]))
                    if transaction["kind"] == "spend" and transaction["direction"] == "out":
                        spend += amount
                    elif transaction["kind"] == "income" and transaction["direction"] == "in":
                        income += amount
                self.send_json(200, {
                    "spend": float(spend),
                    "income": float(income),
                    "count": len(transactions),
                })
                return
            self.send_json(404, {"error": "not found"})

        def log_message(self, format_string, *args):
            super().log_message(format_string, *args)

    return LedgerHandler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--db", default=DEFAULT_DB_PATH)
    args = parser.parse_args()

    initialize_database(args.db)
    server = ThreadingHTTPServer(("", args.port), make_handler(args.db))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
