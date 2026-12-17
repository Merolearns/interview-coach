# Interview Coach

A mock-interview practice app for data and engineering roles. Pick a role,
answer timed questions one at a time, and get a rubric breakdown after each
answer: keyword coverage, STAR-style structure, concrete examples, and
length/clarity. A dashboard tracks your score trend, per-role and
per-category averages, and session history.

**Honest limits:** the scoring is a transparent heuristic checklist, not an
AI judge. It cannot tell whether an answer is *correct* — only whether it
covers the concepts a question usually touches, is structured, includes a
concrete example, and lands in a sensible length band. Treat the score as a
completeness check while you practice out loud, not a grade.

## Features

- Question bank of 28 questions across 4 roles (Data Analyst, Data
  Engineer, ML Engineer, Software Engineer), each with category, difficulty,
  expected keywords, and a coaching tip (`data/questions.json`)
- Practice sessions: role + difficulty filter + 3/5/8 questions, one at a
  time, with a visible elapsed timer, target time, and live word count
- Per-answer feedback: 0-100 score, four dimension bars, matched/missing
  keywords, and suggestions derived from what is missing
- Session summary with average, total, per-question breakdown, and your
  weakest dimension
- Dashboard with session count, average score, a server-drawn SVG score
  trend, and per-role / per-category averages
- Accounts with PBKDF2-hashed passwords, per-user isolation, CSRF protection
  on every form, light/dark theme, responsive layout, no external assets

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py          # http://127.0.0.1:5008
```

Demo account (seeded with two completed sessions, scored by the real
engine): `demo@example.com` / `demo1234`

Environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `INTERVIEW_SECRET_KEY` | `dev-only-change-me` | Flask session secret; set a long random value in production |
| `INTERVIEW_DB` | `interview.db` | SQLite database path |
| `PORT` | `5008` | Port for `python app.py` |

## Example scoring (real output)

Question (Data Analyst, medium): *"Weekly active users dropped 12%
overnight. How do you investigate?"*

Answer: "The situation was a 12 percent drop in weekly active users. My
task was to find out why before the stakeholder meeting. First I checked
data quality and whether a release had broken tracking. Then I segmented by
platform and cohort and compared against the previous 4 weeks. For example,
Android fell 30 percent after an app update while iOS stayed flat. The
result was a broken event in the new build; we shipped a fix and numbers
recovered in 2 days."

Result: **96/100** — keywords 100 (segment, tracking, release, cohort,
compare, data quality all covered), structure 82, examples 100, clarity 100,
79 words.

A thinner answer to *"When would you choose logistic regression over a
gradient-boosted tree?"* ("...a strong baseline when data is small, when you
need interpretability...") scores **34/100**: keywords 60 (missing
*calibration*, *small data*), structure 7, examples 0, clarity 55 — and the
feedback page says exactly that.

## How scoring works

Weights: keywords 35, structure 25, examples 20, clarity 20.

- **Keywords** — fraction of the question's expected concepts present.
  Matching is case-insensitive and tolerant of simple plural/tense endings
  ("segmented" matches *segment*); multi-word concepts must appear as a
  phrase.
- **Structure** — STAR-ish signals (situation / task / action / result
  language), plus paragraph or sentence count and a minimum length.
- **Examples** — "for example"-style signals, numbers, and metric words.
- **Clarity** — a length band (roughly 50-220 words is ideal) with a penalty
  for very long sentences.

## Tests

```bash
python -m pytest -q    # 28 tests: scoring, auth, CSRF, isolation, full flow
```

## Deploy

`Dockerfile` + `deploy/` (Compose on `127.0.0.1:5006:5008`, Caddy snippet,
`deploy-remote.sh`, `smoke-test.py`) mirror my other portfolio services.
Set `INTERVIEW_SECRET_KEY` in `deploy/.env`; change or remove the demo
account on a public host.
