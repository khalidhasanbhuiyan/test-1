"""One cancellable Gmail authorisation, run in a dedicated local process."""
import json
import sys

from gmail_access import connect_gmail, load_credentials, normalise_email


def run_one(request, *, load=load_credentials, connect=connect_gmail):
    email = normalise_email(request.get("email"))
    if request.get("skip_connected"):
        try:
            load(email)
            return {"status": "already_connected"}
        except Exception:
            pass
    connect(email, request.get("client_file") or "")
    return {"status": "connected"}


def main():
    try:
        result = run_one(json.load(sys.stdin))
    except Exception as exc:
        result = {"status": "error", "error": type(exc).__name__}
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
