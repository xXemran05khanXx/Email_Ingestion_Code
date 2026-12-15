
"""
Shared application utilities.

Responsibilities:
    - Configure centralized application logging.
    - Convert Outlook COM datetime values into native Python datetime objects.
    - Provide the current system-local datetime.

These helpers are shared across multiple application modules
to maintain consistent logging and datetime handling.
"""

import logging
from datetime import datetime

def setup_logging():
    """
    Configure the application's logging system.

    Logging configuration:
        Level: INFO
        Format: Timestamp | Log Level | Module Name | Message

    This provides a consistent log format across all application modules.

    Example:
        2026-12-15 10:30:00 | INFO | services.email_sync | Email inserted
    """

    # Configure the root logger.
    # All application modules using logging.getLogger(__name__)
    # will inherit this configuration unless explicitly overridden.
    logging.basicConfig(
        level=logging.INFO,

        # Include timestamp, severity, module name, and log message.
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

def convert_outlook_datetime(value):
    """
    Convert an Outlook COM datetime value into a native Python datetime.

    Args:
        value: Datetime-like value returned by Outlook COM.

    Returns:
        datetime | None:
            Native Python datetime object, or None if the input is None.

    Purpose:
        Outlook COM returns datetime values through its own COM
        representation. This function extracts the individual date
        and time components and creates a standard Python datetime.

    Note:
        The resulting datetime is naive and retains the Windows
        system-local time represented by the Outlook value.
        No timezone conversion is performed.
    """

    # Handle missing or unavailable Outlook datetime values.
    if value is None:
        return None

    # Construct a native Python datetime using Outlook's date and
    # time components.
    return datetime(
        value.year,
        value.month,
        value.day,
        value.hour,
        value.minute,
        value.second,
        value.microsecond,
    )

def now():
    """
    Return the current Windows system-local date and time.

    Returns:
        datetime: Current local datetime as a naive Python datetime.

    Purpose:
        Provides a centralized timestamp source for application
        operations such as:
            - Email fetching timestamps.
            - Email creation and update timestamps.
            - Processing timestamps.
            - Scheduler execution tracking.

    Note:
        Uses the Windows system's configured local timezone.
        No timezone information is attached to the returned value.
    """

    return datetime.now()