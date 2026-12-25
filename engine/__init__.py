"""Download engine shared by the desktop program and the Android app."""

VERSION = "1.6"  # of Yoink; the build of the Android app reads it from here


def number(version: str) -> tuple[int, ...]:
    """Comparable form of a version such as "v1.6" or "2026.12.12"; empty if it is not one."""
    return tuple(int(part) for part in version.strip().removeprefix("v").split(".") if part.isdigit())
