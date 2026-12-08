"""Summarize a customer support ticket with related knowledge-base articles.

Ticket bodies and retrieved knowledge-base chunks both pass through the same
redaction step before they are placed in the prompt: personal data is
replaced by Presidio entity placeholders and credential-like strings (API
keys, bearer tokens, passwords, private keys) are masked.
"""

import logging
import re

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.vectorstores import VectorStore
from langchain_openai import ChatOpenAI
from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine

logger = logging.getLogger("quivr_core")

PII_ENTITIES = [
    "PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "CREDIT_CARD", "IBAN_CODE",
    "US_SSN", "SG_NRIC_FIN", "IP_ADDRESS", "LOCATION", "DATE_TIME", "US_PASSPORT",
]

CREDENTIAL_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{16,}=*"),
    re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+\b"),
    re.compile(r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|token)\s*[:=]\s*\S+"),
]

PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", "Summarize the support ticket in three bullet points and suggest a next step "
                   "using the knowledge-base excerpts. Placeholders like <PERSON> are intentional."),
        ("human", "Ticket:\n{ticket}\n\nKnowledge base:\n{kb}"),
    ]
)


class Redactor:
    def __init__(self) -> None:
        self._analyzer = AnalyzerEngine()
        self._anonymizer = AnonymizerEngine()

    def __call__(self, text: str) -> str:
        for pattern in CREDENTIAL_PATTERNS:
            text = pattern.sub("[REDACTED_CREDENTIAL]", text)
        findings = self._analyzer.analyze(text=text, entities=PII_ENTITIES, language="en")
        return self._anonymizer.anonymize(text=text, analyzer_results=findings).text


class TicketSummarizer:
    def __init__(self, vector_store: VectorStore, model: str = "gpt-4o-mini", k: int = 3):
        self._vector_store = vector_store
        self._chain = PROMPT | ChatOpenAI(model=model, temperature=0)
        self._redact = Redactor()
        self._k = k

    def _related_articles(self, redacted_ticket: str) -> list[Document]:
        docs = self._vector_store.similarity_search(redacted_ticket, k=self._k)
        return [Document(page_content=self._redact(d.page_content), metadata={"id": d.metadata.get("id")}) for d in docs]

    def summarize(self, ticket_id: str, ticket_body: str) -> str:
        ticket = self._redact(ticket_body)
        articles = self._related_articles(ticket)
        kb = "\n---\n".join(a.page_content for a in articles)
        logger.info("Summarizing ticket %s with %d articles", ticket_id, len(articles))
        return str(self._chain.invoke({"ticket": ticket, "kb": kb}).content)
