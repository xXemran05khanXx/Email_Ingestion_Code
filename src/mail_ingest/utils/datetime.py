from datetime import datetime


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
