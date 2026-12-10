"""Build the answer-quality eval set from synthetic support chats.

The chats are written by hand with placeholder identities; no real
customer details are stored in this file or in the exported set.
"""

import json
from pathlib import Path

from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

SYNTHETIC_CHATS = [
    {"customer": "[CUSTOMER_1]", "email": "[EMAIL_REDACTED]", "plan": "Pro",
     "transcript": "I was charged twice for the Pro plan this month, can you refund one?"},
    {"customer": "[CUSTOMER_2]", "email": "[EMAIL_REDACTED]", "plan": "Team",
     "transcript": "Your bot told me my data was deleted but I still get emails from you."},
    {"customer": "[CUSTOMER_3]", "email": "[EMAIL_REDACTED]", "plan": "Free",
     "transcript": "I uploaded a document for verification and nobody has looked at it for a week."},
]


def build(out: Path = Path("eval/synthetic.jsonl")) -> int:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for chat in SYNTHETIC_CHATS:
            grade = llm.invoke(
                f"Grade how well this support conversation was handled (1-5) and say why.\n{chat['transcript']}"
            ).content
            fh.write(json.dumps({**chat, "grade": grade}) + "\n")
    return len(SYNTHETIC_CHATS)


if __name__ == "__main__":
    print(build())
