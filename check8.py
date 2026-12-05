#!/usr/bin/env python3
"""第 8 关验收：接手机（原始通知文本 → 解析 → 入库）。

用法：python3 check8.py
"""
import json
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
            lines = [l for l in err.strip().splitlines() if l.strip()][-6:]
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
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception as e:  # noqa: BLE001
        return None, {"_error": str(e)}


def stop(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def txns(port):
    code, resp = req(port, "GET", "/api/transactions")
    return resp.get("data") or []


def main() -> int:
    print()
    print("  第 8 关验收：接手机（原始通知 → 自动解析 → 入库）")
    print("  " + "-" * 56)
    bad_total = 0
    port = free_port()
    tmpdir = tempfile.mkdtemp(prefix="ledger_exam8_")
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
        # ── 1. 一条微信通知（SmsForwarder 发过来的原始格式）
        hook = {"text": "微信支付凭证：瑞幸咖啡 消费¥19.90",
                "title": "微信支付", "pkg": "com.tencent.mm",
                "from": "", "ts": "2026-11-09 20:16:05"}
        code, resp = req(port, "POST", "/hook", hook)
        b = []
        if code != 200:
            b.append(f"POST /hook 返回 {code}，应该返回 200（收到就应答，别让手机端干等）")
        rows = txns(port)
        if len(rows) != 1:
            b.append(f"推 1 条微信通知后应有 1 笔账，现在是 {len(rows)} 笔")
        else:
            t = rows[0]
            if abs(float(t.get("amount", 0)) - 19.9) > 0.01:
                b.append(f"金额应为 19.9，你的是 {t.get('amount')!r}（要调用 parse 解析文本）")
            if t.get("merchant") != "瑞幸咖啡":
                b.append(f"商户应为「瑞幸咖啡」，你的是 {t.get('merchant')!r}")
            if t.get("category") != "餐饮":
                b.append(f"分类应为「餐饮」，你的是 {t.get('category')!r}")
            if t.get("direction") != "out" or t.get("kind") != "spend":
                b.append(f"应该是 out/spend，你的是 {t.get('direction')!r}/{t.get('kind')!r}")
            if not t.get("sources"):
                b.append("sources 是空的，来源一定要记下来（以后排查漏账全靠它）")
        step("微信通知（原始文本 → 解析 → 入库）", b)

        # ── 2. 同一笔的银行短信，应该合并，不能记两笔
        hook2 = {"text": "您账户8823于11月09日20:16在【瑞幸咖啡】消费人民币19.90元，余额1,234.56元。",
                 "title": "95555", "pkg": "com.android.mms",
                 "from": "95555", "ts": "2026-11-09 20:16:20"}
        req(port, "POST", "/hook", hook2)
        rows = txns(port)
        b = []
        if len(rows) != 1:
            b.append(f"同一笔被微信和银行各报一次，应该合并成 1 笔，现在是 {len(rows)} 笔")
        else:
            srcs = rows[0].get("sources") or []
            if len(set(srcs)) < 2:
                b.append(f"合并后 sources 应该有 2 个不同来源，你的是 {srcs!r}")
        step("跨渠道合并（微信通知 + 银行短信 = 1 笔）", b)

        # ── 3. 毫秒时间戳（[timestamp] 的真实取值）
        ms = 1762686000000  # 2026-11-09 19:00 左右
        hook3 = {"text": "支付宝 全家便利店 付款成功 6.50元",
                 "title": "支付宝", "pkg": "com.eg.android.AlipayGphone",
                 "from": "", "ts": ms}
        req(port, "POST", "/hook", hook3)
        rows = txns(port)
        b = []
        found = [t for t in rows if abs(float(t.get("amount", 0)) - 6.5) < 0.01]
        if not found:
            b.append("毫秒时间戳（如 1762686000000）的那条没入库 —— "
                     "SmsForwarder 的 [timestamp] 就是毫秒，不处理会全部失败")
        elif found[0].get("category") != "日用品":
            b.append(f"全家便利店应该是「日用品」，你的是 {found[0].get('category')!r}")
        step("毫秒时间戳（数值型 ts 要能识别）", b)

        # ── 4. 不是支付的通知，不能记成账
        before = len(txns(port))
        hook4 = {"text": "您的验证码是 123456，请勿泄露给他人。",
                 "title": "95555", "pkg": "com.android.mms",
                 "from": "95555", "ts": "2026-11-09 20:30:00"}
        code, _ = req(port, "POST", "/hook", hook4)
        after = len(txns(port))
        b = []
        if code != 200:
            b.append(f"非支付消息返回了 {code}，应该照常返回 200（忽略即可，别报错）")
        if after != before:
            b.append(f"验证码短信被记成了账（{before} → {after} 笔）")
        step("非支付消息（验证码短信不该入账）", b)

        # ── 5. 报文有问题时不能把服务搞崩
        code, _ = req(port, "POST", "/hook", {"text": ""})
        code2, _ = req(port, "GET", "/api/summary")
        b = []
        if code2 != 200:
            b.append(f"发过一条空文本之后，服务就不正常了（/api/summary 返回 {code2}）")
        step("健壮性（空文本不崩溃，服务继续可用）", b)

    finally:
        stop(proc)
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("\n  " + "-" * 56)
    if bad_total == 0:
        print("  第 8 关通过。现在可以去手机上填地址了。")
        print()
        return 0
    print(f"  有 {bad_total} 项没过。改完再跑一次 python3 check8.py。")
    print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
