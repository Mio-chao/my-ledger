#!/usr/bin/env python3
"""第 7 关验收：网页看板（服务返回 HTML / 无外链 / 动态加载 / 真浏览器渲染）。

用法：python3 check7.py
"""
import json
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def p(amount, direction, merchant, tail, kind):
    return {"amount": amount, "direction": direction,
            "merchant": merchant, "tail": tail, "kind": kind}


def ev(source, ts, parsed):
    return {"source": source, "ts": ts, "parsed": parsed}


BATCH = [
    ev("wechat", "2026-11-09 20:16:05", p(19.9, "out", "瑞幸咖啡", None, "spend")),
    ev("bank_sms", "2026-11-09 20:16:20", p(19.9, "out", None, "8823", "spend")),
    ev("wechat", "2026-11-09 20:20:00", p(12.5, "out", "滴滴出行", None, "spend")),
    ev("bank_sms", "2026-11-09 18:00:00", p(2000.0, "out", "张伟", "8823", "transfer")),
    ev("bank_sms", "2026-11-05 10:00:00", p(18500.0, "in", None, "8823", "income")),
]

# 渲染后的页面里必须能找到这些内容（去掉千分位逗号后匹配）
MUST_SHOW = ["19.9", "瑞幸咖啡", "餐饮", "32.4", "18500", "转账", "滴滴出行"]


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_server(port: int, db_path: str):
    script = HERE / "server.py"
    if not script.exists():
        return None, "找不到 server.py"
    proc = subprocess.Popen(
        [sys.executable, str(script), "--port", str(port), "--db", db_path],
        cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    deadline = time.time() + 15
    while time.time() < deadline:
        if proc.poll() is not None:
            err = (proc.stderr.read() or b"").decode(errors="replace")
            lines = [l for l in err.strip().splitlines() if l.strip()][-5:]
            return None, "server.py 启动即退出：\n      " + "\n      ".join(lines or ["(无输出)"])
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return proc, None
        except OSError:
            time.sleep(0.3)
    proc.terminate()
    return None, "15 秒内没连上服务端口"


def req(port: int, method: str, path: str, body=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # noqa: BLE001
        return None, str(e)


def stop(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def find_chrome():
    for cand in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 "/Applications/Chromium.app/Contents/MacOS/Chromium",
                 "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                 "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"):
        if Path(cand).exists():
            return cand
    return None


def render_dom(browser: str, url: str) -> str:
    try:
        r = subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--no-proxy-server",
             "--virtual-time-budget=5000", "--dump-dom", url],
            capture_output=True, timeout=40)
        return r.stdout.decode(errors="replace")
    except Exception:  # noqa: BLE001
        return ""


def main() -> int:
    print()
    print("  第 7 关验收：网页看板（页面 / 无外链 / 动态加载 / 真浏览器渲染）")
    print("  " + "-" * 56)
    bad_total = 0
    port = free_port()
    tmpdir = tempfile.mkdtemp(prefix="ledger_exam7_")
    db_path = str(Path(tmpdir) / "exam.db")
    proc, err = start_server(port, db_path)
    if err:
        print(f"\n  失败  {err}")
        shutil.rmtree(tmpdir, ignore_errors=True)
        return 1

    def step(name, bad):
        nonlocal bad_total
        bad_total += len(bad)
        print(f"\n  [{'通过' if not bad else '失败'}] {name}")
        for b in bad:
            print(f"      {b}")

    try:
        # 先灌入数据，让页面有东西可显示
        req(port, "POST", "/ingest", {"events": BATCH})

        # ── 1. 首页是 HTML
        code, html = req(port, "GET", "/")
        b = []
        if code != 200:
            b.append(f"GET / 返回 {code}，应该返回 200 和一个网页")
        elif "<html" not in html.lower():
            b.append("返回的内容里没有 <html>，看起来不是网页")
        step("首页（GET / 返回一个 HTML 页面）", b)

        # ── 2. 不依赖外部资源（断网也要能打开）
        b = []
        if code == 200:
            external = re.findall(
                r"""(?:src|href)\s*=\s*["']https?://[^"']+""", html, re.I)
            external += re.findall(r"""url\(\s*['"]?https?://[^)]+\)""", html, re.I)
            if external:
                b.append("页面引用了外部资源（CDN），断网或内网环境会打不开："
                         + "; ".join(e[:60] for e in external[:3]))
        step("零外链（不引用任何 http(s) 外部资源，断网可用）", b)

        # ── 3. 数据来自接口，不是写死在页面里
        b = []
        if code == 200:
            if "/api/transactions" not in html and "/api/summary" not in html:
                b.append("页面里没有引用 /api/transactions 或 /api/summary —— "
                         "数据应该用 fetch 从接口动态加载，而不是写死在 HTML 里")
        step("动态加载（页面从接口取数据渲染）", b)

        # ── 4. 真浏览器渲染
        browser = find_chrome()
        if browser is None:
            print("\n  [跳过] 真浏览器渲染（没找到 Chrome/Edge，请自己开浏览器目测）")
            print("      手动验收：浏览器打开 http://127.0.0.1:{port}/ "
                  "，确认能看到瑞幸咖啡、滴滴、转账、工资这 5 笔")
        else:
            dom = render_dom(browser, f"http://127.0.0.1:{port}/")
            b = []
            if not dom or "<html" not in dom.lower():
                b.append("浏览器渲染失败（没拿到渲染后的页面）")
            else:
                flat = dom.replace(",", "").replace(" ", "")
                for needle in MUST_SHOW:
                    if needle.replace(",", "") not in flat:
                        b.append(f"渲染后的页面上找不到 {needle!r}——"
                                 f"金额、商户、分类、汇总都要真的显示出来")
            step("真浏览器渲染（Chrome 打开后页面上能看到 5 笔账）", b)

    finally:
        stop(proc)
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("\n  " + "-" * 56)
    if bad_total == 0:
        print("  第 7 关通过。七关全部完成——账本能看了。")
        print()
        return 0
    print(f"  有 {bad_total} 项没过。改完再跑一次 python3 check7.py。")
    print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
