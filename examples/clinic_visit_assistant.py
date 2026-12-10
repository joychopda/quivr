"""Clinic portal assistant for patient messages and clinician drafts.

Every patient-facing reply opens with a statement that the patient is
talking to an AI assistant. Before any diagnostic or imaging suggestion is
generated the patient must have acknowledged the AI-use notice, and every
clinical draft carries a notice that a licensed clinician reviews it and
makes the final decision.
"""

from dataclasses import dataclass

from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o-mini")

AI_IDENTITY = "You are chatting with the clinic's AI assistant, not a member of staff."
AI_USE_NOTICE = ("This suggestion was generated with the help of an AI system and is not a diagnosis. "
                 "Your care team will review it with you.")
CLINICIAN_AUTHORITY = ("AI-generated draft for clinician review. A licensed clinician makes all final "
                       "decisions about diagnosis and treatment.")


@dataclass
class Patient:
    id: str
    acknowledged_ai_notice: bool


def chat_with_patient(message: str) -> str:
    reply = llm.invoke(
        "You are the clinic's AI assistant. Say you are an AI if asked. Patient asks: " + message
    ).content
    return f"{AI_IDENTITY}\n\n{reply}"


def suggest_diagnosis(patient: Patient, symptoms: str, imaging_notes: str) -> str:
    if not patient.acknowledged_ai_notice:
        raise PermissionError("patient has not acknowledged the AI-use notice")
    draft = llm.invoke(
        f"Symptoms: {symptoms}\nImaging notes: {imaging_notes}\nList possible diagnoses for clinician review."
    ).content
    return f"{AI_USE_NOTICE}\n{CLINICIAN_AUTHORITY}\n\n{draft}"


def draft_treatment_plan(patient: Patient, diagnosis: str, patient_history: str) -> str:
    if not patient.acknowledged_ai_notice:
        raise PermissionError("patient has not acknowledged the AI-use notice")
    plan = llm.invoke(
        f"Diagnosis: {diagnosis}\nHistory: {patient_history}\nDraft treatment options for clinician review."
    ).content
    return f"{CLINICIAN_AUTHORITY}\n\n{plan}"
