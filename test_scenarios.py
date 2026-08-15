"""
test_scenarios.py
-------------------
Exercises matching_agent.py end-to-end across 7 conversation flows,
covering every capability in the assignment brief:

    1. New search from a full, structured job description
    2. New search from a short natural-language ask
    3. Refine an existing search mid-conversation
    4. Compare the top N candidates
    5. "Why did X rank higher than Y?"
    6. Generate interview questions for a candidate
    7. Unknown/unclear input -> clarification, then a clean end

Run after building the resume index (see README):
    python resume_rag.py
    python test_scenarios.py
"""

import uuid

from matching_agent import build_graph, new_state


def run_scenario(app, title: str, turns: list):
    """
    turns: list of user message strings, sent in order on a single
    conversation thread (so refinements/comparisons see prior context).
    """
    print(f"\n{'='*70}\nSCENARIO: {title}\n{'='*70}")
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    first_turn = True

    for user_input in turns:
        print(f"\nYou: {user_input}")
        human_message = {"role": "user", "content": user_input}

        if first_turn:
            state = new_state()
            state["messages"] = [human_message]
            result = app.invoke(state, config)
            first_turn = False
        else:
            result = app.invoke({"messages": [human_message]}, config)

        assistant_messages = [m for m in result["messages"] if m["role"] == "assistant"]
        if assistant_messages:
            print(f"Agent: {assistant_messages[-1]['content']}")
        else:
            print("Agent: (no message produced -- expected for 'end' intent)")


def main():
    app = build_graph()

    # --- Scenario 1: full structured JD ---
    jd_backend = open("job_descriptions/jd_backend_python.txt").read()
    run_scenario(app, "1. New search from a full job description", [jd_backend])

    # --- Scenario 2: short natural-language ask ---
    run_scenario(
        app,
        "2. New search from a short natural-language request",
        ["Find me candidates with React and 3+ years experience"],
    )

    # --- Scenario 3: refine mid-conversation ---
    run_scenario(
        app,
        "3. Refine an existing search",
        [
            "Find me candidates with Python and Docker experience",
            "Actually, also require 5+ years experience",
        ],
    )

    # --- Scenario 4: compare candidates ---
    run_scenario(
        app,
        "4. Compare the top 3 matches",
        [
            "Find me candidates with Python and AWS experience",
            "Compare the top 3 matches side by side",
        ],
    )

    # --- Scenario 5: explain ranking ---
    run_scenario(
        app,
        "5. Ask why one candidate ranked above another",
        [
            "Find me a Data Scientist with Python and SQL experience",
            "Why did C1 rank higher than C2?",
        ],
    )

    # --- Scenario 6: interview questions ---
    run_scenario(
        app,
        "6. Generate interview questions",
        [
            "Find me a DevOps engineer with Terraform experience",
            "Generate interview questions for C1",
        ],
    )

    # --- Scenario 7: unclear input, then a clean end ---
    run_scenario(
        app,
        "7. Unclear input followed by ending the conversation",
        [
            "hmm what do you think",
            "quit",
        ],
    )

    print(f"\n{'='*70}\nAll 7 scenarios completed.\n{'='*70}")


if __name__ == "__main__":
    main()
