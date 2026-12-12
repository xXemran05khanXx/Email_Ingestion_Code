"""Shared helpers: logging setup and datetime handling."""
import logging
from datetime import datetime


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def convert_outlook_datetime(value):
    """Outlook COM datetime -> naive Python datetime in Windows local time."""
    if value is None:
        return None
    return datetime(
        value.year, value.month, value.day,
        value.hour, value.minute, value.second, value.microsecond,
    )


def now():
    """Current Windows system local date and time."""
    return datetime.now()
