"""Crash-aware local record of explicitly confirmed redemption outcomes."""
import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

CODE = re.compile(r"^[A-Z0-9]{6}$")


class RedeemStore:
    def __init__(self, file):
        self.file = Path(file)
        self.lock = threading.RLock()
        if self.file.exists():
            self.state = json.loads(self.file.read_text(encoding="utf-8"))
            if not isinstance(self.state, dict) or self.state.get("version") != 1 or not isinstance(self.state.get("codes"), list) or not isinstance(self.state.get("accounts"), list) or "pending" not in self.state:
                raise ValueError("Unsupported or damaged redeem history.")
            codes = set()
            for row in self.state["codes"]:
                if not isinstance(row, dict) or not isinstance(row.get("code"), str) or not CODE.fullmatch(row["code"]) or row["code"] in codes:
                    raise ValueError("Damaged redeem code list.")
                limit, baseline, confirmed = row.get("limit"), row.get("baseline"), row.get("confirmed")
                if not isinstance(limit, int) or limit < 1 or not isinstance(confirmed, int) or confirmed < 0 or (baseline is not None and (not isinstance(baseline, int) or baseline < 0)) or (baseline or 0) + confirmed > limit or row.get("status") not in ("available", "full"):
                    raise ValueError("Damaged redeem counts.")
                codes.add(row["code"])
            if any(not isinstance(row, dict) or not isinstance(row.get("account"), str) or row.get("code") not in codes for row in self.state["accounts"]):
                raise ValueError("Damaged redeem account history.")
            pending = self.state.get("pending")
            if pending is not None and (not isinstance(pending, dict) or not isinstance(pending.get("account"), str) or pending.get("code") not in codes):
                raise ValueError("Damaged pending redemption.")
        else:
            self.state = {"version": 1, "codes": [], "accounts": [], "pending": None}

    def save(self, state=None):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(self.state if state is None else state, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, self.file)

    def commit(self, state):
        self.save(state)
        self.state = state

    def add(self, code, limit=3, used=None):
        code = str(code or "").strip().upper()
        if not CODE.fullmatch(code) or not isinstance(limit, int) or limit < 1:
            raise ValueError("Enter a six-character code and a positive limit.")
        if used is not None and (not isinstance(used, int) or used < 0 or used > limit):
            raise ValueError("Invalid previously used count.")
        with self.lock:
            if any(row["code"] == code for row in self.state["codes"]):
                raise ValueError("Code is already in the list.")
            state = self.rows()
            state["codes"].append({"code": code, "limit": limit, "baseline": used,
                                   "confirmed": 0, "status": "full" if used == limit else "available"})
            self.commit(state)

    def add_many(self, text, limit=3):
        codes = list(dict.fromkeys(part.upper() for part in re.split(r"[\s,;]+", str(text or "").strip()) if part))
        if not codes or any(not CODE.fullmatch(code) for code in codes):
            raise ValueError("Enter six-character codes separated by spaces or commas.")
        if not isinstance(limit, int) or limit < 1:
            raise ValueError("Invalid code limit.")
        with self.lock:
            existing = {row["code"] for row in self.state["codes"]}
            added = [code for code in codes if code not in existing]
            state = self.rows()
            for code in added:
                state["codes"].append({"code": code, "limit": limit, "baseline": None,
                                       "confirmed": 0, "status": "available"})
            if added:
                self.commit(state)
            return len(added)

    def rows(self):
        with self.lock:
            return json.loads(json.dumps(self.state))

    def reserve(self, account):
        account = str(account or "").strip().lower()
        if not account:
            raise ValueError("Account is required.")
        with self.lock:
            if self.state["pending"]:
                return {"status": "needs_review"}
            if any(row["account"] == account for row in self.state["accounts"]):
                return {"status": "already_processed"}
            for row in self.state["codes"]:
                known_used = row["baseline"] or 0
                if row["status"] == "available" and known_used + row["confirmed"] < row["limit"]:
                    state = self.rows()
                    state["pending"] = {"account": account, "code": row["code"]}
                    self.commit(state)
                    return {"status": "ready", "code": row["code"]}
            return {"status": "no_codes"}

    def resolve(self, code, outcome):
        with self.lock:
            pending = self.state["pending"]
            if not pending or pending["code"] != code:
                raise ValueError("No matching pending redemption.")
            if outcome not in ("success", "full", "unknown", "not_redeemed"):
                raise ValueError("Invalid redemption outcome.")
            if outcome == "unknown":
                return
            state = self.rows()
            row = next(item for item in state["codes"] if item["code"] == code)
            if outcome == "success":
                row["confirmed"] += 1
                state["accounts"].append({"account": pending["account"], "code": code})
                if (row["baseline"] or 0) + row["confirmed"] >= row["limit"]:
                    row["status"] = "full"
            elif outcome == "full":
                row["status"] = "full"
            state["pending"] = None
            self.commit(state)

    def sync_remaining(self, code, remaining):
        code = str(code or "").strip().upper()
        with self.lock:
            if self.state["pending"]:
                raise ValueError("Review the pending redemption first.")
            state = self.rows()
            row = next((item for item in state["codes"] if item["code"] == code), None)
            if not row:
                raise ValueError("The displayed code is not in your list.")
            if not isinstance(remaining, int) or remaining < 0 or remaining > row["limit"]:
                raise ValueError("The reported remaining count does not match the configured limit.")
            observed_used = row["limit"] - remaining
            previously_known = (row["baseline"] or 0) + row["confirmed"]
            if observed_used < previously_known or (row["status"] == "full" and remaining > 0):
                raise ValueError("The panel conflicts with local history; review before updating.")
            row["baseline"] = observed_used - row["confirmed"]
            row["status"] = "full" if remaining == 0 else "available"
            row["checked_at"] = datetime.now(timezone.utc).isoformat()
            self.commit(state)
