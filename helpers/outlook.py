"""Outlook COM access: inbox listing and sender address resolution."""
import win32com.client

INBOX_FOLDER = 6
MAIL_ITEM_CLASS = 43  # standard Outlook email
PR_SENDER_SMTP_ADDRESS = "http://schemas.microsoft.com/mapi/proptag/0x5D01001F"


def sender_email(msg):
    """Sender SMTP address; SenderEmailAddress is an X500 path for Exchange senders."""
    if msg.SenderEmailType != "EX":
        return msg.SenderEmailAddress
    try:
        smtp = msg.PropertyAccessor.GetProperty(PR_SENDER_SMTP_ADDRESS)
        if smtp:
            return smtp
        return msg.Sender.GetExchangeUser().PrimarySmtpAddress
    except Exception:
        return msg.SenderEmailAddress  # unresolvable (e.g. deleted user)


def has_sender_domain(msg, domain):
    # Unresolved X500 senders don't end with @domain, so they are rejected
    return (sender_email(msg) or "").lower().endswith("@" + domain)


def get_inbox_messages():
    """Inbox items, newest first."""
    namespace = win32com.client.Dispatch("Outlook.Application").GetNamespace("MAPI")
    messages = namespace.GetDefaultFolder(INBOX_FOLDER).Items
    messages.Sort("[ReceivedTime]", True)
    return messages
