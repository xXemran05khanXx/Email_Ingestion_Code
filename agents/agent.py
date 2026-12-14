"""Email agent: builds the prompt and calls the LLM."""
from agents.llm import complete
from agents.prompt import SYSTEM_PROMPT, build_user_prompt


def run_agent(subject: str, sender: str, body: str, attachments: list[str] | None = None, task: str = "Summarize this email.") -> str:
    return complete(build_user_prompt(subject, sender, body, attachments, task), system=SYSTEM_PROMPT)


if __name__ == "__main__":
    print(run_agent("Test", "a@b.com", "Hello, can we meet tomorrow?"))
