import random

import engine

QUESTIONS = engine.load_questions()
BY_ID = {q["id"]: q for q in QUESTIONS}

STRONG = (
    "The situation was a 12 percent drop in weekly active users. My task was to "
    "find out why before the stakeholder meeting. First I checked data quality and "
    "whether a release had broken tracking. Then I segmented by platform and cohort "
    "and compared against the previous 4 weeks. For example, Android fell 30 percent "
    "after an app update while iOS stayed flat. The result was a broken event in the "
    "new build; we shipped a fix and numbers recovered in 2 days."
)


def test_question_bank_shape():
    assert len(QUESTIONS) >= 24
    for role in engine.ROLES:
        assert sum(1 for q in QUESTIONS if q["role"] == role) >= 6
    for q in QUESTIONS:
        assert q["difficulty"] in engine.DIFFICULTIES
        assert q["keywords"] and q["tip"] and q["prompt"] and q["category"]


def test_pick_questions_filters_role_and_difficulty():
    picked = engine.pick_questions(QUESTIONS, "Data Analyst", "easy", 8, rng=random.Random(1))
    assert picked and all(q["role"] == "Data Analyst" for q in picked)
    assert all(q["difficulty"] == "easy" for q in picked)


def test_pick_questions_any_difficulty_respects_count():
    picked = engine.pick_questions(QUESTIONS, "ML Engineer", "any", 3, rng=random.Random(2))
    assert len(picked) == 3
    assert len({q["id"] for q in picked}) == 3


def test_strong_answer_scores_high():
    result = engine.score_answer(BY_ID["da-3"], STRONG)
    assert result["total"] >= 75
    assert result["dimensions"]["keywords"] >= 80
    assert result["word_count"] > 60


def test_empty_and_thin_answers_score_low():
    assert engine.score_answer(BY_ID["da-3"], "")["total"] < 10
    assert engine.score_answer(BY_ID["da-3"], "I would look at the data.")["total"] < 35


def test_keyword_matching_is_case_insensitive():
    matched, missing = engine.match_keywords("I used GROUP BY with a HAVING clause",
                                             ["group by", "having", "count"])
    assert matched == ["group by", "having"]
    assert missing == ["count"]


def test_keyword_matching_tolerates_plurals_and_tenses():
    matched, _ = engine.match_keywords(
        "We segmented the cohorts and compared releases",
        ["segment", "cohort", "release"])
    assert matched == ["segment", "cohort", "release"]


def test_keyword_phrase_must_be_adjacent():
    matched, missing = engine.match_keywords("group the rows by region", ["group by"])
    assert matched == [] and missing == ["group by"]


def test_structure_rewards_star_signals():
    plain = engine.score_answer(BY_ID["da-6"], "I did some analysis and it helped the team a lot.")
    star = engine.score_answer(BY_ID["da-6"], STRONG)
    assert star["dimensions"]["structure"] > plain["dimensions"]["structure"]
    assert star["star_hits"] >= 3


def test_examples_reward_numbers_and_examples():
    vague = engine.score_answer(BY_ID["ml-2"], "Accuracy can be misleading sometimes in practice.")
    concrete = engine.score_answer(
        BY_ID["ml-2"],
        "For example, 95 percent accuracy with 5 percent churn means the model may "
        "catch nobody; recall was 0 percent at that threshold.")
    assert concrete["dimensions"]["examples"] > vague["dimensions"]["examples"]


def test_clarity_penalizes_rambling():
    rambling = " ".join(["word"] * 400)
    result = engine.score_answer(BY_ID["se-1"], rambling)
    assert result["dimensions"]["clarity"] <= 50
    assert any("Tighten" in tip for tip in result["suggestions"])


def test_suggestions_name_missing_keywords():
    result = engine.score_answer(BY_ID["da-1"], "I would check for duplicates somehow.")
    assert any("missing concepts" in tip for tip in result["suggestions"])


def test_dimensions_and_total_in_range():
    for q in QUESTIONS:
        result = engine.score_answer(q, STRONG)
        assert 0 <= result["total"] <= 100
        assert set(result["dimensions"]) == set(engine.WEIGHTS)
        assert all(0 <= v <= 100 for v in result["dimensions"].values())


def test_weakest_dimension():
    name, avg = engine.weakest_dimension(
        [{"keywords": 90, "structure": 40}, {"keywords": 70, "structure": 60}])
    assert name == "structure" and avg == 50
    assert engine.weakest_dimension([]) == (None, None)
