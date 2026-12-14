"""Prompt templates for the email agent."""

SYSTEM_PROMPT = """You are an assistant that processes emails and their attachments.
Respond only with the requested output. If information is missing, say so instead of guessing."""

USER_PROMPT = """Email subject: {subject}
From: {sender}

Body:
{body}

Attachments:
{attachments}

Task: {task}"""


def build_user_prompt(subject: str, sender: str, body: str, attachments: list[str] | None = None, task: str = "Summarize this email.") -> str:
    return USER_PROMPT.format(
        subject=subject,
        sender=sender,
        body=body,
        attachments="\n".join(attachments or []) or "None",
        task=task,
    )
