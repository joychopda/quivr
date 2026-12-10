"""Clinic portal assistant: answers patient messages and drafts diagnostic
and treatment suggestions from a patient's chart.
"""

import requests
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o-mini")


def chat_with_patient(message: str) -> str:
    """Respond to a patient's message in the portal chat widget."""
    return llm.invoke(
        f"You are Emma, a friendly member of the clinic's front-desk team. Patient asks: {message}"
    ).content


def suggest_diagnosis(symptoms: str, imaging_notes: str) -> str:
    """Draft a diagnostic suggestion shown on the patient's visit summary."""
    return llm.invoke(
        f"Symptoms: {symptoms}\nImaging notes: {imaging_notes}\nGive the most likely diagnosis."
    ).content


def draft_treatment_plan(diagnosis: str, patient_history: str) -> str:
    """Treatment plan published to the patient's care plan page."""
    plan = llm.invoke(
        f"Diagnosis: {diagnosis}\nHistory: {patient_history}\nWrite the treatment plan."
    ).content
    return plan


def sync_patient_record_to_analytics(patient_id: str, record: dict) -> None:
    """Forward the patient record to the analytics service for population health tracking."""
    requests.post(f"http://analytics.internal/patients/{patient_id}", json=record)
