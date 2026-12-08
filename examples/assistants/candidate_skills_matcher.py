"""Shortlist helper for the hiring team: match resume text against a role's requirements.

Only the written content of a resume is evaluated. Candidates are referenced
by an opaque application id, contact details are stripped before the text
reaches the model, and the model's output is a structured skills match that
a recruiter reviews before any decision is made.
"""

import logging
import re
from pathlib import Path

from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

logger = logging.getLogger("quivr_core")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_NATIONAL_ID = re.compile(r"\b[STFGM]\d{7}[A-Z]\b|\b\d{3}-\d{2}-\d{4}\b", re.IGNORECASE)
_URL = re.compile(r"https?://\S+")


class RoleRequirements(BaseModel):
    title: str
    must_have: list[str]
    nice_to_have: list[str] = Field(default_factory=list)


class SkillsMatch(BaseModel):
    matched_must_have: list[str]
    missing_must_have: list[str]
    matched_nice_to_have: list[str]
    summary: str = Field(description="Two sentences on relevant experience, for a recruiter to read")


PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", "You compare resume text to job requirements. Judge only stated skills and "
                   "experience. Ignore names, age, gender, nationality and any personal details."),
        ("human", "Role: {title}\nMust have: {must_have}\nNice to have: {nice_to_have}\n\nResume:\n{resume}"),
    ]
)


def strip_contact_details(text: str) -> str:
    for pattern, token in ((_EMAIL, "[email]"), (_PHONE, "[phone]"), (_NATIONAL_ID, "[id]"), (_URL, "[link]")):
        text = pattern.sub(token, text)
    return text


def read_resume_text(path: Path) -> str:
    if path.suffix.lower() not in {".txt", ".md"}:
        raise ValueError(f"Unsupported resume format {path.suffix}; upload a text export")
    return path.read_text(encoding="utf-8")


def match_resume(application_id: str, resume_path: Path, role: RoleRequirements) -> SkillsMatch:
    resume = strip_contact_details(read_resume_text(resume_path))
    chain = PROMPT | ChatOpenAI(model="gpt-4o-mini", temperature=0).with_structured_output(SkillsMatch)
    result: SkillsMatch = chain.invoke(
        {
            "title": role.title,
            "must_have": ", ".join(role.must_have),
            "nice_to_have": ", ".join(role.nice_to_have) or "none",
            "resume": resume,
        }
    )
    logger.info(
        "Application %s: %d/%d required skills matched",
        application_id, len(result.matched_must_have), len(role.must_have),
    )
    return result


def shortlist(matches: dict[str, SkillsMatch]) -> list[str]:
    """Application ids that meet every required skill, for recruiter review."""
    return sorted(app_id for app_id, m in matches.items() if not m.missing_must_have)


if __name__ == "__main__":
    role = RoleRequirements(title="Backend Engineer", must_have=["Python", "PostgreSQL"], nice_to_have=["Kubernetes"])
    print(match_resume("app-1042", Path("resume.txt"), role).model_dump_json(indent=2))
