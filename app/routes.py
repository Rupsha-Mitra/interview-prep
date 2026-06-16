from app import app
from flask import render_template, redirect, flash, url_for, request
from app.forms import PrepForm, Register, Login
from app import db
import sqlalchemy as sa
import sqlalchemy.orm as so
from app.models import User, Prep, ReviewLog
from datetime import datetime, timezone, timedelta,date
from flask import session as flask_session

def calculate_streak(user_id):
    log = db.session.scalars(
        sa.select(ReviewLog.reviewed_date)
        .where(ReviewLog.user_id == user_id)
        .distinct()
        .order_by(ReviewLog.reviewed_date.desc())
    ).all()

    if not log:
        return 0
    
    streak = 0
    today = date.today()
    expected = today

    for log_date in log:
        if log_date == expected:
            streak = streak + 1
            expected = expected  - timedelta(days=1)
        elif log_date == today - timedelta(days=1) and streak == 0:
            streak = streak + 1
            expected = log_date - timedelta(days=1)
        else:
            break
    return streak




@app.route("/")
@app.route("/index")
def index():
    query = sa.select(Prep)
    all_preps = db.session.scalars(query).all()

    today = datetime.now()

    due_today = sum(1 for p in all_preps if p.next_review_date <= today)
    mastered = sum(1 for p in all_preps if p.mastered == '5')
    overdue = sum(1 for p in all_preps if p.next_review_date < today)

    dummy_user = db.session.scalar(sa.select(User).limit(1))
    streak = calculate_streak(dummy_user.id) if dummy_user else 0


    return render_template("index.html", title="Homepage", preps=all_preps, due_today=due_today, mastered=mastered, overdue=overdue, streak=streak )

@app.route("/add_prep", methods = ['GET', 'POST'])
def add_prep():
    form = PrepForm()
    if form.validate_on_submit():
        dummy_user = db.session.scalar(sa.select(User).limit(1))
        if not dummy_user:
            dummy_user = User(username="test_user", email="test@example.com", password_hash="dummy_hash")
            db.session.add(dummy_user)
            db.session.commit()

        new_prep = Prep(
            topic = form.topic.data,
            domain = form.domain.data,
            difficulty = form.difficulty.data,
            status = form.status.data,
            mastered = form.mastered.data,
            last_touched = form.last_touched.data, 
            deadline = form.deadline.data,
            user = dummy_user
        )

        db.session.add(new_prep)
        db.session.commit()

        flash(f'Successfully added {form.topic.data} to your Tracker!')
        return redirect(url_for('add_prep'))
    return render_template('addPrep.html', form=form)

@app.route("/register", methods=['GET', 'POST'])
def register():
    form = Register()
    if form.validate_on_submit():
        new_user = User(
            username = form.username.data,
            email = form.email.data
        )

        new_user.set_password(form.password.data)
        db.session.add(new_user)
        db.session.commit()
        flash('Registered Successfully! Please log in to continue.')
        return redirect(url_for('index'))
    else:
        print(form.errors)
    return render_template('register.html', form=form)


@app.route("/login", methods=['GET', 'POST'])
def login():
    form = Login()
    if form.validate_on_submit():
        user = db.session.scalar(sa.select(User).where(User.username == form.username.data))
        if user is None or not user.check_password(form.password.data):
            flash('Invalid username or password!')
            return redirect(url_for('login'))
        flash(f'Welcome back, {user.username}!')
        return redirect(url_for('index'))
        
    return render_template('login.html', form=form)

review_intervals = {0:0, 1:1, 2:3, 3:7, 4:14, 5:30}
@app.route('/review/<int:prep_id>/<action>', methods=['POST'])
def review_prep(prep_id, action):
    prep_item = db.session.get(Prep, prep_id)  # Fix #1: correct way to fetch by ID

    if prep_item is None:
        flash('Topic not found!')
        return redirect(url_for('index'))

    # SM-2: translate action into a quality score
    if action == 'remembered':
        quality = 4   # Good recall
    else:
        quality = 1   # Forgot

    # --- SM-2 Algorithm ---

    if quality < 3:
        # Forgot: reset interval, slightly reduce ease
        prep_item.consecutive_correct = 0
        prep_item.interval = 1
        prep_item.mastered = str(max(0, int(prep_item.mastered) - 1))
    else:
        prep_item.consecutive_correct += 1

        if prep_item.consecutive_correct >= 3:
            prep_item.mastered = str(min(5, int(prep_item.mastered) + 1))
            prep_item.consecutive_correct = 0

        if prep_item.interval == 1:
            prep_item.interval = 3        # First success: review in 3 days
        elif prep_item.interval == 3:
            prep_item.interval = 7        # Second success: review in a week
        else:
            # After that, multiply by ease_factor (personalized growth)
            prep_item.interval = round(prep_item.interval * prep_item.ease_factor)
        
        

    # Update ease_factor (SM-2 formula) — clamps at minimum 1.3 to avoid infinite loops
    new_ease = prep_item.ease_factor + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    prep_item.ease_factor = max(1.3, round(new_ease, 2))

    # Schedule the next review
    prep_item.next_review_date = datetime.now() + timedelta(days=prep_item.interval)
    prep_item.last_touched = datetime.now()

    today = date.today()
    dummy_user = db.session.scalar(sa.select(User).limit(1))

    existing_log = db.session.scalar(sa.select(ReviewLog).where(ReviewLog.reviewed_date == today, ReviewLog.user_id == dummy_user.id))

    if not existing_log:
        db.session.add(ReviewLog(reviewed_date=today, user_id=dummy_user.id))

    db.session.commit()

    queue = flask_session.get('queue', [])
    if prep_item.id in queue:
        queue.remove(prep_item.id)
        flask_session['queue'] = queue  # reassign so Flask detects the change
        flask_session.modified = True   # explicitly tell Flask the session changed

    return redirect(url_for('study_session'))

@app.route('/session')
def study_session():
    # First visit: build the queue of due topics
    if 'queue' not in flask_session:
        due_preps = db.session.scalars(
            sa.select(Prep).where(
                Prep.next_review_date <= datetime.now()
            ).order_by(Prep.next_review_date.asc())
        ).all()

        if not due_preps:
            return render_template('session_mode.html', card=None, total=0, remaining=0)

        # Store just the IDs — lightweight, fits in cookie
        flask_session['queue'] = [p.id for p in due_preps]
        flask_session['total'] = len(flask_session['queue'])

    queue = flask_session.get('queue', [])
    total = flask_session.get('total', 0)

    if not queue:
        # Queue exhausted — session complete!
        flask_session.pop('queue', None)
        flask_session.pop('total', None)
        return render_template('session_mode.html', card=None, total=total, remaining=0)

    # Get the next card
    current_id = queue[0]  # peek at front, don't pop yet
    card = db.session.get(Prep, current_id)

    return render_template('session_mode.html', 
                           card=card, 
                           total=total, 
                           remaining=len(queue))

@app.route('/edit/<int:topic_id>', methods=['GET', 'POST'])
def edit_topic(topic_id):
    prep_item = db.session.get(Prep, topic_id)
    if prep_item is None:
        flash('Topic not found!')
        return redirect(url_for('index'))

    form = PrepForm(obj=prep_item)  # pre-populates form with existing data

    if form.validate_on_submit():
        prep_item.topic = form.topic.data
        prep_item.domain = form.domain.data
        prep_item.difficulty = form.difficulty.data
        prep_item.status = form.status.data
        prep_item.mastered = form.mastered.data
        prep_item.last_touched = form.last_touched.data
        prep_item.deadline = form.deadline.data

        db.session.commit()
        flash(f'"{prep_item.topic}" updated successfully!')
        return redirect(url_for('index'))

    return render_template('edit_topic.html', form=form, prep=prep_item)

@app.route('/delete/<int:topic_id>', methods=['POST'])
def delete_topic(topic_id):
    prep_item = db.session.get(Prep, topic_id)
    if prep_item is None:
        flash('Topic not found!')
        return redirect(url_for('index'))
    db.session.delete(prep_item)
    db.session.commit()
    flash(f'"{prep_item.topic}" deleted successfully.')
    return redirect(url_for('index'))