import asyncio
import random

from parsing import new_address

DOMAINS = ("@telegmail.com", "@hi2.in")


def choose_domain(selection):
    if selection == "Random":
        return random.choice(DOMAINS)
    if selection not in DOMAINS:
        raise ValueError("Unknown domain")
    return selection


async def request_address(client, bot, domain, emit, sleep=asyncio.sleep):
    sent = await client.send_message(bot, "/generate")
    emit("log", f"Sent /generate. Waiting for the {domain} option...")
    selected = False
    for _ in range(30):
        await sleep(1)
        messages = await client.get_messages(bot, limit=20, min_id=sent.id)
        for msg in reversed(messages):
            if msg.out:
                continue
            address = new_address(msg.raw_text or "")
            if address and address.lower().endswith(domain.lower()):
                emit("address", address)
                emit("log", "Address received. Start listening before sending a test email.")
                return True
            if not selected:
                for row in msg.buttons or []:
                    for button in row:
                        if button.text.strip().lower() == domain.lower() and not getattr(button, "url", None):
                            await button.click()
                            selected = True
                            emit("log", f"Selected {domain}. Waiting for an address...")
                            break
                    if selected:
                        break
    emit("log", "No matching address received. Check the bot in Telegram; you can enter an address manually.")
    return False
