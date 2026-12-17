"""Interview Coach: mock-interview practice with rubric scoring."""

import json
import os
import re
import secrets
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import engine
from store import Store, check_password

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo1234"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
COUNTS = (3, 5, 8)

# Demo answers are scored by the real engine at seed time, so the
# dashboard numbers are exactly what the rubric produces.
DEMO_SESSIONS = [
    ("ML Engineer", "any", [
        ("ml-2",
         "Accuracy lies under class imbalance: if 95 percent of users do not churn, "
         "predicting nobody churns scores 95 percent and catches zero churners. "
         "Compare against that baseline, then look at precision and recall at the "
         "threshold you would actually act on, plus AUC. For example, we set the "
         "threshold so recall hit 70 percent while precision stayed near 40 percent."),
        ("ml-1",
         "Bias is systematic error from a model that is too simple, variance is "
         "error from fitting noise. Diagnose with training error versus validation "
         "error: both high means underfitting and high bias; training low but "
         "validation high means overfitting and high variance. Then I add data or "
         "regularization for variance, or a richer model for bias."),
        ("ml-6",
         "Logistic regression is a strong baseline when data is small, when you need "
         "interpretability for stakeholders, or when calibrated probabilities matter "
         "more than the last point of accuracy. It is linear, fast to train, and "
         "easy to debug in production."),
    ]),
    ("Data Analyst", "any", [
        ("da-3",
         "The situation was a 12 percent overnight drop in weekly active users. "
         "First I checked data quality: was tracking broken by a release, or did a "
         "pipeline job fail? Then I segmented by platform and cohort and compared "
         "against the previous 4 weeks. For example, iOS users were flat but Android "
         "fell 30 percent after an app update. The result was we found a broken "
         "event in the new build, shipped a fix, and numbers recovered in 2 days."),
        ("da-6",
         "At my internship the situation was that marketing spent the same on every "
         "channel. My task was to find which channels actually converted. I built a "
         "cohort analysis in SQL and presented the finding to the stakeholder: one "
         "channel drove 60 percent of signups on 25 percent of the budget. My "
         "recommendation was to shift spend, and the impact was a 18 percent lower "
         "cost per signup the next quarter."),
        ("da-2",
         "WHERE filters rows before grouping, HAVING filters groups after an "
         "aggregate is computed. For example, WHERE status = 'paid' keeps only paid "
         "rows, then GROUP BY region with HAVING SUM(amount) > 1000 keeps regions "
         "whose total passes the threshold."),
    ]),
]


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("INTERVIEW_SECRET_KEY", "dev-only-change-me"),
        DB_PATH=os.environ.get("INTERVIEW_DB", "interview.db"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    app.config.update(config or {})
    store = Store(app.config["DB_PATH"])
    app.extensions["store"] = store
    questions = engine.load_questions()
    by_id = {q["id"]: q for q in questions}
    seed_demo(store, by_id)

    # -- helpers -------------------------------------------------------
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    @app.before_request
    def load_user():
        g.user = store.user_by_id(session["user_id"]) if session.get("user_id") else None
        if request.method == "POST":
            sent = request.form.get("csrf_token", "")
            if not session.get("csrf") or not secrets.compare_digest(sent, session["csrf"]):
                abort(400, "Invalid CSRF token.")

    @app.context_processor
    def helpers():
        return {"csrf_token": csrf_token, "user": g.get("user")}

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.user:
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    def own_session(session_id):
        row = store.session_for_user(session_id, g.user["id"])
        if row is None:
            abort(404)
        return row

    # -- auth ----------------------------------------------------------
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user = store.user_by_email(request.form.get("email", "").strip())
            if user and check_password(request.form.get("password", ""), user["password_hash"]):
                session.clear()
                session["user_id"] = user["id"]
                return redirect(url_for("dashboard"))
            flash("Email or password did not match.", "error")
        return render_template("auth.html", mode="login")

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        if request.method == "POST":
            email = request.form.get("email", "").strip()
            password = request.form.get("password", "")
            if not EMAIL_RE.match(email):
                flash("Enter a valid email address.", "error")
            elif len(password) < 8:
                flash("Password needs at least 8 characters.", "error")
            else:
                user_id = store.create_user(email, password)
                if user_id is None:
                    flash("That email already has an account. Log in instead.", "error")
                else:
                    session.clear()
                    session["user_id"] = user_id
                    return redirect(url_for("dashboard"))
        return render_template("auth.html", mode="signup")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/healthz")
    def healthz():
        return {"ok": True}

    # -- dashboard / history -------------------------------------------
    @app.route("/")
    @login_required
    def dashboard():
        stats = store.stats_for_user(g.user["id"])
        recent = store.sessions_for_user(g.user["id"], limit=5)
        return render_template(
            "dashboard.html", stats=stats, recent=recent,
            trend_svg=trend_svg(stats["trend"]), roles=engine.ROLES,
        )

    @app.route("/history")
    @login_required
    def history():
        return render_template("history.html", sessions=store.sessions_for_user(g.user["id"]))

    @app.route("/sessions/<int:session_id>/delete", methods=["POST"])
    @login_required
    def delete_session(session_id):
        if not store.delete_session(session_id, g.user["id"]):
            abort(404)
        flash("Session deleted.")
        return redirect(url_for("history"))

    # -- practice flow ---------------------------------------------------
    @app.route("/practice", methods=["GET", "POST"])
    @login_required
    def practice_setup():
        if request.method == "POST":
            role = request.form.get("role", "")
            difficulty = request.form.get("difficulty", "any")
            try:
                count = int(request.form.get("count", 5))
            except ValueError:
                count = 5
            if role not in engine.ROLES or difficulty not in engine.DIFFICULTIES + ["any"] \
                    or count not in COUNTS:
                flash("Pick a role, difficulty, and question count.", "error")
            else:
                picked = engine.pick_questions(questions, role, difficulty, count)
                if not picked:
                    flash("No questions match that filter yet.", "error")
                else:
                    session_id = store.create_session(
                        g.user["id"], role, difficulty, [q["id"] for q in picked])
                    return redirect(url_for("practice_question", session_id=session_id))
        counts = {role: sum(1 for q in questions if q["role"] == role)
                  for role in engine.ROLES}
        return render_template("setup.html", roles=engine.ROLES, counts=counts)

    @app.route("/practice/<int:session_id>")
    @login_required
    def practice_question(session_id):
        row = own_session(session_id)
        ids = json.loads(row["question_ids"])
        answered = store.answers_for_session(session_id)
        if len(answered) >= len(ids):
            return redirect(url_for("practice_summary", session_id=session_id))
        question = by_id[ids[len(answered)]]
        return render_template(
            "question.html", row=row, question=question,
            position=len(answered) + 1, total=len(ids),
            target=engine.TARGET_SECONDS[question["difficulty"]],
        )

    @app.route("/practice/<int:session_id>/answer", methods=["POST"])
    @login_required
    def practice_answer(session_id):
        row = own_session(session_id)
        ids = json.loads(row["question_ids"])
        answered = store.answers_for_session(session_id)
        position = len(answered)
        # The form carries the position it was rendered for; a stale or
        # double submit lands back on the current question instead.
        if position >= len(ids) or request.form.get("position") != str(position):
            return redirect(url_for("practice_question", session_id=session_id))
        question = by_id[ids[position]]
        answer = request.form.get("answer", "").strip()
        if len(answer.split()) < 5:
            flash("Give it a real try: at least a sentence or two.", "error")
            return redirect(url_for("practice_question", session_id=session_id))
        try:
            seconds = int(request.form.get("seconds", 0))
        except ValueError:
            seconds = 0
        result = engine.score_answer(question, answer)
        store.add_answer(session_id, position, question, answer, result, seconds)
        done = position + 1 >= len(ids)
        if done:
            store.complete_session(session_id)
        return render_template(
            "feedback.html", row=row, question=question, answer=answer,
            result=result, position=position + 1, total=len(ids), done=done,
            seconds=seconds, target=engine.TARGET_SECONDS[question["difficulty"]],
        )

    @app.route("/practice/<int:session_id>/summary")
    @login_required
    def practice_summary(session_id):
        row = own_session(session_id)
        answers = store.answers_for_session(session_id)
        if not answers:
            return redirect(url_for("practice_question", session_id=session_id))
        avg = round(sum(a["score"] for a in answers) / len(answers))
        weak_name, weak_avg = engine.weakest_dimension(a["dimensions"] for a in answers)
        return render_template(
            "summary.html", row=row, answers=answers, avg=avg,
            weak_name=weak_name, weak_avg=weak_avg,
            total_questions=len(json.loads(row["question_ids"])),
        )

    return app


def trend_svg(scores, width=520, height=140):
    """Server-drawn inline SVG line chart of recent session averages."""
    if not scores:
        return ""
    pad = 18
    step = (width - 2 * pad) / max(len(scores) - 1, 1)
    points = []
    for i, score in enumerate(scores):
        x = pad + i * step if len(scores) > 1 else width / 2
        y = height - pad - (score / 100) * (height - 2 * pad)
        points.append((round(x, 1), round(y, 1), score))
    line = " ".join(f"{x},{y}" for x, y, _ in points)
    dots = "".join(
        f'<circle cx="{x}" cy="{y}" r="4"><title>{score}</title></circle>'
        f'<text x="{x}" y="{y - 10}" text-anchor="middle">{score}</text>'
        for x, y, score in points
    )
    return (
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Score trend: {", ".join(map(str, scores))}">'
        f'<line x1="{pad}" y1="{height - pad}" x2="{width - pad}" y2="{height - pad}" class="axis"/>'
        f'<polyline points="{line}" fill="none"/>{dots}</svg>'
    )


def seed_demo(store, by_id):
    if store.user_by_email(DEMO_EMAIL):
        return
    user_id = store.create_user(DEMO_EMAIL, DEMO_PASSWORD)
    for role, difficulty, items in DEMO_SESSIONS:
        session_id = store.create_session(user_id, role, difficulty, [q for q, _ in items])
        for position, (question_id, answer) in enumerate(items):
            question = by_id[question_id]
            result = engine.score_answer(question, answer)
            store.add_answer(session_id, position, question, answer, result, seconds=95)
        store.complete_session(session_id)


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.environ.get("PORT", "5008")))
