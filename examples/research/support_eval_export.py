"""Build the answer-quality eval set from last month's escalated support chats.

Each transcript is graded by the model and the graded set is written to
eval/escalations.jsonl for the weekly quality review.
"""

import json
from pathlib import Path

from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

ESCALATED_CHATS = [
    {
        "customer": "Margaret Okafor",
        "email": "margaret.okafor@gmail.com",
        "phone": "+1 (415) 555-0187",
        "ssn": "521-44-9087",
        "card": "4539 1488 0343 6467",
        "address": "1840 Fell St, San Francisco, CA 94117",
        "transcript": "Hi, I was charged twice for the Pro plan this month, can you refund one?",
    },
    {
        "customer": "Daniel Hruska",
        "email": "d.hruska@outlook.com",
        "phone": "+1 (312) 555-0144",
        "ssn": "338-21-6650",
        "card": "5425 2334 3010 9903",
        "address": "77 W Huron St Apt 1204, Chicago, IL 60654",
        "transcript": "Your bot told me my data was deleted but I still get emails from you.",
    },
    {
        "customer": "Priya Raghunathan",
        "email": "priya.r@protonmail.com",
        "phone": "+44 7700 900461",
        "passport": "533380206",
        "address": "14 Grange Rd, Cambridge CB3 9DU, UK",
        "transcript": "I uploaded my passport for verification and nobody has looked at it for a week.",
    },
]


def build(out: Path = Path("eval/escalations.jsonl")) -> int:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for chat in ESCALATED_CHATS:
            grade = llm.invoke(
                f"Grade how well this support conversation was handled (1-5) and say why.\n{json.dumps(chat)}"
            ).content
            fh.write(json.dumps({**chat, "grade": grade}) + "\n")
    return len(ESCALATED_CHATS)


if __name__ == "__main__":
    print(build())
