"""Read a fresh Meta email from the user's existing Fake Mail chat."""
import asyncio
import json
import os
import re
import sys
from email.utils import getaddresses
from pathlib import Path

TRUSTED_SENDERS = {"security@account.meta.com", "notification@email.meta.com"}
HEADER = re.compile(r"^(from|to|subject):\s*(.*)$", re.IGNORECASE | re.MULTILINE)
CODE = re.compile(r"\b(\d{6})\b")


def parse_message(text, address):
    subject_match = re.search(r"^subject:\s*.*$", text or "", re.IGNORECASE | re.MULTILINE)
    if not subject_match:
        return None
    fields = {name.lower(): value.strip() for name, value in HEADER.findall(text[:subject_match.end()])}
    senders = {mail.lower() for _, mail in getaddresses([fields.get("from", "")])}
    recipients = {mail.lower() for _, mail in getaddresses([fields.get("to", "")])}
    if not senders.intersection(TRUSTED_SENDERS) or address.lower() not in recipients:
        return None
    # Search after the headers, not in dates, addresses or other metadata.
    subject = fields.get("subject", "")
    body = text[subject_match.end():]
    match = CODE.search(subject + "\n" + body)
    return match.group(1) if match else None


def select_otp(messages, address, after_ms):
    for msg in sorted(messages, key=lambda item: item.date, reverse=True):
        if msg.out or msg.date.timestamp() * 1000 <= after_ms:
            continue
        code = parse_message(msg.raw_text or "", address)
        if code:
            return {"code": code, "dateMs": int(msg.date.timestamp() * 1000)}
    return None


async def lookup(request):
    from telethon import TelegramClient

    api_id = int(os.environ["TELEGRAM_API_ID"])
    api_hash = os.environ["TELEGRAM_API_HASH"]
    directory = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "FakeMailLocalTest"
    session = directory / "telegram.session"
    if not session.is_file():
        raise RuntimeError("Telegram session missing. Sign in using the Fake Mail test app first.")
    client = TelegramClient(str(session), api_id, api_hash)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise RuntimeError("Telegram session is not signed in.")
        messages = await client.get_messages("fakemailbot", limit=100)
        return select_otp(messages, request["address"], float(request["afterMs"]))
    finally:
        await client.disconnect()


def main():
    try:
        request = json.load(sys.stdin)
        result = asyncio.run(lookup(request))
        print(json.dumps({"ok": True, "result": result}))
    except Exception as exc:
        # Avoid printing the API hash, Telegram session or message contents.
        print(json.dumps({"ok": False, "error": type(exc).__name__}))
        sys.exit(1)


if __name__ == "__main__":
    main()
