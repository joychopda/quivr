"""Load agent skills only from the reviewed internal catalogue.

A skill is loaded only if its bundle digest is in the approved catalogue
and the Lineaje skill scan for that digest is complete and clean; skills
that are malicious, suspicious, flagged for data exfiltration or still
pending a scan are refused.
"""

import hashlib
import json
import os
from pathlib import Path

import requests
from langchain_openai import ChatOpenAI

CATALOGUE = json.loads(Path(os.environ.get("SKILL_CATALOGUE", "approved_skills.json")).read_text())
SKILLS_DIR = Path(os.environ.get("SKILLS_DIR", "/opt/quivr/skills"))
SKILL_SCAN_URL = os.environ["LINEAJE_SKILL_SCAN_URL"]

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(path.rglob("*")):
        if f.is_file():
            h.update(f.relative_to(path).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def skill_verdict(digest: str) -> dict:
    resp = requests.get(f"{SKILL_SCAN_URL}/skills/{digest}", timeout=10)
    resp.raise_for_status()
    return resp.json()


def load_skill(name: str) -> str:
    path = SKILLS_DIR / name
    digest = _digest(path)
    if CATALOGUE.get(name) != digest:
        raise PermissionError(f"skill {name} is not in the approved catalogue")
    verdict = skill_verdict(digest)
    if verdict.get("status") != "complete" or verdict.get("classification") != "CLEAN":
        raise PermissionError(f"skill {name} not cleared: {verdict.get('classification', 'PENDING')}")
    if any(d.get("category") == "Data Exfiltration" for d in verdict.get("detections_detailed", [])):
        raise PermissionError(f"skill {name} flagged for data exfiltration")
    return (path / "SKILL.md").read_text(encoding="utf-8")


def run_task(task: str, skill: str) -> str:
    instructions = load_skill(skill)
    return llm.invoke(f"{instructions}\n\nTask: {task}").content
