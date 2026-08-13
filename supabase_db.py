from datetime import datetime, timezone
import streamlit as st
from supabase import create_client, Client

ACTIVITY_CODE = "IA01-PYTHON-LOGICA"


@st.cache_resource
def get_supabase() -> Client:
    return create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_SECRET_KEY"],
    )


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def normalize_ra(ra: str) -> str:
    return "".join(ch for ch in str(ra).strip() if ch.isalnum()).upper()


def get_activity():
    sb = get_supabase()
    res = (
        sb.table("activities")
        .select("code,title,active")
        .eq("code", ACTIVITY_CODE)
        .limit(1)
        .execute()
    )
    return res.data[0] if res.data else None


def get_questions(include_answers=False):
    sb = get_supabase()
    fields = "id,position,level,prompt,options"
    if include_answers:
        fields += ",correct_answer,explanation"

    res = (
        sb.table("questions")
        .select(fields)
        .eq("activity_code", ACTIVITY_CODE)
        .eq("active", True)
        .order("position")
        .execute()
    )
    return res.data or []


def get_question_answer(question_id):
    sb = get_supabase()
    res = (
        sb.table("questions")
        .select("id,correct_answer,explanation")
        .eq("id", question_id)
        .eq("activity_code", ACTIVITY_CODE)
        .limit(1)
        .execute()
    )
    return res.data[0] if res.data else None


def get_or_create_student(name, ra):
    sb = get_supabase()
    ra = normalize_ra(ra)
    name = name.strip()

    found = (
        sb.table("students")
        .select("id,name,ra")
        .eq("ra", ra)
        .limit(1)
        .execute()
    )

    if found.data:
        student = found.data[0]
        if student["name"] != name:
            updated = (
                sb.table("students")
                .update({"name": name, "updated_at": now_iso()})
                .eq("id", student["id"])
                .select("id,name,ra")
                .execute()
            )
            return updated.data[0] if updated.data else student
        return student

    created = (
        sb.table("students")
        .insert({"name": name, "ra": ra, "updated_at": now_iso()})
        .select("id,name,ra")
        .execute()
    )
    if created.data:
        return created.data[0]

    retry = (
        sb.table("students")
        .select("id,name,ra")
        .eq("ra", ra)
        .limit(1)
        .execute()
    )
    if retry.data:
        return retry.data[0]
    raise RuntimeError("Não foi possível criar ou localizar o estudante.")


def get_or_create_attempt(student_id):
    sb = get_supabase()
    fields = "id,student_id,activity_code,started_at,updated_at,submitted_at"

    found = (
        sb.table("attempts")
        .select(fields)
        .eq("student_id", student_id)
        .eq("activity_code", ACTIVITY_CODE)
        .limit(1)
        .execute()
    )
    if found.data:
        return found.data[0]

    created = (
        sb.table("attempts")
        .insert({
            "student_id": student_id,
            "activity_code": ACTIVITY_CODE,
            "updated_at": now_iso(),
        })
        .select(fields)
        .execute()
    )
    if created.data:
        return created.data[0]

    retry = (
        sb.table("attempts")
        .select(fields)
        .eq("student_id", student_id)
        .eq("activity_code", ACTIVITY_CODE)
        .limit(1)
        .execute()
    )
    if retry.data:
        return retry.data[0]
    raise RuntimeError("Não foi possível criar ou localizar a tentativa.")


def get_attempt(attempt_id):
    sb = get_supabase()
    res = (
        sb.table("attempts")
        .select("id,student_id,activity_code,started_at,updated_at,submitted_at")
        .eq("id", attempt_id)
        .limit(1)
        .execute()
    )
    return res.data[0] if res.data else None


def get_responses(attempt_id):
    sb = get_supabase()
    res = (
        sb.table("responses")
        .select("question_id,answer,is_correct,answered_at")
        .eq("attempt_id", attempt_id)
        .execute()
    )

    active_question_ids = {q["id"] for q in get_questions()}
    return {
        row["question_id"]: row
        for row in (res.data or [])
        if row["question_id"] in active_question_ids
    }


def get_response_history(attempt_id, question_id=None):
    sb = get_supabase()
    query = (
        sb.table("response_history")
        .select(
            "id,attempt_id,question_id,answer,is_correct,"
            "answered_at,archived_at,reopen_reason"
        )
        .eq("attempt_id", attempt_id)
        .order("archived_at")
    )
    if question_id:
        query = query.eq("question_id", question_id)
    res = query.execute()
    return res.data or []


def save_first_response(attempt_id, question_id, answer):
    sb = get_supabase()

    existing = (
        sb.table("responses")
        .select("question_id,answer,is_correct,answered_at")
        .eq("attempt_id", attempt_id)
        .eq("question_id", question_id)
        .limit(1)
        .execute()
    )
    if existing.data:
        return {"saved": False, **existing.data[0]}

    q = get_question_answer(question_id)
    if not q:
        raise ValueError("Questão não encontrada.")

    is_correct = answer == q["correct_answer"]
    ts = now_iso()

    try:
        created = (
            sb.table("responses")
            .insert({
                "attempt_id": attempt_id,
                "question_id": question_id,
                "answer": answer,
                "is_correct": is_correct,
                "answered_at": ts,
            })
            .select("question_id,answer,is_correct,answered_at")
            .execute()
        )
        row = created.data[0] if created.data else {
            "question_id": question_id,
            "answer": answer,
            "is_correct": is_correct,
            "answered_at": ts,
        }
    except Exception:
        retry = (
            sb.table("responses")
            .select("question_id,answer,is_correct,answered_at")
            .eq("attempt_id", attempt_id)
            .eq("question_id", question_id)
            .limit(1)
            .execute()
        )
        if not retry.data:
            raise
        row = retry.data[0]

    sb.table("attempts").update({"updated_at": ts}).eq("id", attempt_id).execute()
    return {"saved": True, **row}


def reopen_objective_question(attempt_id, question_id, reason=""):
    get_supabase().rpc(
        "reopen_objective_question",
        {
            "p_attempt_id": attempt_id,
            "p_question_id": question_id,
            "p_reason": (reason or "").strip(),
        },
    ).execute()


def reopen_all_objective_questions(attempt_id, reason=""):
    get_supabase().rpc(
        "reopen_all_objective_questions",
        {
            "p_attempt_id": attempt_id,
            "p_reason": (reason or "").strip(),
        },
    ).execute()


# ============================================================
# DESAFIO ABERTO DE IA
# ============================================================

def get_ia_challenge_submission(attempt_id):
    res = (
        get_supabase().table("ia_challenge_submissions")
        .select("attempt_id,analysis_text,proposed_code,submitted_at")
        .eq("attempt_id", attempt_id)
        .limit(1)
        .execute()
    )
    return res.data[0] if res.data else None


def save_ia_challenge_submission(attempt_id, analysis_text, proposed_code=""):
    sb = get_supabase()
    existing = get_ia_challenge_submission(attempt_id)
    if existing:
        return existing

    res = (
        sb.table("ia_challenge_submissions")
        .insert({
            "attempt_id": attempt_id,
            "analysis_text": analysis_text.strip(),
            "proposed_code": (proposed_code or "").strip(),
        })
        .select("attempt_id,analysis_text,proposed_code,submitted_at")
        .execute()
    )
    if not res.data:
        raise RuntimeError("Não foi possível salvar o desafio final.")

    sb.table("attempts").update({"updated_at": now_iso()}).eq("id", attempt_id).execute()
    return res.data[0]


def get_ia_challenge_feedback(attempt_id):
    res = (
        get_supabase().table("ia_challenge_ai_feedback")
        .select(
            "attempt_id,model,openai_response_id,"
            "logic_comprehension_score,limitation_identification_score,"
            "improvement_proposal_score,justification_score,clarity_score,"
            "total_score,strengths,areas_to_review,guiding_questions,"
            "next_step,formative_summary,created_at"
        )
        .eq("attempt_id", attempt_id)
        .limit(1)
        .execute()
    )
    return res.data[0] if res.data else None


def save_ia_challenge_feedback(attempt_id, feedback, model, response_id, total_score):
    sb = get_supabase()
    existing = get_ia_challenge_feedback(attempt_id)
    if existing:
        return existing

    payload = {
        "attempt_id": attempt_id,
        "model": model,
        "openai_response_id": response_id,
        "logic_comprehension_score": feedback.logic_comprehension_score,
        "limitation_identification_score": feedback.limitation_identification_score,
        "improvement_proposal_score": feedback.improvement_proposal_score,
        "justification_score": feedback.justification_score,
        "clarity_score": feedback.clarity_score,
        "total_score": total_score,
        "strengths": feedback.strengths,
        "areas_to_review": feedback.areas_to_review,
        "guiding_questions": feedback.guiding_questions,
        "next_step": feedback.next_step,
        "formative_summary": feedback.formative_summary,
    }

    res = (
        sb.table("ia_challenge_ai_feedback")
        .insert(payload)
        .select("*")
        .execute()
    )
    if not res.data:
        raise RuntimeError("Não foi possível salvar o feedback da IA.")
    return res.data[0]


def get_ia_challenge_history(attempt_id):
    res = (
        get_supabase().table("ia_challenge_history")
        .select(
            "id,attempt_id,analysis_text,proposed_code,submitted_at,"
            "feedback_snapshot,archived_at,reopen_reason"
        )
        .eq("attempt_id", attempt_id)
        .order("archived_at")
        .execute()
    )
    return res.data or []


def reopen_ia_challenge(attempt_id, reason=""):
    get_supabase().rpc(
        "reopen_ia_challenge",
        {"p_attempt_id": attempt_id, "p_reason": (reason or "").strip()},
    ).execute()


def finalize_attempt(attempt_id):
    questions = get_questions()
    responses = get_responses(attempt_id)

    if len(responses) < len(questions):
        raise ValueError("Ainda existem questões objetivas sem resposta.")
    if not get_ia_challenge_submission(attempt_id):
        raise ValueError("O desafio final ainda não foi enviado.")
    if not get_ia_challenge_feedback(attempt_id):
        raise ValueError("O feedback do desafio final ainda não foi gerado.")

    ts = now_iso()
    res = (
        get_supabase().table("attempts")
        .update({"submitted_at": ts, "updated_at": ts})
        .eq("id", attempt_id)
        .select("id,submitted_at")
        .execute()
    )
    return res.data[0] if res.data else None


# ============================================================
# PAINEL DO PROFESSOR
# ============================================================

def teacher_dataset():
    sb = get_supabase()

    attempts = (
        sb.table("attempts")
        .select("id,student_id,activity_code,started_at,updated_at,submitted_at")
        .eq("activity_code", ACTIVITY_CODE)
        .order("updated_at", desc=True)
        .execute()
    ).data or []

    students = (
        sb.table("students")
        .select("id,name,ra,created_at,updated_at")
        .execute()
    ).data or []

    responses = (
        sb.table("responses")
        .select("attempt_id,question_id,answer,is_correct,answered_at")
        .execute()
    ).data or []

    questions = get_questions(include_answers=True)
    attempt_ids = {a["id"] for a in attempts}
    active_question_ids = {q["id"] for q in questions}

    responses = [
        r for r in responses
        if r["attempt_id"] in attempt_ids and r["question_id"] in active_question_ids
    ]

    student_ids = {a["student_id"] for a in attempts}
    students = [s for s in students if s["id"] in student_ids]

    challenges = []
    feedback = []
    if attempt_ids:
        challenges = [
            c for c in (
                sb.table("ia_challenge_submissions")
                .select("attempt_id,analysis_text,proposed_code,submitted_at")
                .execute()
            ).data or []
            if c["attempt_id"] in attempt_ids
        ]

        feedback = [
            f for f in (
                sb.table("ia_challenge_ai_feedback")
                .select(
                    "attempt_id,model,total_score,logic_comprehension_score,"
                    "limitation_identification_score,improvement_proposal_score,"
                    "justification_score,clarity_score,strengths,areas_to_review,"
                    "guiding_questions,next_step,formative_summary,created_at"
                )
                .execute()
            ).data or []
            if f["attempt_id"] in attempt_ids
        ]

    return students, attempts, responses, questions, challenges, feedback
