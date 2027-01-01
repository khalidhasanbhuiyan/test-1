import re

NEW_ADDRESS = re.compile(
    r"\byour\s+new\s+fake\s*mail\s+(?:id|address)\s+is\s*:?\s*"
    r"([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})",
    re.IGNORECASE,
)
OTP = re.compile(
    r"\b(?:otp|code|passcode|verification|verify)\b[^\d\n]{0,50}(\d{4,8})\b",
    re.IGNORECASE,
)


def new_address(text):
    # Ignore help text that merely lists example addresses.
    match = NEW_ADDRESS.search(text)
    return match.group(1) if match else None


def extract_otp(text, address):
    if not address or address.lower() not in text.lower():
        return None
    match = OTP.search(text)
    return match.group(1) if match else None
