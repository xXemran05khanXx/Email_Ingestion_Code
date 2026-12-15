
"""
Outlook COM integration module.

Responsibilities:
    - Establish access to Microsoft Outlook using Windows COM automation.
    - Retrieve inbox messages in newest-first order.
    - Identify standard Outlook email items.
    - Resolve sender email addresses, including Exchange senders.
    - Filter emails based on the sender's email domain.

This module handles Outlook-specific operations.
It does not perform database operations or attachment storage.
"""

import win32com.client

# Outlook default folder identifier for the Inbox.
# Used with MAPI GetDefaultFolder().
INBOX_FOLDER = 6

# Outlook message class identifier.
# 43 represents a standard Outlook MailItem.
MAIL_ITEM_CLASS = 43

# MAPI property tag used to retrieve the sender's primary SMTP address.
# Exchange senders may return an internal X500 address instead of an SMTP address.
PR_SENDER_SMTP_ADDRESS = "http://schemas.microsoft.com/mapi/proptag/0x5D01001F"

def sender_email(msg):
    """
    Resolve the sender's SMTP email address from an Outlook message.

    Args:
        msg: Outlook MailItem COM object.

    Returns:
        str: Sender's SMTP email address when available.

    Handling:
        - Non-Exchange senders: Use SenderEmailAddress directly.
        - Exchange senders: Attempt to retrieve the primary SMTP address
          using Outlook's MAPI PropertyAccessor.
        - Fallback: Return SenderEmailAddress if SMTP resolution fails.

    Note:
        Exchange senders may expose an internal X500 address through
        SenderEmailAddress, which is why additional resolution is required.
    """

    # Check whether the sender belongs to an Exchange account.
    if msg.SenderEmailType != "EX":
        # For SMTP senders, Outlook provides the email address directly.
        return msg.SenderEmailAddress

    try:
        # Attempt to retrieve the sender's actual SMTP address
        # using the MAPI PR_SENDER_SMTP_ADDRESS property.
        smtp = msg.PropertyAccessor.GetProperty(PR_SENDER_SMTP_ADDRESS)

        if smtp:
            return smtp

        # Fallback: Resolve the Exchange user object and retrieve
        # its primary SMTP email address.
        return msg.Sender.GetExchangeUser().PrimarySmtpAddress

    except Exception:
        # SMTP resolution may fail for deleted users, unavailable
        # Exchange directory entries, or other Outlook COM errors.
        # Return the original address as a fallback.
        return msg.SenderEmailAddress

def has_sender_domain(msg, domain):
    """
    Check whether an email sender belongs to an allowed domain.

    Args:
        msg: Outlook MailItem COM object.
        domain: Allowed sender domain (e.g. example.com).

    Returns:
        bool: True if the sender address ends with the specified domain.

    Note:
        Unresolved Exchange X500 addresses do not match the SMTP domain
        pattern and are therefore rejected.
    """

    # Resolve the sender's SMTP address and perform a case-insensitive
    # domain comparison.
    return (sender_email(msg) or "").lower().endswith("@" + domain)

def get_inbox_messages():
    """
    Retrieve Outlook Inbox messages sorted by received time.

    Returns:
        Outlook Items collection: Inbox messages sorted newest first.

    Process:
        1. Connect to the Outlook application.
        2. Access the MAPI namespace.
        3. Retrieve the default Inbox folder.
        4. Get the folder's Items collection.
        5. Sort messages by ReceivedTime in descending order.

    Note:
        This function returns the Outlook COM collection directly.
        Filtering and individual message processing are handled
        by the calling service.
    """

    # Connect to the locally installed Outlook application
    # through Windows COM automation.
    namespace = win32com.client.Dispatch(
        "Outlook.Application"
    ).GetNamespace("MAPI")

    # Retrieve all items from the default Inbox folder.
    messages = namespace.GetDefaultFolder(INBOX_FOLDER).Items

    # Sort by ReceivedTime in descending order.
    # True means descending, so the newest emails appear first.
    messages.Sort("[ReceivedTime]", True)

    return messages