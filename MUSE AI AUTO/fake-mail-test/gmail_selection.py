"""Helpers for selecting Gmail rows without changing their order."""


def selected_accounts(accounts, selected, *, selected_only):
    chosen = set(selected)
    result = [dict(row) for row in accounts if not selected_only or row["email"] in chosen]
    if not result:
        raise ValueError("Select at least one Gmail, or choose all listed Gmails.")
    return result


def update_selected_counts(accounts, selected, count):
    chosen = set(selected)
    known = {row["email"] for row in accounts}
    if not chosen or not chosen.issubset(known):
        raise ValueError("Select one or more Gmail rows first.")
    if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 100:
        raise ValueError("Accounts each must be between 1 and 100.")
    return [{**row, "count": count} if row["email"] in chosen else dict(row) for row in accounts]
