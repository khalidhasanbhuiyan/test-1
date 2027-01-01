"""Gmail consent and fresh OTP lookup for explicitly authorised accounts."""
import base64
import json
import re
from email.utils import getaddresses
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
SERVICE = "MuseLocalGmail"
SENDERS = {"security@account.meta.com", "notification@email.meta.com"}
EMAIL = re.compile(r"^[a-z0-9._%+-]+@gmail\.com$", re.I)
SIX_DIGITS = re.compile(r"\b\d{6}\b")


def normalise_email(value):
    email = str(value or "").strip().lower()
    if not EMAIL.fullmatch(email):
        raise ValueError("A Gmail address is required.")
    return email


def parse_gmail_list(value):
    parts = [part for part in re.split(r"[\s,;]+", str(value or "").strip()) if part]
    if not parts:
        raise ValueError("Enter at least one Gmail address.")
    if len(parts) > 1000:
        raise ValueError("Add at most 1000 Gmail addresses at a time.")
    try:
        return list(dict.fromkeys(normalise_email(part) for part in parts))
    except ValueError as exc:
        raise ValueError("Every entry must be a valid Gmail address. Nothing was added.") from exc


def validate_desktop_client(client_file):
    try:
        path = Path(client_file)
        if not path.is_file() or path.stat().st_size > 256 * 1024:
            raise ValueError()
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        client = data.get("installed") if isinstance(data, dict) else None
        if not isinstance(client, dict) or not all(isinstance(client.get(key), str) and client[key] for key in ("client_id", "client_secret")):
            raise ValueError()
    except (OSError, UnicodeError, ValueError, TypeError) as exc:
        raise ValueError("Select a valid Google OAuth Desktop app client JSON, not a web client or VPN file.") from exc


def _gmail_service(credentials):
    import google_auth_httplib2
    import httplib2
    from googleapiclient.discovery import build
    return build("gmail", "v1", http=google_auth_httplib2.AuthorizedHttp(credentials, http=httplib2.Http(timeout=15)), cache_discovery=False)


def connect_gmail(email, client_file, *, flow_factory=None, service_factory=None, keyring_module=None):
    email = normalise_email(email)
    validate_desktop_client(client_file)
    if flow_factory is None:
        from google_auth_oauthlib.flow import InstalledAppFlow
        flow_factory = InstalledAppFlow.from_client_secrets_file
    if keyring_module is None:
        import keyring as keyring_module
    flow = flow_factory(str(client_file), SCOPES, autogenerate_code_verifier=True)
    credentials = flow.run_local_server(host="127.0.0.1", port=0, open_browser=True,
                                        authorization_prompt_message=None,
                                        success_message="You may return to the app.",
                                        access_type="offline", prompt="consent", login_hint=email, timeout_seconds=180)
    profile = (service_factory or _gmail_service)(credentials).users().getProfile(userId="me").execute()
    actual = str(profile.get("emailAddress") or "").strip().lower()
    if actual != email:
        raise ValueError("Google authorised a different Gmail address.")
    if not credentials.refresh_token:
        raise ValueError("Google did not return a refresh token. Reconnect and grant consent.")
    keyring_module.set_password(SERVICE, email, credentials.to_json())
    return email


def load_credentials(email, *, keyring_module=None):
    email = normalise_email(email)
    if keyring_module is None:
        import keyring as keyring_module
    raw = keyring_module.get_password(SERVICE, email)
    if not raw:
        raise ValueError("This Gmail is not connected.")
    from google.oauth2.credentials import Credentials
    creds = Credentials.from_authorized_user_info(json.loads(raw), SCOPES)
    if not creds.valid:
        if not creds.refresh_token:
            raise ValueError("Gmail authorisation has expired. Reconnect it.")
        from google.auth.transport.requests import Request
        request = Request()
        def timed_request(url, method="GET", body=None, headers=None, **kwargs):
            kwargs.setdefault("timeout", 15)
            return request(url, method=method, body=body, headers=headers, **kwargs)
        creds.refresh(timed_request)
        keyring_module.set_password(SERVICE, email, creds.to_json())
    return creds


def verify_gmail(email, *, service=None):
    email = normalise_email(email)
    client = service or _gmail_service(load_credentials(email))
    profile = client.users().getProfile(userId="me").execute()
    if str(profile.get("emailAddress") or "").strip().lower() != email:
        raise ValueError("Google authorised a different Gmail address.")
    return email


def _body(payload):
    parts = []
    def walk(item):
        if item.get("mimeType", "").lower() == "text/plain":
            data = (item.get("body") or {}).get("data") or ""
            if data:
                try:
                    parts.append(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace"))
                except (ValueError, TypeError):
                    pass
        for child in item.get("parts") or []:
            walk(child)
    walk(payload or {})
    return "\n".join(parts)


def extract_otp(message, email, after_ms):
    payload = message.get("payload") or {}
    headers = {str(h.get("name", "")).lower(): str(h.get("value", "")) for h in payload.get("headers") or []}
    senders = {address.lower() for _, address in getaddresses([headers.get("from", "")])}
    recipients = {address.lower() for _, address in getaddresses([headers.get("to", "")])}
    try:
        received_ms = int(message.get("internalDate") or 0)
    except (TypeError, ValueError):
        return None
    if not senders.intersection(SENDERS) or normalise_email(email) not in recipients or received_ms <= after_ms:
        return None
    candidates = set(SIX_DIGITS.findall(headers.get("subject", "") + "\n" + _body(payload)))
    return next(iter(candidates)) if len(candidates) == 1 else None


def find_gmail_otp(email, after_ms, *, service=None):
    email = normalise_email(email)
    client = service or _gmail_service(load_credentials(email))
    response = client.users().messages().list(userId="me", q="to:" + email + " newer_than:1d", maxResults=5).execute()
    candidates = []
    for item in response.get("messages") or []:
        message = client.users().messages().get(userId="me", id=item["id"], format="full").execute()
        code = extract_otp(message, email, after_ms)
        if code:
            candidates.append((int(message["internalDate"]), code))
    return max(candidates)[1] if candidates else None
