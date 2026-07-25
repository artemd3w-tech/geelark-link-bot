import base64
import hashlib
import hmac
import html
import os
from urllib.parse import urlparse

import requests
from flask import Flask, abort, jsonify, request


app = Flask(__name__)
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
ADMIN_IDS = {
    value.strip()
    for value in os.getenv("ADMIN_TELEGRAM_ID", "8352858435").split(",")
    if value.strip()
}
LINK_SECRET = os.getenv("LINK_SECRET", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")

CSS = """
:root{color-scheme:dark;font-family:Inter,ui-sans-serif,system-ui;background:#080b12;color:#f7f9fc}
*{box-sizing:border-box}body{min-height:100vh;margin:0;display:grid;place-items:center;padding:24px;background:radial-gradient(circle at 50% 0%,rgba(92,255,183,.18),transparent 38%),#080b12}
.card{width:min(100%,480px);padding:44px 32px;text-align:center;border:1px solid rgba(255,255,255,.1);border-radius:28px;background:rgba(17,22,34,.92);box-shadow:0 28px 80px rgba(0,0,0,.4)}
.logo,.dot{display:grid;place-items:center;width:58px;height:58px;margin:0 auto 24px;border-radius:18px;background:#61f6b1;color:#07110c;font-size:28px;font-weight:900;box-shadow:0 0 36px rgba(97,246,177,.3)}.dot{width:20px;height:20px;border-radius:50%}
.eye{margin:0 0 12px;color:#61f6b1;font-size:12px;font-weight:800;letter-spacing:.16em}h1{margin:0;font-size:clamp(28px,8vw,42px);line-height:1.08;letter-spacing:-.04em}.muted{margin:18px auto 0;color:#aab3c5;font-size:16px;line-height:1.6}
.btn{display:block;margin-top:30px;padding:17px 24px;border-radius:15px;background:#61f6b1;color:#07110c;font-weight:850;text-decoration:none}.btn:hover{background:#8cffc8}.dest{margin:18px 0 0;color:#788399;font-size:13px;overflow-wrap:anywhere}.dest strong{color:#b8c1d2}.error{color:#ff9c9c}
"""


def page(content: str, title: str = "GeeLark Connect") -> str:
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex,nofollow">'
        f"<title>{title}</title><style>{CSS}</style></head><body>{content}</body></html>"
    )


def valid_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
        return (
            parsed.scheme == "https"
            and bool(parsed.netloc)
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        return False


def encode_link(target: str) -> tuple[str, str]:
    data = base64.urlsafe_b64encode(target.encode()).decode().rstrip("=")
    digest = hmac.new(LINK_SECRET.encode(), data.encode(), hashlib.sha256).digest()
    signature = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return data, signature


def decode_link(data: str, signature: str) -> str:
    expected = hmac.new(LINK_SECRET.encode(), data.encode(), hashlib.sha256).digest()
    supplied = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    if not hmac.compare_digest(expected, supplied):
        raise ValueError("invalid signature")
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode()


def telegram(method: str, payload: dict):
    response = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
        json=payload,
        timeout=20,
    )
    response.raise_for_status()
    return response.json()


def shorten_url(long_url: str) -> str:
    try:
        response = requests.post(
            "https://is.gd/create.php",
            data={"format": "simple", "url": long_url},
            headers={"User-Agent": "GeeLark-Link-Bot/1.0"},
            timeout=15,
        )
        response.raise_for_status()
        short_url = response.text.strip()
        if short_url.startswith("https://is.gd/"):
            return short_url
    except requests.RequestException:
        pass
    return long_url


@app.get("/")
def home():
    return page(
        '<main class="card"><div class="logo">G</div>'
        '<p class="eye">GEELARK CONNECT</p>'
        "<h1>Быстрый переход к облачному телефону</h1>"
        '<p class="muted">Отправьте ссылку Telegram-боту и получите '
        "готовую страницу подключения.</p></main>"
    )


@app.get("/health")
def health():
    return jsonify(ok=True)


@app.get("/open")
def open_link():
    try:
        target = decode_link(request.args.get("d", ""), request.args.get("s", ""))
    except (ValueError, UnicodeDecodeError):
        return page(
            '<main class="card"><p class="eye error">ССЫЛКА НЕДОСТУПНА</p>'
            "<h1>Запросите новую ссылку</h1>"
            '<p class="muted">Адрес повреждён или не прошёл проверку.</p></main>'
        ), 404
    if not valid_url(target):
        abort(404)
    host = html.escape(urlparse(target).hostname or "")
    safe_target = html.escape(target, quote=True)
    return page(
        '<main class="card"><div class="dot"></div>'
        '<p class="eye">ССЫЛКА ГОТОВА</p>'
        "<h1>Подключение к облачному телефону</h1>"
        '<p class="muted">После нажатия откроется внешний сервис.</p>'
        f'<a class="btn" href="{safe_target}" rel="noopener noreferrer">Подключиться</a>'
        f'<p class="dest">Адрес назначения: <strong>{host}</strong></p></main>'
    )


@app.post("/telegram/<secret>")
def webhook(secret: str):
    if not WEBHOOK_SECRET or not hmac.compare_digest(secret, WEBHOOK_SECRET):
        abort(404)
    update = request.get_json(silent=True) or {}
    message = update.get("message") or {}
    chat_id = (message.get("chat") or {}).get("id")
    sender_id = (message.get("from") or {}).get("id")
    text = (message.get("text") or "").strip()
    parse_mode = None
    if not chat_id:
        return jsonify(ok=True)
    if str(sender_id) not in ADMIN_IDS:
        reply = "У этого бота закрытый доступ."
    elif text in {"/start", "/help"}:
        reply = "Пришли HTTPS-ссылку GeeLark. Я создам страницу с кнопкой перехода."
    elif not valid_url(text):
        reply = "Нужна корректная ссылка, начинающаяся с https://"
    else:
        data, signature = encode_link(text)
        origin = request.url_root.rstrip("/")
        page_url = f"{origin}/open?d={data}&s={signature}"
        short_url = shorten_url(page_url)
        if short_url == page_url:
            safe_page_url = html.escape(page_url, quote=True)
            reply = f'Готово:\n<a href="{safe_page_url}">Открыть сайт</a>'
            parse_mode = "HTML"
        else:
            reply = f"Готово:\n{short_url}"
    payload = {
        "chat_id": chat_id,
        "text": reply,
        "disable_web_page_preview": True,
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode
    telegram("sendMessage", payload)
    return jsonify(ok=True)


@app.get("/setup/<secret>")
def setup_webhook(secret: str):
    if not WEBHOOK_SECRET or not hmac.compare_digest(secret, WEBHOOK_SECRET):
        abort(404)
    if not BOT_TOKEN:
        return jsonify(ok=False, error="Bot token is missing"), 503
    origin = request.url_root.rstrip("/")
    result = telegram(
        "setWebhook",
        {
            "url": f"{origin}/telegram/{WEBHOOK_SECRET}",
            "drop_pending_updates": True,
        },
    )
    return jsonify(result)
