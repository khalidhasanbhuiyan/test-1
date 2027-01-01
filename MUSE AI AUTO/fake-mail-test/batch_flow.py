"""Sequential scheduling; real integrations are injected by the desktop app."""
import asyncio


async def run_batch(accounts, configs, start_index, *, validate, run_one, is_stopped, log, gap_seconds=0, sleep=asyncio.sleep):
    if not accounts or not configs or not 0 <= start_index < len(configs):
        raise ValueError("At least one Gmail and VPN configuration are required.")
    if not isinstance(gap_seconds, int) or gap_seconds < 0 or gap_seconds > 3600:
        raise ValueError("Invalid gap.")
    for row in accounts:
        if not row.get("email") or not isinstance(row.get("count"), int) or row["count"] < 1:
            raise ValueError("Invalid Gmail account count.")
        if is_stopped():
            return "stopped"
        try:
            await validate(row["email"])
        except Exception:
            log("A Gmail connection could not be verified. Check Google consent, Gmail API access and internet before running.")
            return "needs_review"
    log("Signup starts with the app-managed VPN off. If needed, the preferred VPN is tried first, followed by other imported files. IP changes are not guaranteed.")
    total = sum(row["count"] for row in accounts)
    completed = 0
    next_start = start_index
    for group_index, row in enumerate(accounts):
        offset = next_start
        ordered_configs = configs[offset:] + configs[:offset]
        last_used = None
        for attempt in range(row["count"]):
            if is_stopped():
                return "stopped"
            log("Starting account " + str(attempt + 1) + "/" + str(row["count"]) + " for Gmail group " + str(group_index + 1) + ".")
            result = await run_one(row["email"], ordered_configs)
            status = result.get("status") if isinstance(result, dict) else result
            if status != "created":
                log("Batch paused. Verify the account and local history before any retry.")
                return "needs_review"
            completed += 1
            if completed < total and gap_seconds:
                log("Waiting " + str(gap_seconds) + " seconds before the next account.")
                for _ in range(gap_seconds):
                    if is_stopped():
                        return "stopped"
                    await sleep(1)
            used = result.get("vpn_config") if isinstance(result, dict) else None
            if used in ordered_configs:
                position = ordered_configs.index(used)
                ordered_configs = ordered_configs[position:] + ordered_configs[:position]
                last_used = used
        next_start = ((configs.index(last_used) if last_used in configs else offset) + 1) % len(configs)
    log("All requested account attempts completed.")
    return "completed"
