"""
agent_tools.py
---------------
Pure-logic tools used by the LangGraph agent in matching_agent.py.

Deliberately kept independent of LangGraph/LangChain imports so every
function here can be unit-tested (and was) without those heavier
dependencies installed -- only the graph wiring in matching_agent.py
needs LangGraph itself.

Tools provided (per the assignment brief):
    - extract_requirements(jd)              -> must-have vs nice-to-have
    - compare_candidates(candidate_ids, ...) -> head-to-head comparison
    - generate_interview_questions(...)      -> screening questions

Plus the natural-language intent parser that powers the conversational
interface (Part B): turns a free-text user message into a structured
action the agent graph can route on.
"""

import os
import re
from collections import defaultdict

# Reuse the same known-skills list as job_matcher.py's hybrid search /
# must-have parsing, so "critical skills" mean the same thing everywhere
# in the project instead of drifting apart as separate copies.
from job_matcher import extract_jd_keywords, KNOWN_SKILLS


# ---------------------------------------------------------------------------
# extract_requirements
# ---------------------------------------------------------------------------
def extract_requirements(jd: str) -> dict:
    """
    Parse a job description into must-have vs. nice-to-have requirements.

    Looks for a "Requirements:" section (must-haves) and a "Nice to have:"
    section (optional extras) -- the structure every JD in this project
    already follows. Falls back to treating all detected skill keywords
    as must-haves if that structure isn't present, so it degrades
    gracefully on an unstructured JD too.

    Returns:
        {
            "must_have": [str, ...],      # e.g. ["5+ years Python", "Docker"]
            "nice_to_have": [str, ...],
            "critical_skills": [str, ...] # flat skill keywords, for search
        }
    """
    lines = jd.splitlines()
    must_have, nice_to_have = [], []
    section = None

    for line in lines:
        stripped = line.strip()
        lower = stripped.lower()

        if lower.startswith("requirements"):
            section = "must"
            continue

        if lower.startswith("nice to have"):
            # "Nice to have:" can be followed by bullets on later lines,
            # OR by inline comma-separated text on the same line
            # (e.g. "Nice to have: Kubernetes experience, distributed
            # systems background."). Handle both.
            inline = stripped.split(":", 1)[1].strip() if ":" in stripped else ""
            if inline:
                nice_to_have.extend(
                    item.strip().rstrip(".") for item in inline.split(",") if item.strip()
                )
            section = "nice"
            continue

        if not stripped:
            continue

        # Bullet lines look like "- 5+ years Python experience"
        if stripped.startswith("-"):
            item = stripped.lstrip("-").strip()
            if section == "must":
                must_have.append(item)
            elif section == "nice":
                nice_to_have.append(item)

    # Fallback: no recognizable "Requirements:" bullets found at all.
    if not must_have and not nice_to_have:
        must_have = extract_jd_keywords(jd)

    return {
        "must_have": must_have,
        "nice_to_have": nice_to_have,
        "critical_skills": extract_jd_keywords(jd),
    }


# ---------------------------------------------------------------------------
# compare_candidates
# ---------------------------------------------------------------------------
def compare_candidates(candidate_ids: list, shortlist: list) -> dict:
    """
    Build a head-to-head comparison of two or more candidates already
    present in the current shortlist.

    Args:
        candidate_ids: names or short IDs (e.g. "C1") identifying which
                        shortlist entries to compare.
        shortlist: the current ranked candidate list (as produced by
                   job_matcher / rank_candidates_node), where each entry
                   has at least: candidate_id, candidate_name, match_score,
                   matched_skills, experience_years, education.

    Returns:
        {
            "success": bool,
            "compared": [candidate dicts...],
            "not_found": [ids that didn't match anyone],
            "summary": str  -- plain-language head-to-head summary
            "error": str | None
        }
    """
    result = {"success": False, "compared": [], "not_found": [], "summary": "", "error": None}

    if not shortlist:
        result["error"] = "No shortlist available yet -- run a search first."
        return result

    if not candidate_ids or len(candidate_ids) < 2:
        result["error"] = "Need at least 2 candidate IDs/names to compare."
        return result

    by_id = {c["candidate_id"].lower(): c for c in shortlist}
    by_name = {c["candidate_name"].lower(): c for c in shortlist}

    compared, not_found = [], []
    for cid in candidate_ids:
        key = cid.strip().lower()
        match = by_id.get(key) or by_name.get(key)
        if match:
            compared.append(match)
        else:
            not_found.append(cid)

    if len(compared) < 2:
        result["not_found"] = not_found
        result["error"] = (
            f"Could only resolve {len(compared)} of the requested candidates "
            f"against the current shortlist. Unresolved: {not_found}"
        )
        return result

    # Build a plain-language summary: who scores highest, who has the most
    # matched skills, who has more experience, any skill each has that
    # the others don't.
    top = max(compared, key=lambda c: c["match_score"])
    most_experienced = max(compared, key=lambda c: c.get("experience_years", 0))

    all_skill_sets = {c["candidate_id"]: set(c.get("matched_skills", [])) for c in compared}
    unique_skills = {}
    for cid, skills in all_skill_sets.items():
        others = set()
        for other_id, other_skills in all_skill_sets.items():
            if other_id != cid:
                others |= other_skills
        unique_skills[cid] = skills - others

    lines = [
        f"Comparing {len(compared)} candidates: "
        + ", ".join(c["candidate_name"] for c in compared) + ".",
        f"Highest match score: {top['candidate_name']} ({top['match_score']}/100).",
        f"Most experience: {most_experienced['candidate_name']} "
        f"({most_experienced.get('experience_years', 'n/a')} years).",
    ]
    for c in compared:
        u = unique_skills.get(c["candidate_id"])
        if u:
            lines.append(f"{c['candidate_name']} uniquely offers: {', '.join(sorted(u))}.")

    result["success"] = True
    result["compared"] = compared
    result["not_found"] = not_found
    result["summary"] = " ".join(lines)
    return result


# ---------------------------------------------------------------------------
# generate_interview_questions
# ---------------------------------------------------------------------------
QUESTION_TEMPLATES_MATCHED_SKILL = [
    "Walk me through a project where you used {skill} in production.",
    "What's a tricky bug or edge case you've run into with {skill}?",
    "How would you explain {skill} to a teammate who's never used it?",
]

QUESTION_TEMPLATES_GAP = [
    "Your resume doesn't clearly show {requirement} -- do you have relevant experience there?",
    "How would you approach ramping up on {requirement} if it's not something you've done before?",
]


def generate_interview_questions(candidate_id: str, shortlist: list, requirements: dict) -> dict:
    """
    Generate screening questions for one candidate: deep-dive questions on
    their strongest matched skills, plus probing questions on any
    must-have requirement that wasn't clearly matched (a "gap").

    Returns:
        {"success": bool, "candidate_name": str, "questions": [str,...], "error": str|None}
    """
    result = {"success": False, "candidate_name": None, "questions": [], "error": None}

    if not shortlist:
        result["error"] = "No shortlist available yet -- run a search first."
        return result

    key = candidate_id.strip().lower()
    candidate = next(
        (c for c in shortlist if c["candidate_id"].lower() == key or c["candidate_name"].lower() == key),
        None,
    )
    if candidate is None:
        result["error"] = f"Candidate '{candidate_id}' not found in the current shortlist."
        return result

    questions = []
    matched_skills = candidate.get("matched_skills", [])
    for skill in matched_skills[:2]:
        template = QUESTION_TEMPLATES_MATCHED_SKILL[len(questions) % len(QUESTION_TEMPLATES_MATCHED_SKILL)]
        questions.append(template.format(skill=skill))

    must_have = requirements.get("must_have", []) if requirements else []
    matched_lower = {s.lower() for s in matched_skills}
    gaps = [req for req in must_have if not any(req.lower().startswith(s) or s in req.lower() for s in matched_lower)]
    for gap in gaps[:2]:
        template = QUESTION_TEMPLATES_GAP[len(questions) % len(QUESTION_TEMPLATES_GAP)]
        questions.append(template.format(requirement=gap))

    if not questions:
        questions.append(
            f"Tell me about your most relevant recent project for this role."
        )

    result["success"] = True
    result["candidate_name"] = candidate["candidate_name"]
    result["questions"] = questions
    return result


# ---------------------------------------------------------------------------
# Natural-language intent parsing (drives the conversational interface)
# ---------------------------------------------------------------------------
YEARS_RE = re.compile(r"(\d+)\+?\s*years?", re.IGNORECASE)
END_PHRASES = {"quit", "exit", "done", "stop", "that's all", "bye", "goodbye", "end"}


def _find_mentioned_skills(text: str) -> list:
    return [s for s in KNOWN_SKILLS if s.lower() in text.lower()]


def _extract_top_n(text: str, default: int = 3) -> int:
    m = re.search(r"top\s*(\d+)", text, re.IGNORECASE)
    return int(m.group(1)) if m else default


def _extract_names(text: str, shortlist: list) -> list:
    """Match candidate first/last names OR bare candidate IDs (e.g. 'C1')
    mentioned in free text against the current shortlist, so both
    'why did John rank higher than Jane' and 'why did C1 rank higher
    than C2' resolve to actual shortlist entries."""
    if not shortlist:
        return []
    found = []
    valid_ids = {c["candidate_id"] for c in shortlist}
    for c in shortlist:
        first_name = c["candidate_name"].split()[0]
        if re.search(rf"\b{re.escape(first_name)}\b", text, re.IGNORECASE):
            found.append(c["candidate_id"])
    if not found:
        id_matches = re.findall(r"\bC\d+\b", text, re.IGNORECASE)
        found = [m.upper() for m in id_matches if m.upper() in valid_ids]
    return found


def parse_user_intent(message: str, shortlist: list = None) -> dict:
    """
    Classify a free-text user message into a structured intent the agent
    graph can route on. Rule-based (fast, free, deterministic, and fully
    testable offline) -- covers the example queries from the brief
    directly. Falls through to an LLM-based classifier only if
    OPENROUTER_API_KEY is set and the rules don't confidently match
    (see classify_intent_llm below).

    Returns a dict always containing at least {"type": ..., "raw": message}.
    Types: "new_search", "refine", "compare", "explain",
           "interview_questions", "end", "unknown"
    """
    shortlist = shortlist or []
    text = message.strip()
    lower = text.lower()

    if lower in END_PHRASES or any(lower == p for p in END_PHRASES):
        return {"type": "end", "raw": text}

    if "compare" in lower:
        names = _extract_names(text, shortlist)
        if names:
            candidate_ids = names
        else:
            n = _extract_top_n(text, default=3)
            candidate_ids = [c["candidate_id"] for c in shortlist[:n]]
        return {"type": "compare", "raw": text, "candidate_ids": candidate_ids}

    if lower.startswith("why") and ("than" in lower or "rank" in lower or "higher" in lower):
        names = _extract_names(text, shortlist)
        return {"type": "explain", "raw": text, "candidate_ids": names}

    if "interview question" in lower or "screening question" in lower:
        names = _extract_names(text, shortlist)
        candidate_id = names[0] if names else None
        return {"type": "interview_questions", "raw": text, "candidate_id": candidate_id}

    skills = _find_mentioned_skills(text)
    years_match = YEARS_RE.search(text)
    min_years = int(years_match.group(1)) if years_match else None

    is_search_phrasing = any(
        kw in lower for kw in ["find me", "find candidates", "search for", "show me candidates", "who has"]
    )

    if is_search_phrasing or (not shortlist and (skills or min_years)):
        return {
            "type": "new_search",
            "raw": text,
            "skills": skills,
            "min_years": min_years,
        }

    if shortlist and (skills or min_years or "instead" in lower or "actually" in lower or "adjust" in lower):
        return {
            "type": "refine",
            "raw": text,
            "skills": skills,
            "min_years": min_years,
        }

    return {"type": "unknown", "raw": text}


def classify_intent_llm(message: str, shortlist: list = None) -> dict:
    """
    Optional LLM-backed intent classification via OpenRouter, used as a
    fallback when parse_user_intent() returns "unknown" and an API key is
    available. Never required for the agent to function -- see
    parse_user_intent() for the deterministic default path.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        return parse_user_intent(message, shortlist)

    try:
        from openai import OpenAI

        client = OpenAI(
            base_url=os.environ.get("LLM_BASE_URL", "https://openrouter.ai/api/v1"),
            api_key=api_key,
        )
        model = os.environ.get("LLM_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free")
        prompt = (
            "Classify this recruiter message into exactly one JSON object with "
            'a "type" field: "new_search", "refine", "compare", "explain", '
            '"interview_questions", or "end". Include any relevant extra fields '
            "(skills, min_years, candidate_ids) you can infer. "
            f"Message: {message!r}\n"
            "Respond with ONLY the JSON object, no other text."
        )
        response = client.chat.completions.create(
            model=model,
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        import json

        text = response.choices[0].message.content.strip()
        text = re.sub(r"^```json|```$", "", text, flags=re.MULTILINE).strip()
        parsed = json.loads(text)
        parsed.setdefault("raw", message)
        return parsed
    except Exception:
        # Any failure (bad key, network, malformed JSON) -> safe fallback
        return parse_user_intent(message, shortlist)
