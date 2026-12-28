import datetime
import re

__all__ = ["UTC_OFFSET_PATTERN", "ConfigValue", "parse_timezone"]


UTC_OFFSET_PATTERN = r"^UTC(([+-][0-2][0-9]):([0-5][0-9]))?$"
UTC_OFFSET_RE = re.compile(UTC_OFFSET_PATTERN)


def parse_timezone(s: str) -> datetime.timezone:
    match = UTC_OFFSET_RE.match(s)
    if not match:
        raise ValueError(
            f"Time zone {s} must be either UTC or in format UTC[+-]hh:mm"
        )
    if match.group(1):
        hours = int(match.group(2))
        minutes = int(match.group(3))
        if match.group(2).startswith("-"):
            minutes = -minutes
        return datetime.timezone(
            datetime.timedelta(
                hours=hours, minutes=minutes
            )
        )
    else:
        return datetime.timezone.utc


class ConfigValue:
    def __init__(self, name: str):
        self.name = name
