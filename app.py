#!/usr/bin/env python3
"""Enzonic 自动保活 — CloakBrowser + 住宅落地代理（代理失败 WARP 兜底）。

登录 panel.enzonic.com，进服务器页：休眠中则点「启动」等上线，
在线则点「保持唤醒」。TG 纯文字通知，失败退出码非零报红。

邮箱 OTP：新会话登录可能要求邮箱验证码。两种应对（可叠加）：
1. 持久化 profile（PROFILE_DIR，Actions 里用 cache 保存），
   首次人工登录后 cookie 复用，后续免 OTP；
2. 配置 IMAP_* 后，脚本自动从邮箱读最新验证码填入。
"""

import imaplib
import logging
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from email import message_from_bytes
from email.header import decode_header

import requests
from cloakbrowser import launch_persistent_context

PROXY_SERVER = os.environ.get("PROXY_SERVER", "").strip()
REQUEST_PROXIES = (
    {"http": PROXY_SERVER, "https": PROXY_SERVER} if PROXY_SERVER else None
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
logger = logging.getLogger("enzonic_keepalive")

BASE_URL = "https://panel.enzonic.com"
SERVER_ID = os.environ.get("SERVER_ID", "").strip() or "79149971"
EMAIL = os.environ.get("EMAIL", "").strip()
PASSWORD = os.environ.get("PASSWORD", "").strip()
TG_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
TG_CHAT = os.environ.get("TG_CHAT_ID", "").strip()
PROFILE_DIR = os.environ.get("PROFILE_DIR", ".profile").strip()
IMAP_HOST = os.environ.get("IMAP_HOST", "").strip()
IMAP_USER = os.environ.get("IMAP_USER", "").strip()
IMAP_PASS = os.environ.get("IMAP_PASS", "").strip()
API_KEY = os.environ.get("ENZONIC_API_KEY", "").strip()


def log(msg, level="INFO"):
    logger.info(f"{ {'INFO': '[INFO]', 'WARN': '[WARN]', 'ERROR': '[ERROR]'}.get(level, '[INFO]') } {msg}")


def mask_email(email):
    if "@" not in email:
        return email[:1] + "***"
    local, domain = email.split("@", 1)
    return f"{local[:1]}***@{domain[0]}***.{domain.split('.')[-1]}"


def mask_ip(ip):
    return re.sub(r"(\d+\.\d+)\..*", r"\1.*.*", ip.strip())


def now_cst():
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")


def send_tg(text):
    if not TG_TOKEN or not TG_CHAT:
        return
    try:
        r = requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                          data={"chat_id": TG_CHAT, "text": text}, timeout=30)
        r.raise_for_status()
        log("Telegram 通知发送成功")
    except Exception as e:
        log(f"Telegram 通知异常: {e}", "ERROR")


def notify(status, extra=""):
    lines = [f"👤 登录账户: {mask_email(EMAIL)}", f"🖥️ 服务器: {SERVER_ID}"]
    if extra:
        lines.append(extra)
    send_tg(f"🖥️ Enzonic 保活通知\n\n{status}\n" + "\n".join(lines) + f"\n⏱️ 时间: {now_cst()}")


def restart_warp():
    log("正在重启 WARP 以更换 IP...")
    try:
        subprocess.run(["sudo", "warp-cli", "--accept-tos", "disconnect"], check=False, timeout=30, capture_output=True)
        time.sleep(3)
        try:
            subprocess.run(["sudo", "warp-cli", "--accept-tos", "registration", "delete"], check=True, timeout=30, capture_output=True)
        except subprocess.CalledProcessError:
            pass
        subprocess.run(["sudo", "warp-cli", "--accept-tos", "registration", "new"], check=True, timeout=30, capture_output=True)
        time.sleep(3)
        subprocess.run(["sudo", "warp-cli", "--accept-tos", "connect"], check=True, timeout=30, capture_output=True)
        time.sleep(10)
        log("WARP 重连完成")
        return True
    except Exception as e:
        log(f"WARP 重连失败: {e}", "ERROR")
        return False


_ROTATE_INDEX = 0


def _controller_json(method, path, body=None):
    resp = requests.request(method, f"http://127.0.0.1:9090{path}", json=body, timeout=15)
    resp.raise_for_status()
    return resp.json() if resp.content else {}


def rotate_proxy():
    """换落地 IP：切到另一个住宅节点（同 Auto-Renew-Bothosting）。"""
    if not PROXY_SERVER:
        return restart_warp()
    log("正在轮换代理出口（换落地节点）...")
    try:
        old_ip = requests.get("https://api.ipify.org", proxies=REQUEST_PROXIES, timeout=15).text.strip()
        log(f"当前出口 IP: {mask_ip(old_ip)}")
    except Exception:
        old_ip = ""
    try:
        from urllib.parse import quote
        auto = _controller_json("GET", f"/proxies/{quote('🏠 住宅自动')}")
        landing = _controller_json("GET", f"/proxies/{quote('🏠 落地选择')}")
        nodes = auto.get("all") or []
        if len(nodes) < 2:
            raise RuntimeError("住宅节点不足 2 个")
        current = landing.get("now")
        if current == "🏠 住宅自动":
            current = auto.get("now")
        global _ROTATE_INDEX
        chosen = current
        for _ in range(len(nodes)):
            _ROTATE_INDEX = (_ROTATE_INDEX + 1) % len(nodes)
            if nodes[_ROTATE_INDEX] != current:
                chosen = nodes[_ROTATE_INDEX]
                break
        _controller_json("PUT", f"/proxies/{quote('🏠 落地选择')}", {"name": chosen})
        log("落地节点已切换")
    except Exception as e:
        log(f"切换落地节点失败: {e}", "WARN")
    for _ in range(10):
        time.sleep(3)
        try:
            new_ip = requests.get("https://api.ipify.org", proxies=REQUEST_PROXIES, timeout=15).text.strip()
        except Exception:
            continue
        if new_ip and new_ip != old_ip:
            log(f"代理轮换完成，新出口 IP: {mask_ip(new_ip)}")
            return True
    log("代理轮换后出口 IP 未确认变化，继续尝试", "WARN")
    return True


def safe_goto(page, url, timeout=45000):
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    except Exception as e:
        log(f"goto 超时/异常: {str(e)[:100]}", "WARN")


def page_text(page):
    try:
        return page.evaluate("() => document.body ? document.body.innerText : ''") or ""
    except Exception:
        return ""


def fetch_otp_from_imap(since_ts, timeout_s=120):
    """从 IMAP 邮箱读 Enzonic 最新验证码（6 位数字）。"""
    if not (IMAP_HOST and IMAP_USER and IMAP_PASS):
        return ""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with imaplib.IMAP4_SSL(IMAP_HOST) as box:
                box.login(IMAP_USER, IMAP_PASS)
                box.select("INBOX")
                _, data = box.search(None, '(FROM "enzonic")')
                ids = data[0].split()[-5:]
                for mid in reversed(ids):
                    _, raw = box.fetch(mid, "(RFC822)")
                    msg = message_from_bytes(raw[0][1])
                    date = msg.get("Date", "")
                    body = ""
                    if msg.is_multipart():
                        for part in msg.walk():
                            if part.get_content_type() == "text/plain":
                                body += part.get_payload(decode=True).decode("utf-8", "ignore")
                    else:
                        body = msg.get_payload(decode=True).decode("utf-8", "ignore")
                    m = re.search(r"\b(\d{6})\b", body)
                    if m:
                        log(f"已从邮箱读到验证码（邮件日期 {date}）")
                        return m.group(1)
        except Exception as e:
            log(f"IMAP 读码异常: {e}", "WARN")
        time.sleep(10)
    return ""


def login(page) -> bool:
    target = f"{BASE_URL}/s/{SERVER_ID}"
    safe_goto(page, target)
    # SPA 跳转慢:等到登录表单或服务器页标志出现再判断,避免误判已登录
    for _ in range(15):
        time.sleep(2)
        if "/sign-in" in page.url or page.locator('input[type="email"]').count() > 0:
            break
        text = page_text(page)
        if any(k in text for k in ("保持唤醒", "休眠", "启动", "Silver Voyager")):
            log("已是登录状态（profile cookie 复用）")
            return True
    else:
        log(f"页面状态未知（URL: {page.url}），按未登录处理", "WARN")
    # 登录页初始只有通行密钥 / API 密钥两种方式
    if API_KEY:
        api_btn = page.locator('button:has-text("API")')
        if api_btn.count() > 0:
            log("使用 API 密钥登录")
            api_btn.first.click()
            time.sleep(3)
            key_input = page.locator(
                'input[type="password"], input[type="text"], input[placeholder*="密钥"], input[placeholder*="key" i]'
            )
            if key_input.count() > 0:
                key_input.first.fill(API_KEY)
                time.sleep(1)
                page.click('button[type="submit"]')
                time.sleep(6)
                safe_goto(page, target)
                time.sleep(4)
                ok = f"/s/{SERVER_ID}" in page.url and "/sign-in" not in page.url and "/auth/" not in page.url
                log(f"API 密钥登录{'成功' if ok else '失败'}，当前URL: {page.url}")
                return ok
            log("API 密钥输入框未出现，退回邮箱登录", "WARN")
    log("需要登录，填写邮箱密码")
    try:
        page.wait_for_selector('input[type="email"]', timeout=30000)
    except Exception:
        log("邮箱输入框未出现", "ERROR")
        log(f"页面URL: {page.url}，可见文字: {page_text(page)[:300]!r}", "WARN")
        return False
    page.fill('input[type="email"]', EMAIL)
    time.sleep(1)
    page.fill('input[type="password"]', PASSWORD)
    time.sleep(1)
    submit_ts = time.time()
    page.click('button[type="submit"]')
    log("已提交登录")
    time.sleep(6)
    # 邮箱 OTP 步骤（若出现）
    otp_input = page.locator(
        'input[autocomplete="one-time-code"], input[name*="code" i], input[placeholder*="验证码"], input[placeholder*="code" i]'
    )
    if otp_input.count() > 0 and "/sign-in" in page.url:
        log("出现邮箱验证码步骤")
        code = fetch_otp_from_imap(submit_ts)
        if not code:
            log("未配置 IMAP 或读码失败，无法完成 OTP", "ERROR")
            return False
        otp_input.first.fill(code)
        time.sleep(1)
        page.click('button[type="submit"]')
        time.sleep(6)
    safe_goto(page, target)
    time.sleep(4)
    ok = f"/s/{SERVER_ID}" in page.url and "/sign-in" not in page.url
    log(f"登录{'成功' if ok else '失败'}，当前URL: {page.url}")
    return ok


def keepalive_once(page):
    """Return (ok, status, extra)."""
    if not login(page):
        return False, "❌ 登录失败", "可能需要邮箱 OTP（配置 IMAP 或更新 profile）"
    time.sleep(3)
    text = page_text(page)

    start_btn = page.locator('button:has-text("启动")')
    if "休眠" in text and start_btn.count() > 0:
        log("服务器休眠中，点击启动")
        start_btn.first.click()
        for _ in range(24):  # 最多等 2 分钟上线
            time.sleep(5)
            text = page_text(page)
            if "休眠中" not in text and page.locator('button:has-text("保持唤醒")').count() > 0:
                break
        else:
            return False, "⚠️ 启动后未确认上线", "请登录面板检查"
        log("服务器已上线")

    awake_btn = page.locator('button:has-text("保持唤醒"), button:has-text("Keep online"), button:has-text("Keep awake")')
    if awake_btn.count() > 0:
        awake_btn.first.click()
        log("已点击保持唤醒")
        time.sleep(5)
        return True, "✅ 保活成功", "已点击保持唤醒"
    text = page_text(page)
    if "休眠" not in text and any(k in text for k in ("保持唤醒", "Silver Voyager", "在线", "运行")):
        return True, "✅ 服务器在线", "未找到保持唤醒按钮（可能已生效）"
    return False, "⚠️ 状态未知", "未找到保持唤醒/启动按钮，请手动检查"


def api_wake() -> bool:
    """面板 API 保活:查状态,离线则 power start;wake 端点仅 Minecraft。"""
    if not API_KEY:
        return False
    headers = {"Authorization": f"Bearer {API_KEY}", "Accept": "application/json"}
    try:
        r = requests.get(
            f"{BASE_URL}/api/client/servers/{SERVER_ID}/resources",
            headers=headers, proxies=REQUEST_PROXIES, timeout=60,
        )
        log(f"API resources 响应 {r.status_code}: {r.text[:200]}")
        if r.status_code == 200:
            state = r.json().get("attributes", {}).get("current_state", "")
            if state in ("running", "starting"):
                log(f"服务器状态 {state}，API 保活完成")
                return True
        r = requests.post(
            f"{BASE_URL}/api/client/servers/{SERVER_ID}/power",
            headers=headers, json={"signal": "start"},
            proxies=REQUEST_PROXIES, timeout=60,
        )
        log(f"API power start 响应 {r.status_code}: {r.text[:200]}")
        return r.status_code in (200, 201, 202, 204)
    except Exception as e:
        log(f"API 兜底异常: {e}", "ERROR")
        return False


def process_account() -> bool:
    for attempt in range(1, 4):
        if attempt > 1:
            log(f"第 {attempt}/3 次尝试（换 IP）...", "WARN")
            rotate_proxy()
            time.sleep(5)
        kwargs = dict(headless=False, humanize=True, geoip=True, locale="zh-CN")
        if PROXY_SERVER:
            kwargs["proxy"] = PROXY_SERVER
        try:
            context = launch_persistent_context(PROFILE_DIR, **kwargs)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                ok, status, extra = keepalive_once(page)
            finally:
                context.close()
            if ok:
                notify(status, extra=extra)
                return True
            if attempt == 3:
                if api_wake():
                    notify("✅ 保活成功（API 兜底）", extra="浏览器流程失败，已通过 API 唤醒")
                    return True
                notify(status, extra=extra)
                return False
            log(f"本次未成功（{status}），换 IP 重试", "WARN")
        except Exception as e:
            log(f"处理异常: {e}", "ERROR")
            if attempt == 3:
                notify("❌ 保活失败", extra=str(e)[:150])
    return False


def main():
    if not API_KEY and not (EMAIL and PASSWORD):
        log("未配置 ENZONIC_API_KEY 或 EMAIL/PASSWORD，脚本终止", "ERROR")
        sys.exit(1)
    ok = process_account()
    log(f"🏁 脚本执行完毕: {'成功' if ok else '失败'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
