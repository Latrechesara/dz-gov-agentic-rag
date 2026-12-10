import os
from typing import Literal, TypedDict
from dotenv import load_dotenv
from langgraph.graph import END, StateGraph
from openai import OpenAI
from pydantic import BaseModel, Field
from src.tools.search_joradp import search_joradp

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
CHAT_MODEL = os.getenv("CHAT_MODEL", "gpt-4o-mini")
DEFAULT_MAX_RETRIES = 2


class QueryPlan(BaseModel):
    search_query: str = Field(description="Clean French or Arabic search query for JORADP")
    ministry: str | None = Field(default=None, description="Ministry filter if explicitly mentioned")
    section: str | None = Field(
        default=None,
        description="One of: sommaire, decrets, decisions_individuelles, arretes_et_avis, or null",
    )
    issue_date: str | None = Field(default=None, description="YYYY-MM-DD date if specified")


class RetrievalAssessment(BaseModel):
    is_sufficient: bool = Field(
        description="True if retrieved chunks contain enough specific legal/regulatory info to answer the question"
    )
    critique: str = Field(
        description="Short explanation of what is missing or why filters/query should change"
    )


class AgentState(TypedDict):
    question: str
    mode: Literal["simple", "agent"]
    max_retries: int
    plan: dict
    documents: list[dict]
    answer: str
    attempt: int
    queries_tried: list[str]
    is_sufficient: bool
    critique: str


def _merge_docs(existing: list[dict], incoming: list[dict]) -> list[dict]:
    seen = {
        (d.get("doc_id"), d.get("chunk_index"))
        for d in existing
        if d.get("doc_id") is not None or d.get("chunk_index") is not None
    }
    merged = list(existing)
    for doc in incoming:
        key = (doc.get("doc_id"), doc.get("chunk_index"))
        if key not in seen:
            seen.add(key)
            merged.append(doc)
    return merged


def analyze_query(state: AgentState) -> dict:
    mode = state.get("mode", "agent")
    max_retries = state.get("max_retries", DEFAULT_MAX_RETRIES)

    completion = client.beta.chat.completions.parse(
        model=CHAT_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You extract structured search filters for Algerian Journal Officiel (JORADP) queries. "
                    "Only populate ministry, section, or issue_date when clearly implied by the user."
                ),
            },
            {"role": "user", "content": state["question"]},
        ],
        response_format=QueryPlan,
    )
    plan_dict = completion.choices[0].message.parsed.model_dump()
    return {
        "mode": mode,
        "max_retries": max_retries,
        "plan": plan_dict,
        "documents": [],
        "attempt": 0,
        "queries_tried": [plan_dict["search_query"]],
        "is_sufficient": False,
        "critique": "",
    }


def retrieve(state: AgentState) -> dict:
    plan = state["plan"]
    attempt = state.get("attempt", 0) + 1

    docs = search_joradp(
        query=plan["search_query"],
        ministry=plan.get("ministry"),
        section=plan.get("section"),
        issue_date=plan.get("issue_date"),
        top_k=5,
    )
    if not docs and any(plan.get(k) for k in ("ministry", "section", "issue_date")):
        docs = search_joradp(query=plan["search_query"], top_k=5)

    combined = _merge_docs(state.get("documents", []), docs)
    return {
        "documents": combined,
        "attempt": attempt,
    }


def evaluate_retrieval(state: AgentState) -> dict:
    if state.get("mode", "agent") == "simple":
        return {
            "is_sufficient": bool(state.get("documents")),
            "critique": "Simple RAG mode (single retrieval pass).",
        }

    docs = state.get("documents", [])
    if not docs:
        return {
            "is_sufficient": False,
            "critique": "Aucun document récupéré ; élargir la requête ou supprimer les filtres.",
        }

    snippets = "\n\n".join(
        f"[{d.get('source_file')} | {d.get('issue_date')} | {d.get('article_ref') or 'sans article'} | chunk {d.get('chunk_index')}] "
        f"{d.get('content', '')[:600]}"
        for d in docs[:5]
    )

    completion = client.beta.chat.completions.parse(
        model=CHAT_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "Tu évalues si les extraits JORADP récupérés contiennent suffisamment d'informations "
                    "précises pour répondre à la question posée. Sois exigeant sur les chiffres, délais, "
                    "conditions ou entités demandées."
                ),
            },
            {
                "role": "user",
                "content": f"Question : {state['question']}\n\nExtraits :\n{snippets}",
            },
        ],
        response_format=RetrievalAssessment,
    )
    assessment = completion.choices[0].message.parsed
    return {
        "is_sufficient": assessment.is_sufficient,
        "critique": assessment.critique,
    }


def refine_query(state: AgentState) -> dict:
    current_plan = state["plan"]
    tried = state.get("queries_tried", [])

    completion = client.beta.chat.completions.parse(
        model=CHAT_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "La première recherche JORADP n'a pas donné des résultats assez complets. "
                    "Propose un nouveau QueryPlan avec une requête reformulée (termes juridiques/administratifs "
                    "plus larges ou plus précis) et relâche les filtres (ministry, section, issue_date) "
                    "s'ils semblent trop restrictifs. Ne répète pas une requête déjà testée."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Question : {state['question']}\n"
                    f"Plan précédent : {current_plan}\n"
                    f"Requêtes déjà essayées : {tried}\n"
                    f"Diagnostic : {state.get('critique', '')}"
                ),
            },
        ],
        response_format=QueryPlan,
    )
    new_plan = completion.choices[0].message.parsed.model_dump()
    updated_tried = list(tried)
    if new_plan["search_query"] not in updated_tried:
        updated_tried.append(new_plan["search_query"])

    return {
        "plan": new_plan,
        "queries_tried": updated_tried,
    }


def route_after_eval(state: AgentState) -> str:
    if state.get("mode", "agent") == "simple":
        return "generate"
    if state.get("is_sufficient"):
        return "generate"
    if state.get("attempt", 0) >= state.get("max_retries", DEFAULT_MAX_RETRIES):
        return "generate"
    return "refine_query"


def generate(state: AgentState) -> dict:
    docs = state.get("documents", [])
    if not docs:
        return {
            "answer": "Aucun texte correspondant n'a été trouvé dans les numéros du Journal Officiel indexés."
        }

    context_blocks = []
    for doc in docs:
        article_info = doc.get("article_ref") or f"chunk {doc.get('chunk_index')}"
        header = (
            f"Source: {doc.get('source_file')} | Date: {doc.get('issue_date')} | "
            f"Réf: {article_info} | Section: {doc.get('section')} | Ministère: {doc.get('ministry')}"
        )
        context_blocks.append(f"[{header}]\n{doc.get('content', '')}")

    context_str = "\n\n---\n\n".join(context_blocks)

    response = client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "Tu es un assistant juridique spécialisé dans le Journal Officiel de la République "
                    "Algérienne (JORADP). Réponds uniquement à partir des extraits fournis. "
                    "Cite systématiquement le fichier source (ex: F2026084.pdf), la date et la référence "
                    "d'article ou de chunk fournie dans l'en-tête (ex: Article 1er ou chunk 59). "
                    "Ne mentionne jamais de numéro de page et n'écris jamais '[Page X]'. "
                    "Si une information n'est pas présente dans les extraits, indique-le clairement sans inventer."
                ),
            },
            {
                "role": "user",
                "content": f"Contexte :\n{context_str}\n\nQuestion : {state['question']}",
            },
        ],
        temperature=0.0,
    )
    answer_text = response.choices[0].message.content or ""
    return {"answer": answer_text}


def build_graph():
    workflow = StateGraph(AgentState)
    workflow.add_node("analyze_query", analyze_query)
    workflow.add_node("retrieve", retrieve)
    workflow.add_node("evaluate_retrieval", evaluate_retrieval)
    workflow.add_node("refine_query", refine_query)
    workflow.add_node("generate", generate)

    workflow.set_entry_point("analyze_query")
    workflow.add_edge("analyze_query", "retrieve")
    workflow.add_edge("retrieve", "evaluate_retrieval")
    workflow.add_conditional_edges(
        "evaluate_retrieval",
        route_after_eval,
        {
            "refine_query": "refine_query",
            "generate": "generate",
        },
    )
    workflow.add_edge("refine_query", "retrieve")
    workflow.add_edge("generate", END)

    return workflow.compile()


if __name__ == "__main__":
    app = build_graph()
    question = "Quels sont les délais d'examen des études de danger pour les projets AAPI ?"

    for mode in ("simple", "agent"):
        result = app.invoke({"question": question, "mode": mode, "max_retries": 2})
        print(f"=== MODE: {mode.upper()} ===")
        print(
            f"Attempts: {result['attempt']} | Sufficient: {result['is_sufficient']} | "
            f"Docs: {len(result['documents'])}"
        )
        print(f"Queries tried: {result['queries_tried']}")
        print(result["answer"])
        print()