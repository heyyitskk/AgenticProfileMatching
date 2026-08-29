# Agent State Diagram

Visual representation of the `matching_agent.py` LangGraph workflow.
This is plain Mermaid syntax -- it renders automatically in the GitHub
file viewer, VS Code's Markdown preview, and most Markdown tools with no
extra setup. (You can also paste it into https://mermaid.live for a
standalone image to drop into the demo video.)

## Full workflow graph

```mermaid
stateDiagram-v2
    [*] --> classify_intent

    classify_intent --> parse_jd: new_search / refine
    classify_intent --> compare_node: compare
    classify_intent --> explain_node: explain
    classify_intent --> interview_node: interview_questions
    classify_intent --> clarify_node: unknown
    classify_intent --> [*]: end

    parse_jd --> extract_requirements
    extract_requirements --> search_resumes: Round 1 (top-10, hybrid search)
    search_resumes --> rank_candidates: Round 2 (deep enrichment)
    rank_candidates --> generate_report: Round 3 (explainability report)
    generate_report --> [*]

    compare_node --> [*]
    explain_node --> [*]
    interview_node --> [*]
    clarify_node --> [*]

    note right of classify_intent
        Entry point every turn.
        Reads the latest human message,
        classifies intent, and routes.
    end note

    note right of generate_report
        "Human Feedback Loop" from the brief:
        each user reply is a fresh invoke()
        against the same checkpointed thread,
        so classify_intent re-enters the graph
        with full prior context (job_description,
        requirements, shortlist) intact.
    end note
```

## Why this realizes the brief's described loop

The brief describes:

```
START -> Parse JD -> Extract Requirements -> Search Resumes ->
Rank Candidates -> Generate Report -> Human Feedback Loop -> END
```

`matching_agent.py`'s graph runs exactly that path on a fresh job
description. The "Human Feedback Loop" is realized across conversation
turns rather than as a single blocking node: LangGraph's `MemorySaver`
checkpointer persists `AgentState` (conversation history, parsed
requirements, current shortlist) between calls to `graph.invoke()`. Every
time the user replies, the CLI calls `invoke()` again on the same thread;
`classify_intent` re-reads the accumulated state and routes the new
message back into `parse_jd` (refine), `compare_node`, `explain_node`, or
`interview_node` -- each of which has full access to the existing
shortlist and requirements rather than starting cold. That's the loop-back
edge the brief's diagram implies, made concrete via checkpointed
multi-turn state instead of an in-graph cycle.

## Multi-round screening mapping

| Brief's round | Graph node | What happens |
|---|---|---|
| Round 1: initial screen | `search_resumes` | Semantic + hybrid search across all resumes, top-10 via job_matcher.py |
| Round 2: deep analysis | `rank_candidates` | Re-reads each shortlisted resume in full (fs_tools + resume_rag), enriches with experience_years/education, re-sorts |
| Round 3: final recommendation | `generate_report` | Strengths/gaps per candidate, borderline-candidate suggestions, hire-lean recommendation |
