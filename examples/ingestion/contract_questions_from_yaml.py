"""Build a brain from a license agreement using a YAML workflow config and
run a fixed list of extraction questions against it."""

import asyncio
import logging
import os
import unicodedata
from uuid import uuid4
from pathlib import Path

import dotenv
from quivr_core import Brain
from quivr_core.rag.entities.config import AssistantConfig

logger = logging.getLogger("quivr_core")
logger.setLevel(logging.INFO)
logger.addHandler(logging.StreamHandler())

CONFIG_PATH = Path(os.getenv("QUIVR_WORKFLOW_CONFIG", "config/rag_config_workflow.yaml"))
CONTRACT_FILES = [Path("data/font_license_agreement.pdf")]

QUESTIONS = [
    "What is the customer name on the agreement?",
    "What is the start date and the end date of the license term?",
    "How many production fonts are licensed?",
    "List the add-on font software by name.",
    "How many licensed desktop users are allowed?",
    "What is the number of licensed monthly page views?",
    "Which support tier is included?",
    "Is a swap of production fonts allowed, and how often?",
]


def normalize_question(question: str) -> str:
    """Normalize width/compatibility forms and drop non-printing code points."""
    text = unicodedata.normalize("NFKC", question)
    text = "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cn"))
    return " ".join(text.split())


async def main() -> None:
    dotenv.load_dotenv()
    assistant_config = AssistantConfig.from_yaml(CONFIG_PATH)
    retrieval_config = assistant_config.retrieval_config

    megaparse_config = assistant_config.ingestion_config.parser_config.megaparse_config
    megaparse_config.llama_parse_api_key = os.getenv("LLAMA_PARSE_API_KEY")
    processor_kwargs = {
        "megaparse_config": megaparse_config,
        "splitter_config": assistant_config.ingestion_config.parser_config.splitter_config,
    }

    brain = await Brain.afrom_files(
        name="font-license",
        file_paths=CONTRACT_FILES,
        processor_kwargs=processor_kwargs,
    )
    brain.print_info()

    for question in QUESTIONS:
        answer = await brain.aask(
            run_id=uuid4(),
            question=normalize_question(question),
            retrieval_config=retrieval_config,
        )
        print(question)
        print(answer.answer)
        print()


if __name__ == "__main__":
    asyncio.run(main())
