# Merged Telegram bot script
# - /start, /proof, /buy, /paid
# - logs message IDs to data/messages.json
# - stores blocked users in data/blocked.json
# - admin: /unblock, /status
# Note: place assets in 'assets/' and set BOT_TOKEN and ADMIN_ID env vars before running.

import os
import json
from pathlib import Path

DATA_DIR = Path("data")
ASSETS_DIR = Path("assets")
DATA_DIR.mkdir(exist_ok=True)
ASSETS_DIR.mkdir(exist_ok=True)

BLOCKED_FILE = DATA_DIR / "blocked.json"
MSG_STORE_FILE = DATA_DIR / "messages.json"

def load_json(path: Path):
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_json(path: Path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

_blocked_store = set(load_json(BLOCKED_FILE).get("blocked", []))
_msg_store = load_json(MSG_STORE_FILE)  # {chat_id: {"bot": [...], "user":[...] } }

def is_blocked(user_id: int) -> bool:
    return str(user_id) in _blocked_store

def add_blocked(user_id: int):
    _blocked_store.add(str(user_id))
    save_json(BLOCKED_FILE, {"blocked": list(_blocked_store)})

def log_message_id(chat_id: int, message_id: int, role: str):
    cid = str(chat_id)
    if cid not in _msg_store:
        _msg_store[cid] = {"bot": [], "user": []}
    _msg_store[cid].setdefault(role, []).append(int(message_id))
    save_json(MSG_STORE_FILE, _msg_store)

# Runtime code (imports are deferred so this file can be syntax-checked without the telegram package)
def runtime():
    import logging
    from pathlib import Path
    from telegram import Update, InputFile
    from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

    BOT_TOKEN = os.environ.get("BOT_TOKEN") or "YOUR_BOT_TOKEN_HERE"
    ADMIN_ID = int(os.environ.get("ADMIN_ID") or 0)

    PROOF_FILES = ["proof1.jpg", "proof2.jpg"]
    QR_FILE = "qr.png"

    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)

    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if is_blocked(user.id):
            return
        txt = (
            "👋 *Trusted Predictions Bot*\n\n"
            "I will show proof before asking for payment. Use /proof to see results.\n\n"
            "When ready, use /buy to get payment details."
        )
        sent = await update.message.reply_text(txt, parse_mode="Markdown")
        log_message_id(update.effective_chat.id, sent.message_id, "bot")

    async def proof(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if is_blocked(update.effective_user.id):
            return
        await update.message.reply_text("📊 Here are our proof images (if available):")
        for fname in PROOF_FILES:
            path = Path("assets") / fname
            if path.exists():
                sent = await update.message.reply_photo(photo=InputFile(str(path)), caption=f"Proof: {fname}")
                log_message_id(update.effective_chat.id, sent.message_id, "bot")
            else:
                sent = await update.message.reply_text(f"⚠️ Missing proof file: {path}. Place it in assets/ and restart bot.")
                log_message_id(update.effective_chat.id, sent.message_id, "bot")

    async def buy(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if is_blocked(update.effective_user.id):
            return
        txt = (
            "💳 *Payment options*\n\n"
            "PayPal: `paypal.me/yourid`\n"
            "UPI ID: `yourupi@bank`\n"
            "Or scan QR below."
        )
        sent = await update.message.reply_text(txt, parse_mode="Markdown")
        log_message_id(update.effective_chat.id, sent.message_id, "bot")
        qrpath = Path("assets") / QR_FILE
        if qrpath.exists():
            sent2 = await update.message.reply_photo(photo=InputFile(str(qrpath)), caption="Scan to Pay")
            log_message_id(update.effective_chat.id, sent2.message_id, "bot")
        else:
            sent3 = await update.message.reply_text(f"⚠️ Missing QR file: {qrpath}")
            log_message_id(update.effective_chat.id, sent3.message_id, "bot")
        sent4 = await update.message.reply_text("After payment, type /paid (we'll verify and then proceed).")
        log_message_id(update.effective_chat.id, sent4.message_id, "bot")

    async def paid(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        cid = str(update.effective_chat.id)
        if is_blocked(user.id):
            return
        proc = await update.message.reply_text("Processing payment confirmation... Deleting chat and blocking now.")
        log_message_id(update.effective_chat.id, proc.message_id, "bot")

        store = _msg_store.get(cid, {"bot": [], "user": []})
        for mid in store.get("bot", []):
            try:
                await context.bot.delete_message(chat_id=int(cid), message_id=int(mid))
            except Exception as e:
                logger = logging.getLogger(__name__)
                logger.debug("Could not delete bot message %s in chat %s: %s", mid, cid, e)

        for mid in store.get("user", []):
            try:
                await context.bot.delete_message(chat_id=int(cid), message_id=int(mid))
            except Exception:
                pass

        try:
            await context.bot.delete_message(chat_id=int(cid), message_id=update.message.message_id)
        except Exception:
            pass

        add_blocked(user.id)
        if cid in _msg_store:
            del _msg_store[cid]
            save_json(MSG_STORE_FILE, _msg_store)

        if ADMIN_ID:
            try:
                await context.bot.send_message(chat_id=ADMIN_ID, text=f"User {user.id} blocked and chat cleaned (chat {cid}).")
            except Exception:
                pass

    async def unblock(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id != ADMIN_ID:
            return
        args = context.args
        if not args:
            await update.message.reply_text("Usage: /unblock <user_id>")
            return
        target = args[0]
        if target in _blocked_store:
            _blocked_store.remove(target)
            save_json(BLOCKED_FILE, {"blocked": list(_blocked_store)})
            await update.message.reply_text(f"Unblocked {target}")
        else:
            await update.message.reply_text("User not in blocked list.")

    async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id != ADMIN_ID:
            return
        await update.message.reply_text(f"Blocked users: {list(_blocked_store)}\nStored chats: {list(_msg_store.keys())}")

    async def capture_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if user is None:
            return
        if is_blocked(user.id):
            try:
                await context.bot.delete_message(chat_id=update.effective_chat.id, message_id=update.message.message_id)
            except Exception:
                pass
            return
        log_message_id(update.effective_chat.id, update.message.message_id, "user")

    def main():
        app = Application.builder().token(BOT_TOKEN).build()
        app.add_handler(CommandHandler("start", start))
        app.add_handler(CommandHandler("proof", proof))
        app.add_handler(CommandHandler("buy", buy))
        app.add_handler(CommandHandler("paid", paid))
        app.add_handler(CommandHandler("unblock", unblock))
        app.add_handler(CommandHandler("status", status))
        app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, capture_messages))
        print("Bot started (run_polling)...")
        app.run_polling()

    main()

# Run runtime when executed as script
if __name__ == "__main__":
    runtime()

# End of file