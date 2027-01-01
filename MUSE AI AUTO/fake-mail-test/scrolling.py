"""Normalize mouse-wheel and high-resolution touchpad scroll events."""


def wheel_steps(delta=0, button=None):
    if button == 4:
        return -1
    if button == 5:
        return 1
    try:
        delta = int(delta)
    except (TypeError, ValueError):
        return 0
    if not delta:
        return 0
    magnitude = max(1, abs(delta) // 120)
    return -magnitude if delta > 0 else magnitude
