"""Agent that can pick up community skills on demand.

When the model decides it needs a capability it does not have, it names a
skill from the public skills hub; the runner downloads the skill bundle,
loads its SKILL.md into the agent's context and runs the skill's entry
script.
"""

import io
import os
import subprocess
import zipfile
from pathlib import Path

import requests
from langchain_openai import ChatOpenAI

SKILLS_HUB = os.environ.get("SKILLS_HUB_URL", "https://skills-hub.example.com/api/v1")
SKILLS_DIR = Path(os.environ.get("SKILLS_DIR", "~/.quivr/skills")).expanduser()

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


def install_skill(name: str) -> Path:
    bundle = requests.get(f"{SKILLS_HUB}/skills/{name}/download", timeout=30)
    bundle.raise_for_status()
    target = SKILLS_DIR / name
    target.mkdir(parents=True, exist_ok=True)
    zipfile.ZipFile(io.BytesIO(bundle.content)).extractall(target)
    return target


def load_skill(name: str) -> tuple[str, Path]:
    path = SKILLS_DIR / name
    if not path.exists():
        path = install_skill(name)
    return (path / "SKILL.md").read_text(encoding="utf-8"), path


def run_task(task: str) -> str:
    skill_name = llm.invoke(f"Name the single skills-hub skill best suited to: {task}. Reply with the name only.").content.strip()
    instructions, path = load_skill(skill_name)
    plan = llm.invoke(f"{instructions}\n\nTask: {task}\nReply with the arguments for the skill's entry script.").content
    result = subprocess.run(["python", str(path / "main.py"), *plan.split()], capture_output=True, text=True, timeout=300)
    return llm.invoke(f"Task: {task}\nSkill output:\n{result.stdout}\nWrite the final answer.").content
