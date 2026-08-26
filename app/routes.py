from app import app
from flask import render_template, redirect, flash, url_for, request, jsonify
from app.forms import PrepForm, Register, Login
from app import db
import sqlalchemy as sa
from app.models import User, Prep, ReviewLog
from datetime import datetime, timedelta, date
from flask import session as flask_session
from flask_login import login_user, logout_user, login_required, current_user
import urllib.request
import urllib.error
import json


# ── Helpers ───────────────────────────────────────────────────────────────────

def calculate_streak(user_id):
    logs = db.session.scalars(
        sa.select(ReviewLog.reviewed_date)
        .where(ReviewLog.user_id == user_id)
        .distinct()
        .order_by(ReviewLog.reviewed_date.desc())
    ).all()

    if not logs:
        return 0

    streak = 0
    today = date.today()
    expected = today

    for log_date in logs:
        if log_date == expected:
            streak += 1
            expected -= timedelta(days=1)
        elif log_date == today - timedelta(days=1) and streak == 0:
            streak += 1
            expected = log_date - timedelta(days=1)
        else:
            break

    return streak


def ask_gemini(topic, domain, difficulty, mastered, user_message):
    """
    Calls the Gemini API and returns the text response.
    Uses urllib so no extra dependencies are needed.
    """
    from app import app as flask_app
    api_key = flask_app.config.get('GEMINI_API_KEY', '')

    if not api_key:
        return "No Gemini API key configured. Add GEMINI_API_KEY to your environment."

    # System context — pre-loads topic info so the user doesn't have to repeat it
    system_prompt = (
        f"You are a helpful interview preparation assistant. "
        f"The user is currently studying the following topic:\n\n"
        f"Topic: {topic}\n"
        f"Domain: {domain}\n"
        f"Difficulty: {difficulty}\n"
        f"Current mastery level: {mastered}/5\n\n"
        f"Answer the user's question specifically in the context of this topic. "
        f"Be concise, clear, and practical. Use examples where helpful. "
        f"If the user asks for practice questions, tailor them to the domain and difficulty. "
        f"If the domain is System Design, focus on concepts, trade-offs, and architecture. "
        f"If the domain is DSA, focus on problem-solving patterns and complexity. "
        f"Format your response in plain text — no markdown symbols like ** or ##."
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": system_prompt + "\n\nUser: " + user_message}
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.7,
            "maxOutputTokens": 1024
        }
    }

    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=data,
        headers={'Content-Type': 'application/json'},
        method='POST'
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            result = json.loads(response.read().decode('utf-8'))
            return result['candidates'][0]['content']['parts'][0]['text']
    except urllib.error.HTTPError as e:
        error_body = e.read().decode('utf-8')
        return f"API error {e.code}: {error_body}"
    except Exception as e:
        return f"Something went wrong: {str(e)}"


# ── Auth Routes ───────────────────────────────────────────────────────────────

@app.route("/register", methods=['GET', 'POST'])
def register():
    form = Register()
    if form.validate_on_submit():
        new_user = User(username=form.username.data, email=form.email.data)
        new_user.set_password(form.password.data)
        db.session.add(new_user)
        db.session.commit()
        flash('Registered successfully! Please log in.')
        return redirect(url_for('login'))
    else:
        print(form.errors)
    return render_template('register.html', form=form)


@app.route("/login", methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    form = Login()
    if form.validate_on_submit():
        user = db.session.scalar(sa.select(User).where(User.username == form.username.data))
        if user is None or not user.check_password(form.password.data):
            flash('Invalid username or password.')
            return redirect(url_for('login'))
        login_user(user, remember=form.remember_me.data)
        flash(f'Welcome back, {user.username}!')
        return redirect(url_for('index'))
    return render_template('login.html', form=form)


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash('Logged out successfully.')
    return redirect(url_for('login'))


# ── Dashboard ─────────────────────────────────────────────────────────────────

@app.route("/")
@app.route("/index")
@login_required
def index():
    all_preps = db.session.scalars(
        sa.select(Prep).where(Prep.user_id == current_user.id)
    ).all()

    today = datetime.now()
    due_today = sum(1 for p in all_preps if p.next_review_date <= today)
    mastered  = sum(1 for p in all_preps if p.mastered == '5')
    overdue   = sum(1 for p in all_preps if p.next_review_date < today)
    streak    = calculate_streak(current_user.id)

    return render_template(
        "index.html",
        title="Dashboard",
        preps=all_preps,
        due_today=due_today,
        mastered=mastered,
        overdue=overdue,
        streak=streak
    )


# ── Topic CRUD ────────────────────────────────────────────────────────────────

@app.route("/add_prep", methods=['GET', 'POST'])
@login_required
def add_prep():
    form = PrepForm()
    if form.validate_on_submit():
        new_prep = Prep(
            topic=form.topic.data,
            domain=form.domain.data,
            difficulty=form.difficulty.data,
            status=form.status.data,
            mastered=form.mastered.data,
            last_touched=form.last_touched.data,
            deadline=form.deadline.data,
            user=current_user
        )
        db.session.add(new_prep)
        db.session.commit()
        flash(f'"{form.topic.data}" added to your tracker.')
        return redirect(url_for('add_prep'))
    return render_template('addPrep.html', form=form)


@app.route('/topic/<int:topic_id>')
@login_required
def topic_detail(topic_id):
    prep_item = db.session.get(Prep, topic_id)
    # IDOR protection — users can only view their own topics
    if prep_item is None or prep_item.user_id != current_user.id:
        flash('Topic not found.')
        return redirect(url_for('index'))
    return render_template('topic_detail.html', prep=prep_item)


@app.route('/edit/<int:topic_id>', methods=['GET', 'POST'])
@login_required
def edit_topic(topic_id):
    prep_item = db.session.get(Prep, topic_id)
    if prep_item is None or prep_item.user_id != current_user.id:
        flash('Topic not found.')
        return redirect(url_for('index'))

    form = PrepForm(obj=prep_item)
    if form.validate_on_submit():
        prep_item.topic      = form.topic.data
        prep_item.domain     = form.domain.data
        prep_item.difficulty = form.difficulty.data
        prep_item.status     = form.status.data
        prep_item.mastered   = form.mastered.data
        prep_item.last_touched = form.last_touched.data
        prep_item.deadline   = form.deadline.data
        db.session.commit()
        flash(f'"{prep_item.topic}" updated successfully.')
        return redirect(url_for('topic_detail', topic_id=prep_item.id))

    return render_template('edit_topic.html', form=form, prep=prep_item)


@app.route('/delete/<int:topic_id>', methods=['POST'])
@login_required
def delete_topic(topic_id):
    prep_item = db.session.get(Prep, topic_id)
    if prep_item is None or prep_item.user_id != current_user.id:
        flash('Topic not found.')
        return redirect(url_for('index'))
    db.session.delete(prep_item)
    db.session.commit()
    flash(f'"{prep_item.topic}" deleted.')
    return redirect(url_for('index'))


# ── Gemini AI Endpoint ────────────────────────────────────────────────────────

@app.route('/ask_ai/<int:topic_id>', methods=['POST'])
@login_required
def ask_ai(topic_id):
    """
    JSON endpoint called by fetch() in topic_detail.html.
    Receives { "message": "..." } and returns { "reply": "..." }.
    """
    prep_item = db.session.get(Prep, topic_id)
    if prep_item is None or prep_item.user_id != current_user.id:
        return jsonify({'error': 'Topic not found.'}), 404

    data = request.get_json()
    user_message = (data or {}).get('message', '').strip()

    if not user_message:
        return jsonify({'error': 'Message cannot be empty.'}), 400

    reply = ask_gemini(
        topic=prep_item.topic,
        domain=prep_item.domain,
        difficulty=prep_item.difficulty,
        mastered=prep_item.mastered,
        user_message=user_message
    )

    return jsonify({'reply': reply})


# ── Session / Review ──────────────────────────────────────────────────────────

@app.route('/session')
@login_required
def study_session():
    if 'queue' not in flask_session:
        due_preps = db.session.scalars(
            sa.select(Prep).where(
                Prep.next_review_date <= datetime.now(),
                Prep.user_id == current_user.id
            ).order_by(Prep.next_review_date.asc())
        ).all()

        if not due_preps:
            return render_template('session_mode.html', card=None, total=0, remaining=0)

        flask_session['queue'] = [p.id for p in due_preps]
        flask_session['total'] = len(flask_session['queue'])

    queue = flask_session.get('queue', [])
    total = flask_session.get('total', 0)

    if not queue:
        flask_session.pop('queue', None)
        flask_session.pop('total', None)
        return render_template('session_mode.html', card=None, total=total, remaining=0)

    card = db.session.get(Prep, queue[0])
    return render_template('session_mode.html', card=card, total=total, remaining=len(queue))


@app.route('/review/<int:prep_id>/<action>', methods=['POST'])
@login_required
def review_prep(prep_id, action):
    prep_item = db.session.get(Prep, prep_id)
    if prep_item is None or prep_item.user_id != current_user.id:
        flash('Topic not found.')
        return redirect(url_for('index'))

    quality = 4 if action == 'remembered' else 1

    if quality < 3:
        prep_item.consecutive_correct = 0
        prep_item.interval = 1
        prep_item.mastered = str(max(0, int(prep_item.mastered) - 1))
    else:
        prep_item.consecutive_correct += 1
        if prep_item.consecutive_correct >= 3:
            prep_item.mastered = str(min(5, int(prep_item.mastered) + 1))
            prep_item.consecutive_correct = 0

        if prep_item.interval == 1:
            prep_item.interval = 3
        elif prep_item.interval == 3:
            prep_item.interval = 7
        else:
            prep_item.interval = round(prep_item.interval * prep_item.ease_factor)

    new_ease = prep_item.ease_factor + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    prep_item.ease_factor = max(1.3, round(new_ease, 2))
    prep_item.next_review_date = datetime.now() + timedelta(days=prep_item.interval)
    prep_item.last_touched = datetime.now()

    today = date.today()
    existing_log = db.session.scalar(
        sa.select(ReviewLog).where(
            ReviewLog.reviewed_date == today,
            ReviewLog.user_id == current_user.id
        )
    )
    if not existing_log:
        db.session.add(ReviewLog(reviewed_date=today, user_id=current_user.id))

    db.session.commit()

    queue = flask_session.get('queue', [])
    if prep_item.id in queue:
        queue.remove(prep_item.id)
        flask_session['queue'] = queue
        flask_session.modified = True

    return redirect(url_for('study_session'))