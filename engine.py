"""Question bank loading and heuristic answer scoring.

Scoring is a transparent rubric, not a model: it checks for structure
signals, keyword coverage, concrete examples, and length. It cannot tell
whether an answer is correct, only whether it looks complete.
"""

import json
import os
import random
import re

DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "questions.json")

ROLES = ["Data Analyst", "Data Engineer", "ML Engineer", "Software Engineer"]
DIFFICULTIES = ["easy", "medium", "hard"]
TARGET_SECONDS = {"easy": 90, "medium": 120, "hard": 180}

# Dimension weights; they sum to 100.
WEIGHTS = {"keywords": 35, "structure": 25, "examples": 20, "clarity": 20}

STRUCTURE_SIGNALS = {
    "situation": ["situation", "context", "background", "when i", "at my", "we had", "the problem was"],
    "task": ["task", "goal", "needed to", "responsible", "my job", "objective", "asked to"],
    "action": ["i built", "i wrote", "i used", "i created", "i implemented", "i analyzed",
               "i designed", "i checked", "i investigated", "i decided", "first", "then", "step"],
    "result": ["result", "outcome", "improved", "reduced", "increased", "led to", "in the end",
               "shipped", "delivered", "saved"],
}

EXAMPLE_SIGNALS = ["for example", "for instance", "specifically", "such as", "e.g.",
                   "in one case", "one time", "when we"]
METRIC_WORDS = ["percent", "users", "rows", "seconds", "minutes", "hours", "days",
                "revenue", "cost", "accuracy", "latency", "queries", "records"]


def load_questions(path=DATA_PATH):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def pick_questions(questions, role, difficulty, count, rng=None):
    """Filter by role (and difficulty unless 'any'), then sample."""
    pool = [q for q in questions if q["role"] == role]
    if difficulty and difficulty != "any":
        pool = [q for q in pool if q["difficulty"] == difficulty]
    rng = rng or random
    pool = list(pool)
    rng.shuffle(pool)
    return pool[:count]


def _stem(word):
    """Crude stemmer: enough for plural/tense variants of keywords."""
    word = word.lower()
    for suffix in ("ing", "edly", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            word = word[: -len(suffix)]
            break
    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]  # release / releases both stem to "releas"
    return word


def _tokens(text):
    return [_stem(tok) for tok in re.findall(r"[a-z0-9+#]+", text.lower())]


def match_keywords(answer, keywords):
    """Return (matched, missing). Matching is case-insensitive and
    tolerant of simple plural/tense endings; multi-word keywords must
    appear as a phrase (after stemming)."""
    answer_tokens = _tokens(answer)
    padded = " " + " ".join(answer_tokens) + " "
    matched, missing = [], []
    for keyword in keywords:
        phrase = " ".join(_tokens(keyword))
        if phrase and (" " + phrase + " ") in padded:
            matched.append(keyword)
        else:
            missing.append(keyword)
    return matched, missing


def _structure_score(answer, words):
    text = answer.lower()
    hits = 0
    for signals in STRUCTURE_SIGNALS.values():
        if any(signal in text for signal in signals):
            hits += 1
    score = hits * 18  # up to 72 for all four STAR-ish beats
    paragraphs = [p for p in re.split(r"\n\s*\n", answer.strip()) if p.strip()]
    sentences = [s for s in re.split(r"[.!?]+", answer) if len(s.split()) >= 3]
    if len(paragraphs) >= 2 or len(sentences) >= 4:
        score += 14
    if words >= 60:
        score += 14
    elif words >= 35:
        score += 7
    return min(score, 100), hits


def _examples_score(answer):
    text = answer.lower()
    score = 0
    if any(signal in text for signal in EXAMPLE_SIGNALS):
        score += 35
    numbers = re.findall(r"\d+(?:\.\d+)?\s*(?:%|x\b)?", answer)
    if numbers:
        score += 35
    if len(numbers) >= 2:
        score += 15
    if any(word in text for word in METRIC_WORDS) and numbers:
        score += 15
    return min(score, 100)


def _clarity_score(answer, words):
    """Length band: too short reads thin, too long reads rambling."""
    if words == 0:
        return 0
    if words < 25:
        score = 25
    elif words < 50:
        score = 55
    elif words <= 220:
        score = 100
    elif words <= 320:
        score = 75
    else:
        score = 50
    sentences = [s for s in re.split(r"[.!?]+", answer) if s.strip()]
    if sentences:
        avg = words / len(sentences)
        if avg > 35:  # run-on sentences hurt readability
            score -= 15
    return max(score, 0)


def score_answer(question, answer):
    answer = (answer or "").strip()
    words = len(answer.split())
    matched, missing = match_keywords(answer, question["keywords"])
    keyword_score = round(100 * len(matched) / len(question["keywords"])) if question["keywords"] else 100
    structure, star_hits = _structure_score(answer, words)
    dimensions = {
        "keywords": keyword_score,
        "structure": structure,
        "examples": _examples_score(answer),
        "clarity": _clarity_score(answer, words),
    }
    total = round(sum(dimensions[name] * WEIGHTS[name] for name in WEIGHTS) / 100)
    return {
        "total": total,
        "dimensions": dimensions,
        "matched": matched,
        "missing": missing,
        "word_count": words,
        "star_hits": star_hits,
        "suggestions": _suggestions(question, dimensions, missing, words, star_hits),
    }


def _suggestions(question, dimensions, missing, words, star_hits):
    tips = []
    if missing:
        tips.append("Work in the missing concepts: " + ", ".join(missing[:4]) + ".")
    if star_hits < 3:
        tips.append("Structure it like STAR: situation, task, action, then the result.")
    if dimensions["examples"] < 50:
        tips.append("Add a concrete example with a number in it (scale, time, or impact).")
    if words < 50:
        tips.append("Say more: aim for 80-200 words so the reasoning is visible.")
    elif words > 320:
        tips.append("Tighten it: past ~300 words, interviewers stop following.")
    if not tips:
        tips.append("Strong coverage. Practice saying it out loud inside the target time.")
    tips.append("Tip for this question: " + question["tip"])
    return tips


def weakest_dimension(answers):
    """answers: iterable of dimension dicts. Returns (name, average)."""
    totals, counts = {}, {}
    for dims in answers:
        for name, value in dims.items():
            totals[name] = totals.get(name, 0) + value
            counts[name] = counts.get(name, 0) + 1
    if not totals:
        return None, None
    name = min(totals, key=lambda n: totals[n] / counts[n])
    return name, round(totals[name] / counts[name])
