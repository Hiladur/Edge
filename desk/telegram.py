"""Sender: DRY_RUN=1 (default) prints cards to the console; otherwise posts to the Telegram forum topic with a
📋 Copy CA button. Chat and topic ids come only from the environment."""
import json, os, urllib.request

TOPIC_ENV = {"top_plays": "TG_TOPIC_BUY_NOW", "ab_alerts": "TG_TOPIC_WAITING", "new_launches": "TG_TOPIC_NEW_LAUNCHES",
             "followups": "TG_TOPIC_EXITS", "reports": "TG_TOPIC_REPORTS"}


def dry_run():
    return os.environ.get("DRY_RUN", "1") != "0"


def send(topic_key, text, ca=None):
    if dry_run():
        print("─" * 72)
        print("[DRY_RUN → %s]" % topic_key)
        print(text)
        return {"ok": True, "dry_run": True}
    token, chat = os.environ.get("TG_ALERT_BOT_TOKEN"), os.environ.get("TG_GROUP_CHAT_ID")
    if not token or not chat:
        raise SystemExit("Set TG_ALERT_BOT_TOKEN and TG_GROUP_CHAT_ID (or DRY_RUN=1)")
    body = {"chat_id": chat, "text": text, "parse_mode": "Markdown", "disable_web_page_preview": True}
    tid = os.environ.get(TOPIC_ENV.get(topic_key, ""), "")
    if tid:
        body["message_thread_id"] = int(tid)
    if ca:
        body["reply_markup"] = {"inline_keyboard": [[{"text": "📋 Copy CA", "copy_text": {"text": ca}}]]}
    req = urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % token, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())
