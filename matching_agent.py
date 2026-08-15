"""
matching_agent.py
-------------------
Part A: Agentic Profile Matching, built with LangGraph.

Wraps Milestone 1 (fs_tools.py) and Milestone 2 (resume_rag.py /
job_matcher.py) in a stateful, multi-turn conversational agent that can:

  - Parse a job description and extract must-have/nice-to-have requirements
  - Run a 3-round screening (semantic search -> deep re-rank -> report)
  - Compare candidates head-to-head
  - Explain why one candidate ranked above another
  - Generate interview questions for a candidate
  - Take follow-up feedback and refine the search, without starting over

Agent state
-----------
AgentState tracks: conversation history, the job description and its
parsed requirements, the current candidate shortlist (with reasoning),
which screening round we're in, and the last classified user intent.
This is what "Track conversation history / Maintain job requirements
understanding / Store candidate shortlist and reasoning" (brief's Agent
State Design section) map to concretely.

Graph workflow
--------------
    START -> classify_intent -+-> parse_jd -> extract_requirements
                               |      -> search_resumes -> rank_candidates
                               |      -> generate_report -> human_feedback -> END
                               |
                               +-> compare_node -------> human_feedback -> END
                               +-> explain_node -------> human_feedback -> END
                               +-> interview_node -----> human_feedback -> END
                               +-> END (user said "quit")

See STATE_DIAGRAM.md for the visual version of this graph.

Design note on the "Human Feedback Loop": each user message is a fresh
`graph.invoke()` call against the same checkpointed thread. `classify_intent`
re-reads the accumulated state every turn, so a follow-up like "actually,
require 3+ years instead" re-enters the pipeline at `parse_jd` with the
existing shortlist/requirements as context, rather than starting cold.
That's the loop the brief's diagram shows -- realized across turns via the
checkpointer rather than a single blocking call, which is what keeps the
CLI responsive and each step independently testable.

Usage:
    python matching_agent.py
"""

import os
import sys
import uuid
from typing import Annotated, TypedDict
import operator

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

import fs_tools
import resume_rag
import job_matcher
import agent_tools as tools

DB_DIR = "chroma_db"


# ---------------------------------------------------------------------------
# Agent State
# ---------------------------------------------------------------------------
class AgentState(TypedDict):
    # Track conversation history (each item: {"role": "user"/"assistant", "content": str})
    messages: Annotated[list, operator.add]

    # Maintain job requirements understanding
    job_description: str
    requirements: dict  # {"must_have": [...], "nice_to_have": [...], "critical_skills": [...]}
    must_have_filters: list  # flattened "N+ years X" style strings passed to job_matcher

    # Store candidate shortlist and reasoning
    shortlist: list  # list of candidate dicts (see rank_candidates_node)
    report: str

    # Bookkeeping
    screening_round: int  # 1 = initial search, 2 = deep rank, 3 = final report
    last_intent: dict


def new_state(job_description: str = "") -> AgentState:
    return {
        "messages": [],
        "job_description": job_description,
        "requirements": {},
        "must_have_filters": [],
        "shortlist": [],
        "report": "",
        "screening_round": 0,
        "last_intent": {},
    }


# ---------------------------------------------------------------------------
# Graph nodes
# ---------------------------------------------------------------------------
def classify_intent_node(state: AgentState) -> dict:
    """Entry point every turn: read the latest human message and decide
    which branch of the graph handles it."""
    last_message = state["messages"][-1]["content"] if state["messages"] else ""
    intent = tools.parse_user_intent(last_message, shortlist=state["shortlist"])
    return {"last_intent": intent}


def parse_jd_node(state: AgentState) -> dict:
    """
    Parse JD: either a brand-new job description, or a refinement layered
    onto the existing one.

    For refinements, we rebuild a clean "Requirements:" block from the
    *already-parsed* structured requirements (state["requirements"]) plus
    whatever the new message added, rather than naively appending raw text
    onto the previous JD string. Naive concatenation is fragile here: the
    previous JD's own "Nice to have:" section would still be the last
    section header in the text, so any freshly appended requirement lines
    would get mis-classified as nice-to-haves by extract_requirements_node
    on the next pass instead of must-haves.
    """
    intent = state["last_intent"]
    prior_reqs = state.get("requirements") or {}

    if intent["type"] == "new_search":
        base_text = intent["raw"]

        # If it already reads like a full JD (has its own "Requirements:"
        # section), use it as-is -- extract_requirements_node parses it
        # directly. Otherwise this is a short natural-language ask like
        # "find me candidates with React and 3+ years" -- wrap it in a
        # minimal structured block so downstream parsing has real bullets
        # to work with instead of dropping the years/skills constraints.
        if "requirements:" in base_text.lower():
            return {"job_description": base_text, "screening_round": 1}

        must = []
        if intent.get("min_years"):
            must.append(f"{intent['min_years']}+ years experience")
        must.extend(intent.get("skills", []))
        jd_text = base_text
        if must:
            jd_text += "\n\nRequirements:\n" + "\n".join(f"- {m}" for m in must)
        return {"job_description": jd_text, "screening_round": 1}

    # --- refine: merge new asks into the prior structured requirements ---
    new_must = list(prior_reqs.get("must_have", []))
    if intent.get("min_years"):
        new_must.append(f"{intent['min_years']}+ years experience")
    for skill in intent.get("skills", []):
        if not any(skill.lower() in m.lower() for m in new_must):
            new_must.append(skill)

    nice_to_have = prior_reqs.get("nice_to_have", [])
    # Base summary = everything before the first "Requirements:" heading
    # in the current job_description, i.e. the free-text JD intro/role
    # description without any previously-parsed bullet sections.
    base_summary = state["job_description"].split("Requirements:")[0].strip()

    jd_text = base_summary + "\n\nRequirements:\n" + "\n".join(f"- {m}" for m in new_must)
    if nice_to_have:
        jd_text += "\n\nNice to have: " + ", ".join(nice_to_have)

    return {"job_description": jd_text, "screening_round": 1}


def extract_requirements_node(state: AgentState) -> dict:
    """Extract must-have vs. nice-to-have requirements from the JD."""
    reqs = tools.extract_requirements(state["job_description"])

    # Any must-have bullet mentioning a "N years" figure becomes a hard
    # filter passed to job_matcher.match_resumes(). job_matcher.parse_must_haves()
    # matches the skill against its own KNOWN_SKILLS vocabulary (not by
    # naively grabbing trailing words), so bullets like "5+ years Python
    # experience" and years-only bullets like "5+ years experience" both
    # parse correctly -- see job_matcher.py's parse_must_haves docstring.
    must_have_filters = [item for item in reqs["must_have"] if job_matcher.MUST_HAVE_YEARS_RE.search(item)]
    return {"requirements": reqs, "must_have_filters": must_have_filters}


def search_resumes_node(state: AgentState) -> dict:
    """Round 1: initial semantic + hybrid search across all resumes,
    returning the top-K (K=10) candidates."""
    result = job_matcher.match_resumes(
        state["job_description"],
        must_haves=state["must_have_filters"],
        db_dir=DB_DIR,
        top_k=10,
    )

    shortlist = []
    for i, match in enumerate(result["top_matches"], start=1):
        shortlist.append(
            {
                "candidate_id": f"C{i}",
                "candidate_name": match["candidate_name"],
                "resume_path": match["resume_path"],
                "match_score": match["match_score"],
                "matched_skills": match["matched_skills"],
                "relevant_excerpts": match["relevant_excerpts"],
                "reasoning": match["reasoning"],
            }
        )
    return {"shortlist": shortlist, "screening_round": 1}


def rank_candidates_node(state: AgentState) -> dict:
    """Round 2: deep analysis of the top candidates -- enrich each with
    full metadata (experience years, education) pulled straight from the
    resume file via Milestone 1/2 tools, for a more informed final rank."""
    enriched = []
    for c in state["shortlist"]:
        read_result = fs_tools.read_file(c["resume_path"])
        if read_result["success"]:
            chunks = resume_rag.chunk_resume(read_result["content"])
            meta = resume_rag.extract_metadata(read_result["content"], chunks, c["resume_path"])
            c = {
                **c,
                "experience_years": meta["experience_years"],
                "education": meta["education"],
                "all_skills": meta["skills"],
            }
        else:
            c = {**c, "experience_years": None, "education": None, "all_skills": []}
        enriched.append(c)

    # Re-sort: match_score stays primary, experience_years is the tiebreaker
    enriched.sort(key=lambda c: (-c["match_score"], -(c.get("experience_years") or 0)))
    return {"shortlist": enriched, "screening_round": 2}


def generate_report_node(state: AgentState) -> dict:
    """Round 3: build the explainability report -- strengths/gaps per
    candidate, improvement suggestions for borderline scorers, and an
    overall hire-lean recommendation for the top few."""
    shortlist = state["shortlist"]
    requirements = state["requirements"]
    must_have = requirements.get("must_have", [])

    lines = [f"Screening report -- {len(shortlist)} candidate(s) matched.\n"]

    for c in shortlist:
        lines.append(f"{c['candidate_id']} - {c['candidate_name']} (score: {c['match_score']}/100)")
        if c.get("matched_skills"):
            lines.append(f"  Strengths: {', '.join(c['matched_skills'])}")

        # Check each must-have requirement properly: a "5+ years
        # experience" style requirement is a years check against the
        # candidate's actual experience_years, not a skill-name match --
        # naively string-matching it against matched_skills would flag a
        # 6-year candidate as having a "gap" on "5+ years experience"
        # just because that phrase isn't literally a skill name.
        parsed_musts = job_matcher.parse_must_haves(must_have)
        skills_lower = {s.lower() for s in c.get("all_skills", []) or c.get("matched_skills", [])}
        gaps = []
        for req, parsed in zip(must_have, parsed_musts):
            skill_ok = (parsed["skill"] in skills_lower) if parsed["skill"] else True
            years_ok = (
                (c.get("experience_years") or 0) >= parsed["min_years"]
                if parsed["min_years"] is not None else True
            )
            if not (skill_ok and years_ok):
                gaps.append(req)

        if gaps:
            lines.append(f"  Gaps vs. must-haves: {'; '.join(gaps)}")

        if 60 <= c["match_score"] < 80:
            lines.append(
                f"  Borderline candidate -- consider a screening call focused on: "
                f"{gaps[0] if gaps else 'confirming depth on ' + (c['matched_skills'][0] if c['matched_skills'] else 'core skills')}."
            )

        recommendation = (
            "Strong hire lean" if c["match_score"] >= 85
            else "Worth interviewing" if c["match_score"] >= 60
            else "Likely not a fit"
        )
        lines.append(f"  Recommendation: {recommendation}")
        lines.append("")

    report = "\n".join(lines)
    assistant_message = {"role": "assistant", "content": report}
    return {"report": report, "screening_round": 3, "messages": [assistant_message]}


def compare_node(state: AgentState) -> dict:
    intent = state["last_intent"]
    result = tools.compare_candidates(intent.get("candidate_ids", []), state["shortlist"])
    content = result["summary"] if result["success"] else f"Couldn't compare: {result['error']}"
    return {"messages": [{"role": "assistant", "content": content}]}


def explain_node(state: AgentState) -> dict:
    intent = state["last_intent"]
    ids = intent.get("candidate_ids", [])
    shortlist = state["shortlist"]

    if len(ids) < 2:
        content = (
            "I couldn't identify two candidates from that question -- try naming "
            "them exactly as they appear in the shortlist, e.g. \"Why did John rank higher than Jane?\""
        )
    else:
        by_id = {c["candidate_id"]: c for c in shortlist}
        a, b = by_id.get(ids[0]), by_id.get(ids[1])
        if not a or not b:
            content = "One or both of those candidates aren't in the current shortlist."
        else:
            higher, lower = (a, b) if a["match_score"] >= b["match_score"] else (b, a)
            content = (
                f"{higher['candidate_name']} scored {higher['match_score']} vs. "
                f"{lower['candidate_name']}'s {lower['match_score']}. "
                f"{higher['reasoning']}"
            )
    return {"messages": [{"role": "assistant", "content": content}]}


def interview_node(state: AgentState) -> dict:
    intent = state["last_intent"]
    candidate_id = intent.get("candidate_id")
    if not candidate_id:
        content = "Which candidate would you like interview questions for?"
    else:
        result = tools.generate_interview_questions(candidate_id, state["shortlist"], state["requirements"])
        if result["success"]:
            qs = "\n".join(f"  {i+1}. {q}" for i, q in enumerate(result["questions"]))
            content = f"Interview questions for {result['candidate_name']}:\n{qs}"
        else:
            content = f"Couldn't generate questions: {result['error']}"
    return {"messages": [{"role": "assistant", "content": content}]}


def clarify_node(state: AgentState) -> dict:
    content = (
        "I'm not sure what you'd like me to do. Try things like:\n"
        "  - Paste a job description to start a new search\n"
        "  - \"Find me candidates with React and 3+ years experience\"\n"
        "  - \"Compare the top 3 matches\"\n"
        "  - \"Why did <name> rank higher than <name>?\"\n"
        "  - \"Generate interview questions for <name>\""
    )
    return {"messages": [{"role": "assistant", "content": content}]}


# ---------------------------------------------------------------------------
# Graph construction
# ---------------------------------------------------------------------------
def route_intent(state: AgentState) -> str:
    intent_type = state["last_intent"]["type"]
    return {
        "new_search": "parse_jd",
        "refine": "parse_jd",
        "compare": "compare_node",
        "explain": "explain_node",
        "interview_questions": "interview_node",
        "end": END,
        "unknown": "clarify_node",
    }[intent_type]


def build_graph():
    graph = StateGraph(AgentState)

    graph.add_node("classify_intent", classify_intent_node)
    graph.add_node("parse_jd", parse_jd_node)
    graph.add_node("extract_requirements", extract_requirements_node)
    graph.add_node("search_resumes", search_resumes_node)
    graph.add_node("rank_candidates", rank_candidates_node)
    graph.add_node("generate_report", generate_report_node)
    graph.add_node("compare_node", compare_node)
    graph.add_node("explain_node", explain_node)
    graph.add_node("interview_node", interview_node)
    graph.add_node("clarify_node", clarify_node)

    graph.add_edge(START, "classify_intent")
    graph.add_conditional_edges(
        "classify_intent",
        route_intent,
        {
            "parse_jd": "parse_jd",
            "compare_node": "compare_node",
            "explain_node": "explain_node",
            "interview_node": "interview_node",
            "clarify_node": "clarify_node",
            END: END,
        },
    )
    graph.add_edge("parse_jd", "extract_requirements")
    graph.add_edge("extract_requirements", "search_resumes")
    graph.add_edge("search_resumes", "rank_candidates")
    graph.add_edge("rank_candidates", "generate_report")

    # All branches converge at END; the "human feedback loop" is realized
    # by the CLI re-invoking the graph on the same checkpointed thread for
    # the user's next message (see module docstring).
    graph.add_edge("generate_report", END)
    graph.add_edge("compare_node", END)
    graph.add_edge("explain_node", END)
    graph.add_edge("interview_node", END)
    graph.add_edge("clarify_node", END)

    return graph.compile(checkpointer=MemorySaver())


# ---------------------------------------------------------------------------
# CLI chat interface
# ---------------------------------------------------------------------------
def main():
    print("Agentic Profile Matching (type 'quit' to exit)")
    print("Paste a job description to start, e.g.:")
    print('  "Find me candidates with React and 3+ years experience"\n')

    app = build_graph()
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    first_turn = True

    while True:
        user_input = input("You: ").strip()
        if not user_input:
            continue

        # Handle end-of-conversation locally rather than round-tripping
        # through the graph -- "end" intent routes straight to END with no
        # new assistant message produced, so there'd be nothing to print.
        if user_input.lower() in tools.END_PHRASES:
            print("Goodbye!")
            break

        human_message = {"role": "user", "content": user_input}

        if first_turn:
            state = new_state()
            state["messages"] = [human_message]
            result = app.invoke(state, config)
            first_turn = False
        else:
            result = app.invoke({"messages": [human_message]}, config)

        # Print only the newest assistant message this turn produced.
        assistant_messages = [m for m in result["messages"] if m["role"] == "assistant"]
        if assistant_messages:
            print(f"\nAgent: {assistant_messages[-1]['content']}\n")
        else:
            print("\nAgent: (no response generated for that -- try rephrasing)\n")


if __name__ == "__main__":
    main()
