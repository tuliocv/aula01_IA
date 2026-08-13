import hmac
import pandas as pd
import streamlit as st

from ai_feedback import evaluate_ia_challenge, openai_is_configured
from supabase_db import (
    ACTIVITY_CODE,
    finalize_attempt,
    get_activity,
    get_attempt,
    get_ia_challenge_feedback,
    get_ia_challenge_history,
    get_ia_challenge_submission,
    get_or_create_attempt,
    get_or_create_student,
    get_questions,
    get_response_history,
    get_responses,
    normalize_ra,
    reopen_all_objective_questions,
    reopen_ia_challenge,
    reopen_objective_question,
    save_first_response,
    save_ia_challenge_feedback,
    save_ia_challenge_submission,
    teacher_dataset,
)

st.set_page_config(
    page_title="IA01 | Python e Lógica para IA",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

LEVELS = ["Fácil", "Médio", "Difícil", "Muito difícil"]
LEVEL_ICONS = {
    "Fácil": "🌱",
    "Médio": "⚙️",
    "Difícil": "🧠",
    "Muito difícil": "🚀",
}

BADGES = [
    (2, "🌱 Primeiros passos em Python"),
    (4, "⚙️ Operadores dominados"),
    (6, "🧠 Lógica em construção"),
    (10, "🚀 Raciocínio em IA aplicado"),
    (14, "🏆 Missão IA01 concluída"),
]

st.markdown(
    """
<style>
.block-container{max-width:1100px;padding-top:1.1rem;padding-bottom:3rem}
.hero{
    border:1px solid rgba(128,128,128,.20);border-radius:24px;padding:26px 30px;
    background:linear-gradient(135deg,rgba(70,90,220,.14),rgba(80,200,170,.08));
    margin-bottom:18px
}
.kicker{font-size:.78rem;font-weight:800;letter-spacing:.08em;text-transform:uppercase;opacity:.68}
.title{font-size:clamp(2rem,5vw,3.1rem);font-weight:900;line-height:1.03;margin-top:5px}
.subtitle{opacity:.75;margin-top:9px}
.badgebox{border:1px solid rgba(128,128,128,.18);border-radius:14px;padding:12px 14px;margin:6px 0}
[data-testid="stMetric"]{border:1px solid rgba(128,128,128,.18);border-radius:14px;padding:12px}
div.stButton>button,div[data-testid="stFormSubmitButton"]>button{min-height:46px;border-radius:12px;font-weight:750}
pre{white-space:pre-wrap;overflow-x:auto;border-radius:10px;padding:14px}
code{font-size:.92rem}
</style>
""",
    unsafe_allow_html=True,
)


def secret_value(name, default=""):
    try:
        return str(st.secrets[name])
    except Exception:
        return default


def hero():
    st.markdown(
        '<div class="hero">'
        '<div class="kicker">Inteligência Artificial • Atividade IA01</div>'
        '<div class="title">🤖 Python e Lógica para Inteligência Artificial</div>'
        '<div class="subtitle">14 questões objetivas + 1 desafio crítico com feedback formativo por IA</div>'
        '</div>',
        unsafe_allow_html=True,
    )


def db_ready():
    missing = [
        key for key in ["SUPABASE_URL", "SUPABASE_SECRET_KEY"]
        if not secret_value(key)
    ]
    if missing:
        hero()
        st.error("Faltam Secrets: " + ", ".join(missing))
        return False

    try:
        activity = get_activity()
    except Exception as exc:
        hero()
        st.error("Não foi possível conectar ao Supabase.")
        st.exception(exc)
        return False

    if not activity:
        hero()
        st.error(f"A atividade {ACTIVITY_CODE} ainda não foi cadastrada no Supabase.")
        return False
    return True


def clear_student_session():
    for key in list(st.session_state.keys()):
        if key.startswith("ia01_answer_") or key in {
            "ia01_student_id",
            "ia01_student_name",
            "ia01_student_ra",
            "ia01_attempt_id",
            "ia01_current_position",
        }:
            del st.session_state[key]


def first_unanswered_index(questions, responses):
    for i, question in enumerate(questions):
        if question["id"] not in responses:
            return i
    return len(questions)


def score_state(responses):
    answered = len(responses)
    correct = sum(bool(r["is_correct"]) for r in responses.values())
    xp = correct * 50
    streak = 0

    ordered = sorted(
        responses.values(),
        key=lambda row: row.get("answered_at") or "",
    )
    for response in reversed(ordered):
        if response["is_correct"]:
            streak += 1
        else:
            break
    return answered, correct, xp, streak


def earned_badges(answered):
    return [label for threshold, label in BADGES if answered >= threshold]


def student_login():
    hero()
    st.subheader("🎮 Entrar na atividade")
    st.caption("Use seu nome e RA. Seu progresso fica salvo no Supabase.")

    with st.form("ia01_login"):
        name = st.text_input("Nome completo", placeholder="Ex.: Ana Silva")
        ra = st.text_input("RA", placeholder="Digite seu RA")
        submit = st.form_submit_button(
            "Começar / continuar",
            type="primary",
            use_container_width=True,
        )

    if not submit:
        return
    if len(name.strip()) < 3:
        st.error("Informe seu nome.")
        return
    if len(normalize_ra(ra)) < 3:
        st.error("Informe um RA válido.")
        return

    try:
        student = get_or_create_student(name, ra)
        attempt = get_or_create_attempt(student["id"])
    except Exception as exc:
        st.error("Não foi possível iniciar a atividade.")
        st.exception(exc)
        return

    clear_student_session()
    st.session_state["ia01_student_id"] = student["id"]
    st.session_state["ia01_student_name"] = student["name"]
    st.session_state["ia01_student_ra"] = student["ra"]
    st.session_state["ia01_attempt_id"] = attempt["id"]

    questions = get_questions()
    responses = get_responses(attempt["id"])
    st.session_state["ia01_current_position"] = first_unanswered_index(questions, responses)
    st.rerun()


def sidebar_game(questions, responses, challenge_feedback=None):
    answered, correct, xp, streak = score_state(responses)

    st.sidebar.markdown("## 🎮 Jornada IA01")
    st.sidebar.metric("XP", xp)
    st.sidebar.metric("Sequência atual", f"{streak} ✅")
    st.sidebar.progress(answered / len(questions) if questions else 0)
    st.sidebar.caption(f"{answered}/{len(questions)} questões objetivas")

    st.sidebar.divider()
    st.sidebar.markdown("### 🏅 Conquistas")
    badges = earned_badges(answered)
    if badges:
        for badge in badges:
            st.sidebar.write(badge)
    else:
        st.sidebar.caption("A primeira conquista aparece após 2 questões.")

    if challenge_feedback:
        st.sidebar.write("🤖 **Desafio crítico concluído**")

    st.sidebar.divider()
    for level in LEVELS:
        qs = [q for q in questions if q["level"] == level]
        done = sum(q["id"] in responses for q in qs)
        st.sidebar.write(
            f"{LEVEL_ICONS[level]} **{level}** — {done}/{len(qs)}"
        )

    st.sidebar.write(
        "🤖 **Desafio final** — "
        + ("concluído" if challenge_feedback else "pendente")
    )
    st.sidebar.caption("XP e conquistas são elementos lúdicos e não substituem a avaliação acadêmica.")

    if st.sidebar.button("Sair", use_container_width=True):
        clear_student_session()
        st.rerun()


def render_question_prompt(prompt):
    """Renderiza Markdown puro e remove artefatos legados de serialização."""
    text = str(prompt or "")
    for artifact in (",[object Object],", "[object Object]", ",[object Object]"):
        text = text.replace(artifact, "")
    # Prompts da IA01 v2 são armazenados em Markdown puro, inclusive blocos ```python```.
    st.markdown(text, unsafe_allow_html=False)


def feedback_box(question, response):
    full_question = next(
        (q for q in get_questions(include_answers=True) if q["id"] == question["id"]),
        None,
    )
    if not full_question:
        return

    if response["is_correct"]:
        st.success("✅ Acertou! +50 XP")
    else:
        st.error("❌ Resposta incorreta. Use o feedback para revisar o raciocínio.")

    with st.container(border=True):
        st.markdown(f"**Sua resposta:** {response['answer']}")
        st.markdown(f"**Resposta correta:** {full_question['correct_answer']}")

    st.info("💡 " + full_question["explanation"])
    st.caption("🔒 Resposta registrada. Somente o professor pode reabrir esta questão.")


def contextual_banner(question):
    position = int(question.get("position", 0))

    if 7 <= position <= 9:
        with st.container(border=True):
            st.markdown("**🧠 IA SIMBÓLICA • SISTEMAS BASEADOS EM REGRAS**")
            st.caption(
                "Observe como regras, operadores booleanos e a ordem das condições "
                "formam um pequeno mecanismo de decisão. Essas regras foram definidas "
                "pelo programador: o sistema não as aprendeu a partir de dados."
            )
    elif 10 <= position <= 14:
        with st.container(border=True):
            st.markdown("**🤖 IA APLICADA • PREVISÕES, CONFIANÇA E REVISÃO HUMANA**")
            st.caption(
                "Use condicionais, repetição e lógica booleana para interpretar saídas "
                "de sistemas de IA, contar previsões e decidir quando uma resposta "
                "automatizada deve ser encaminhada para revisão humana."
            )
    elif question["level"] == "Muito difícil":
        with st.container(border=True):
            st.markdown("**🚀 RACIOCÍNIO AVANÇADO**")
            st.caption(
                "Analise a ordem das regras, as condições e o comportamento global do algoritmo."
            )


def question_screen(attempt_id, questions, responses):
    total = len(questions)
    idx = st.session_state.get(
        "ia01_current_position",
        first_unanswered_index(questions, responses),
    )

    if idx >= total:
        challenge_screen(attempt_id)
        return

    question = questions[idx]
    current_response = responses.get(question["id"])
    answered, _, xp, _ = score_state(responses)

    hero()
    contextual_banner(question)
    st.progress(answered / total if total else 0)

    c1, c2, c3 = st.columns([2, 1, 1])
    c1.caption(f"{LEVEL_ICONS.get(question['level'], '🎯')} Nível: **{question['level']}**")
    c2.metric("XP", xp)
    c3.metric("Progresso", f"{answered}/{total}")

    with st.container(border=True):
        st.caption(f"QUESTÃO {int(question['position']):02d} DE {total}")
        render_question_prompt(question["prompt"])

    if current_response:
        feedback_box(question, current_response)
        button_text = "Ir para o Desafio Final →" if idx == total - 1 else "Próxima questão →"
        if st.button(button_text, type="primary", use_container_width=True):
            st.session_state["ia01_current_position"] = idx + 1
            st.rerun()
        return

    with st.form(f"ia01_question_{question['id']}"):
        choice = st.radio(
            "Escolha uma alternativa",
            question["options"],
            index=None,
            key="ia01_answer_" + question["id"],
        )
        verify = st.form_submit_button(
            "Responder e receber feedback",
            type="primary",
            use_container_width=True,
        )

    if verify:
        if choice is None:
            st.warning("Escolha uma alternativa.")
            return
        try:
            save_first_response(attempt_id, question["id"], choice)
        except Exception as exc:
            st.error("Não foi possível salvar a resposta.")
            st.exception(exc)
            return
        st.rerun()


def show_ia_feedback(feedback):
    st.success("🤖 Análise formativa concluída.")
    c1, c2, c3 = st.columns(3)
    c1.metric("Nota do desafio", f"{float(feedback['total_score']):.1f}/10")
    c2.metric(
        "Compreensão + limitações",
        f"{float(feedback['logic_comprehension_score']) + float(feedback['limitation_identification_score']):.1f}/4",
    )
    c3.metric(
        "Proposta + relação com IA + clareza",
        f"{float(feedback['improvement_proposal_score']) + float(feedback['justification_score']) + float(feedback['clarity_score']):.1f}/6",
    )

    with st.expander("📊 Ver rubrica detalhada", expanded=True):
        rubric = pd.DataFrame([
            {"Critério": "Compreensão da lógica", "Nota": float(feedback["logic_comprehension_score"]), "Máximo": 2},
            {"Critério": "Identificação de limitações", "Nota": float(feedback["limitation_identification_score"]), "Máximo": 2},
            {"Critério": "Proposta de melhoria", "Nota": float(feedback["improvement_proposal_score"]), "Máximo": 2},
            {"Critério": "Compreensão da relação com IA", "Nota": float(feedback["justification_score"]), "Máximo": 2},
            {"Critério": "Clareza e justificativa", "Nota": float(feedback["clarity_score"]), "Máximo": 2},
        ])
        st.dataframe(rubric, use_container_width=True, hide_index=True)

    st.markdown("### ✅ Pontos fortes")
    for item in feedback.get("strengths") or []:
        st.write("• " + item)

    st.markdown("### 🔎 Pontos para revisar")
    for item in feedback.get("areas_to_review") or []:
        st.write("• " + item)

    guiding = feedback.get("guiding_questions") or []
    if guiding:
        st.markdown("### 💭 Perguntas para reflexão")
        for item in guiding:
            st.write("• " + item)

    st.info("**Próximo passo:** " + feedback["next_step"])
    st.write(feedback["formative_summary"])
    st.caption(
        "A nota e o feedback foram gerados automaticamente por IA e ficam disponíveis para revisão do professor."
    )


def challenge_prompt():
    st.markdown(
        """
### Situação-problema

Uma empresa desenvolveu o seguinte sistema para determinar qual oferta será apresentada a um cliente:

```python
idade = int(input("Idade: "))
renda = float(input("Renda mensal: "))
cliente_antigo = input("Cliente antigo? (sim/não): ")

if renda >= 5000:
    oferta = "Premium"
elif renda >= 3000 and cliente_antigo == "sim":
    oferta = "Especial"
elif idade < 25:
    oferta = "Jovem"
else:
    oferta = "Padrão"

print(oferta)
```

Esse programa pode ser considerado um exemplo simples de **sistema baseado em conhecimento**, pois utiliza regras estabelecidas previamente para tomar uma decisão.

**Analise criticamente o algoritmo.** Na sua resposta:

1. explique como o sistema toma a decisão;
2. identifique pelo menos **uma limitação** das regras utilizadas;
3. proponha uma melhoria no algoritmo ou nas regras;
4. explique por que sua proposta poderia produzir decisões melhores;
5. explique brevemente uma diferença entre esse sistema baseado em regras e um sistema que **aprendesse padrões utilizando dados históricos**.
"""
    )


def challenge_screen(attempt_id):
    hero()
    with st.container(border=True):
        st.caption("QUESTÃO 15 — DESAFIO")
        st.subheader("🤖 Desafio de análise crítica")
        st.caption(
            "Aqui não existe apenas uma resposta possível. A IA avaliará a coerência do seu raciocínio e devolverá feedback formativo."
        )

    challenge_prompt()

    submission = get_ia_challenge_submission(attempt_id)
    feedback = get_ia_challenge_feedback(attempt_id)

    if not submission:
        st.info(
            "Seu nome e RA não são enviados para a análise da IA. Apenas o conteúdo acadêmico da resposta é avaliado."
        )
        with st.form("ia01_final_challenge"):
            analysis_text = st.text_area(
                "Sua análise crítica",
                height=300,
                placeholder=(
                    "Explique a lógica do programa, identifique uma limitação, "
                    "proponha uma melhoria e justifique sua escolha."
                ),
            )
            proposed_code = st.text_area(
                "Código ou regras propostas (opcional)",
                height=180,
                placeholder=(
                    "Você pode escrever apenas o trecho que alteraria ou descrever as novas regras."
                ),
            )
            send = st.form_submit_button(
                "Enviar desafio para análise",
                type="primary",
                use_container_width=True,
            )

        if send:
            if len(analysis_text.strip()) < 120:
                st.warning("Desenvolva um pouco mais sua análise antes de enviar.")
                return
            if len(analysis_text) > 8000 or len(proposed_code) > 6000:
                st.warning("A resposta ultrapassa o limite de tamanho da atividade.")
                return

            try:
                submission = save_ia_challenge_submission(
                    attempt_id,
                    analysis_text,
                    proposed_code,
                )
            except Exception as exc:
                st.error("Não foi possível salvar o desafio.")
                st.exception(exc)
                return

            if not openai_is_configured():
                st.warning(
                    "Sua resposta foi salva, mas a análise por IA ainda não está configurada."
                )
                st.rerun()

            try:
                with st.spinner("Analisando seu raciocínio..."):
                    parsed, model, response_id, total_score = evaluate_ia_challenge(submission)
                    save_ia_challenge_feedback(
                        attempt_id,
                        parsed,
                        model,
                        response_id,
                        total_score,
                    )
                st.rerun()
            except Exception as exc:
                st.error(
                    "Sua resposta foi salva, mas a análise da IA não foi concluída. "
                    "Você poderá tentar gerar o feedback novamente."
                )
                st.caption(str(exc))
        return

    st.markdown("### 📄 Resposta enviada")
    st.write(submission["analysis_text"])
    if submission.get("proposed_code"):
        with st.expander("Código ou regras propostas"):
            st.code(submission["proposed_code"], language="python")

    if not feedback:
        st.warning("Sua resposta está salva, mas o feedback da IA ainda não foi gerado.")
        if not openai_is_configured():
            st.error("OPENAI_API_KEY não está configurada nos Secrets.")
            return

        if st.button("🤖 Gerar feedback agora", type="primary", use_container_width=True):
            try:
                with st.spinner("Analisando seu raciocínio..."):
                    parsed, model, response_id, total_score = evaluate_ia_challenge(submission)
                    save_ia_challenge_feedback(
                        attempt_id,
                        parsed,
                        model,
                        response_id,
                        total_score,
                    )
                st.rerun()
            except Exception as exc:
                st.error("Não foi possível gerar o feedback agora.")
                st.caption(str(exc))
        return

    show_ia_feedback(feedback)
    st.divider()
    if st.button("🏁 Finalizar atividade", type="primary", use_container_width=True):
        try:
            finalize_attempt(attempt_id)
        except Exception as exc:
            st.error(str(exc))
            return
        st.rerun()


def student_results(attempt_id, responses):
    questions = get_questions(include_answers=True)
    feedback = get_ia_challenge_feedback(attempt_id)
    answered, correct, xp, _ = score_state(responses)
    objective_pct = 100 * correct / len(questions) if questions else 0

    hero()
    st.success("🏆 Atividade concluída!")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Objetivas", f"{correct}/{len(questions)}")
    c2.metric("Aproveitamento", f"{objective_pct:.0f}%")
    c3.metric("XP", xp)
    c4.metric(
        "Desafio",
        f"{float(feedback['total_score']):.1f}/10" if feedback else "—",
    )

    st.subheader("🏅 Conquistas")
    badges = earned_badges(answered)
    if feedback:
        badges += ["🤖 Analista crítico de IA"]
    if badges:
        cols = st.columns(min(3, len(badges)))
        for i, badge in enumerate(badges):
            cols[i % len(cols)].markdown(
                f'<div class="badgebox">{badge}</div>',
                unsafe_allow_html=True,
            )

    rows = []
    for level in LEVELS:
        qs = [q for q in questions if q["level"] == level]
        if not qs:
            continue
        hits = sum(bool(responses.get(q["id"], {}).get("is_correct", False)) for q in qs)
        rows.append({
            "Nível": level,
            "Acertos": hits,
            "Questões": len(qs),
            "Aproveitamento": f"{100 * hits / len(qs):.0f}%",
        })

    st.subheader("📊 Desempenho nas objetivas")
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if feedback:
        st.subheader("🤖 Avaliação do desafio")
        show_ia_feedback(feedback)

    with st.expander("🔍 Revisar todas as questões objetivas"):
        for question in questions:
            response = responses.get(question["id"])
            icon = "✅" if response and response["is_correct"] else "❌"
            st.markdown(
                f"**{icon} Questão {int(question['position']):02d} — {question['level']}**"
            )
            render_question_prompt(question["prompt"])
            st.write("**Sua resposta:** " + (response["answer"] if response else "—"))
            st.write("**Resposta correta:** " + question["correct_answer"])
            st.caption(question["explanation"])

            history = get_response_history(attempt_id, question["id"])
            if history:
                st.caption(
                    f"Esta questão possui {len(history)} resposta(s) anterior(es) arquivada(s) após reabertura pelo professor."
                )
            st.divider()


def student_app():
    if "ia01_attempt_id" not in st.session_state:
        student_login()
        return

    attempt_id = st.session_state["ia01_attempt_id"]
    attempt = get_attempt(attempt_id)
    if not attempt:
        clear_student_session()
        st.rerun()

    questions = get_questions()
    responses = get_responses(attempt_id)
    challenge_feedback = get_ia_challenge_feedback(attempt_id)
    sidebar_game(questions, responses, challenge_feedback)

    if attempt.get("submitted_at"):
        student_results(attempt_id, responses)
        return

    first_pending = first_unanswered_index(questions, responses)
    current = st.session_state.get("ia01_current_position", first_pending)

    if first_pending < len(questions):
        if (
            current >= len(questions)
            or (questions[current]["id"] in responses and first_pending < current)
        ):
            st.session_state["ia01_current_position"] = first_pending

    question_screen(attempt_id, questions, responses)


# ============================================================
# PROFESSOR
# ============================================================

def teacher_login():
    hero()
    st.subheader("👩‍🏫 Painel do professor")
    password = secret_value("TEACHER_PASSWORD")
    if not password:
        st.error("Defina TEACHER_PASSWORD nos Secrets do Streamlit.")
        return

    with st.form("ia01_teacher_login"):
        typed = st.text_input("Senha", type="password")
        submit = st.form_submit_button(
            "Acessar painel",
            type="primary",
            use_container_width=True,
        )

    if submit:
        if hmac.compare_digest(str(typed), password):
            st.session_state["ia01_teacher"] = True
            st.rerun()
        else:
            st.error("Senha incorreta.")


def build_teacher_data():
    students, attempts, responses, questions, challenges, ai_feedback = teacher_dataset()
    sdf = pd.DataFrame(students)
    adf = pd.DataFrame(attempts)
    rdf = pd.DataFrame(responses)
    qdf = pd.DataFrame(questions)
    cdf = pd.DataFrame(challenges)
    fdf = pd.DataFrame(ai_feedback)

    if adf.empty:
        return sdf, adf, rdf, qdf, cdf, fdf, pd.DataFrame()

    student_map = (
        sdf.set_index("id")[["name", "ra"]].to_dict("index")
        if not sdf.empty else {}
    )
    response_counts = rdf.groupby("attempt_id").size().to_dict() if not rdf.empty else {}
    correct_counts = rdf.groupby("attempt_id")["is_correct"].sum().to_dict() if not rdf.empty else {}
    challenge_map = cdf.set_index("attempt_id").to_dict("index") if not cdf.empty else {}
    feedback_map = fdf.set_index("attempt_id").to_dict("index") if not fdf.empty else {}
    total_questions = len(qdf)

    rows = []
    for attempt in attempts:
        student = student_map.get(attempt["student_id"], {"name": "—", "ra": "—"})
        answered = int(response_counts.get(attempt["id"], 0))
        correct = int(correct_counts.get(attempt["id"], 0))
        feedback = feedback_map.get(attempt["id"])
        rows.append({
            "attempt_id": attempt["id"],
            "Nome": student["name"],
            "RA": student["ra"],
            "Respondidas": answered,
            "Acertos": correct,
            "Aproveitamento (%)": round(100 * correct / total_questions, 1) if total_questions else 0,
            "XP": correct * 50,
            "Desafio": (
                "Avaliado" if feedback
                else ("Enviado" if attempt["id"] in challenge_map else "Pendente")
            ),
            "Nota Desafio": float(feedback["total_score"]) if feedback else None,
            "Status": "Finalizado" if attempt.get("submitted_at") else "Em andamento",
            "Última atualização": attempt.get("updated_at"),
        })

    return sdf, adf, rdf, qdf, cdf, fdf, pd.DataFrame(rows)


def student_detail_panel(summary, qdf, rdf, cdf, fdf):
    attempt_ids = summary["attempt_id"].tolist()
    labels = {
        row["attempt_id"]: f"{row['Nome']} — RA {row['RA']}"
        for _, row in summary.iterrows()
    }
    attempt_id = st.selectbox(
        "Selecione um estudante",
        attempt_ids,
        format_func=lambda value: labels[value],
        key="ia01_student_detail",
    )
    row = summary[summary["attempt_id"] == attempt_id].iloc[0]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Respondidas", f"{int(row['Respondidas'])}/{len(qdf)}")
    c2.metric("Acertos", int(row["Acertos"]))
    c3.metric("XP", int(row["XP"]))
    c4.metric(
        "Nota desafio",
        f"{row['Nota Desafio']:.1f}/10" if pd.notna(row["Nota Desafio"]) else "—",
    )

    student_responses = (
        rdf[rdf["attempt_id"] == attempt_id].copy()
        if not rdf.empty else pd.DataFrame()
    )
    response_map = (
        student_responses.set_index("question_id").to_dict("index")
        if not student_responses.empty else {}
    )

    detail = []
    for _, question in qdf.sort_values("position").iterrows():
        response = response_map.get(question["id"])
        detail.append({
            "#": int(question["position"]),
            "Nível": question["level"],
            "Questão": question["prompt"],
            "Resposta": response["answer"] if response else "—",
            "Correta": question["correct_answer"],
            "Resultado": (
                "Correta" if response and bool(response["is_correct"])
                else ("Incorreta" if response else "Não respondida")
            ),
        })
    st.dataframe(pd.DataFrame(detail), use_container_width=True, hide_index=True)

    challenge_rows = cdf[cdf["attempt_id"] == attempt_id] if not cdf.empty else pd.DataFrame()
    feedback_rows = fdf[fdf["attempt_id"] == attempt_id] if not fdf.empty else pd.DataFrame()

    st.subheader("🤖 Desafio final")
    if challenge_rows.empty:
        st.info("Ainda não enviado.")
    else:
        challenge = challenge_rows.iloc[0]
        st.write(challenge["analysis_text"])
        if challenge.get("proposed_code"):
            with st.expander("Código ou regras propostas"):
                st.code(challenge["proposed_code"], language="python")
        if not feedback_rows.empty:
            show_ia_feedback(feedback_rows.iloc[0].to_dict())

    history = get_ia_challenge_history(attempt_id)
    if history:
        with st.expander(f"🗂️ Histórico do desafio ({len(history)})"):
            for i, item in enumerate(history, 1):
                st.markdown(f"**Submissão anterior {i}**")
                st.write(item["analysis_text"])
                snapshot = item.get("feedback_snapshot") or {}
                if snapshot:
                    st.write("**Nota anterior:** " + str(snapshot.get("total_score", "—")) + "/10")
                st.caption("Motivo da reabertura: " + (item.get("reopen_reason") or "Não informado"))
                st.divider()


def reopen_panel(summary, qdf, rdf):
    st.subheader("🔓 Reabrir atividade")
    attempt_ids = summary["attempt_id"].tolist()
    labels = {
        row["attempt_id"]: f"{row['Nome']} — RA {row['RA']}"
        for _, row in summary.iterrows()
    }
    attempt_id = st.selectbox(
        "Estudante",
        attempt_ids,
        format_func=lambda value: labels[value],
        key="ia01_reopen_student",
    )

    current_responses = (
        rdf[rdf["attempt_id"] == attempt_id]
        if not rdf.empty else pd.DataFrame()
    )
    answered_count = len(current_responses)
    st.info(f"Este estudante possui {answered_count} resposta(s) objetiva(s) registrada(s).")

    reason = st.text_input(
        "Motivo da reabertura",
        placeholder="Ex.: professor autorizou nova tentativa",
        key="ia01_reopen_all_reason",
    )
    confirm = st.checkbox(
        "Confirmo que desejo reabrir todas as questões objetivas deste estudante.",
        key="ia01_confirm_reopen_all",
    )
    if st.button(
        "🔓 Reabrir todas as 14 questões objetivas",
        type="primary",
        use_container_width=True,
        disabled=not confirm or answered_count == 0,
    ):
        try:
            reopen_all_objective_questions(attempt_id, reason)
            st.success("Questões reabertas. As respostas anteriores foram preservadas no histórico.")
            st.rerun()
        except Exception as exc:
            st.error("Não foi possível reabrir as questões.")
            st.caption(str(exc))

    st.divider()
    with st.expander("Reabrir apenas uma questão específica"):
        responded_ids = set(current_responses["question_id"].tolist()) if not current_responses.empty else set()
        available = qdf[qdf["id"].isin(responded_ids)].sort_values("position")
        if available.empty:
            st.info("Não há questões respondidas para reabrir.")
        else:
            qids = available["id"].tolist()
            qlabels = {
                row["id"]: f"Q{int(row['position']):02d} — {row['level']}"
                for _, row in available.iterrows()
            }
            question_id = st.selectbox(
                "Questão objetiva",
                qids,
                format_func=lambda value: qlabels[value],
                key="ia01_reopen_single_question",
            )
            single_reason = st.text_input(
                "Motivo da reabertura desta questão",
                key="ia01_reopen_single_reason",
            )
            if st.button("Reabrir somente esta questão", use_container_width=True):
                try:
                    reopen_objective_question(attempt_id, question_id, single_reason)
                    st.success("Questão reaberta. A resposta anterior foi preservada no histórico.")
                    st.rerun()
                except Exception as exc:
                    st.error("Não foi possível reabrir a questão.")
                    st.caption(str(exc))

    st.divider()
    st.markdown("#### 🤖 Desafio final")
    final_reason = st.text_input(
        "Motivo para reabrir o desafio",
        placeholder="Ex.: professor autorizou nova submissão",
        key="ia01_final_reopen_reason",
    )
    final_confirm = st.checkbox(
        "Confirmo que desejo reabrir o desafio final.",
        key="ia01_confirm_reopen_final",
    )
    if st.button(
        "🔓 Reabrir desafio final",
        use_container_width=True,
        disabled=not final_confirm,
    ):
        try:
            reopen_ia_challenge(attempt_id, final_reason)
            st.success("Desafio reaberto. A submissão e o feedback anteriores foram preservados.")
            st.rerun()
        except Exception as exc:
            st.error("Não foi possível reabrir o desafio.")
            st.caption(str(exc))


def teacher_dashboard():
    sdf, adf, rdf, qdf, cdf, fdf, summary = build_teacher_data()
    if summary.empty:
        st.info("Nenhum estudante iniciou a IA01 ainda.")
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Estudantes", len(summary))
    c2.metric("Finalizados", int((summary["Status"] == "Finalizado").sum()))
    c3.metric("Média objetiva", f"{summary['Aproveitamento (%)'].mean():.1f}%")
    challenge_scores = summary["Nota Desafio"].dropna()
    c4.metric(
        "Média desafio",
        f"{challenge_scores.mean():.1f}/10" if not challenge_scores.empty else "—",
    )

    tab1, tab2, tab3, tab4 = st.tabs(["Turma", "Questões", "Estudante", "Reabrir"])

    with tab1:
        st.dataframe(
            summary[[
                "Nome", "RA", "Respondidas", "Acertos", "Aproveitamento (%)",
                "XP", "Desafio", "Nota Desafio", "Status", "Última atualização",
            ]],
            use_container_width=True,
            hide_index=True,
        )
        st.download_button(
            "Baixar resumo da turma (.csv)",
            summary.drop(columns=["attempt_id"]).to_csv(index=False).encode("utf-8-sig"),
            "ia01_resumo_turma.csv",
            "text/csv",
            use_container_width=True,
        )

    with tab2:
        base = qdf[["id", "position", "level", "prompt"]].rename(columns={
            "id": "question_id",
            "position": "#",
            "level": "Nível",
            "prompt": "Questão",
        })
        if rdf.empty:
            base["Respostas"] = 0
            base["Acertos"] = 0
        else:
            aggregate = rdf.groupby("question_id", as_index=False).agg(
                Respostas=("question_id", "count"),
                Acertos=("is_correct", "sum"),
            )
            base = base.merge(aggregate, on="question_id", how="left")
            base[["Respostas", "Acertos"]] = base[["Respostas", "Acertos"]].fillna(0).astype(int)

        base["Aproveitamento (%)"] = base.apply(
            lambda row: round(100 * row["Acertos"] / row["Respostas"], 1)
            if row["Respostas"] else 0.0,
            axis=1,
        )
        st.dataframe(base.sort_values("#"), use_container_width=True, hide_index=True)

        attempted = base[base["Respostas"] > 0]
        if not attempted.empty:
            st.subheader("🔎 Menor aproveitamento")
            st.dataframe(
                attempted.sort_values(
                    ["Aproveitamento (%)", "Respostas"],
                    ascending=[True, False],
                ).head(5)[["#", "Nível", "Questão", "Respostas", "Aproveitamento (%)"]],
                use_container_width=True,
                hide_index=True,
            )

    with tab3:
        student_detail_panel(summary, qdf, rdf, cdf, fdf)

    with tab4:
        reopen_panel(summary, qdf, rdf)


def teacher_app():
    if not st.session_state.get("ia01_teacher", False):
        teacher_login()
        return

    hero()
    left, right = st.columns([4, 1])
    left.markdown("### 👩‍🏫 Painel — IA01")
    left.caption("Use o botão de atualização do navegador ou interaja com o painel para atualizar os dados.")

    if right.button("Sair", use_container_width=True):
        st.session_state["ia01_teacher"] = False
        st.rerun()

    teacher_dashboard()


if not db_ready():
    st.stop()

with st.sidebar:
    st.markdown("## Navegação")
    role = st.radio("Acesso", ["Aluno", "Professor"])
    st.caption("IA01 • Python e Lógica para IA")

if role == "Aluno":
    student_app()
else:
    teacher_app()
