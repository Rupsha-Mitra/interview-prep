from typing import Optional
import sqlalchemy as sa
import sqlalchemy.orm as so
from datetime import date
from app import db 
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone
from flask_login import UserMixin
from app import login_manager

class User(UserMixin, db.Model):
    id: so.Mapped[int] = so.mapped_column(primary_key=True)
    
    # nullable=False is automatically assumed by SQLAlchemy 2.0 because we used [str] instead of [Optional[str]]
    username: so.Mapped[str] = so.mapped_column(sa.String(50), unique=True, index=True)
    email: so.Mapped[str] = so.mapped_column(sa.String(100), unique=True, index=True)
    
    # Optional[str] tells SQLAlchemy this column can be empty (nullable=True)
    password_hash: so.Mapped[Optional[str]] = so.mapped_column(sa.String(256))
    
    # In modern SQLAlchemy, lazy='dynamic' is replaced by WriteOnlyMapped
    # backref is also discouraged in favor of explicitly writing the relationship on both models (back_populates)
    preparations: so.Mapped[list['Prep']] = so.relationship(back_populates='user')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User: {self.username}>'
    
@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

    

class Prep(db.Model):
    id: so.Mapped[int] = so.mapped_column(primary_key=True)
    topic: so.Mapped[str] = so.mapped_column(sa.String(200))
    domain : so.Mapped[str] = so.mapped_column(
        sa.Enum('DSA', 'AI/ML', 'Development', 'Projects', 'CS Fundamental', 'System Design', 'Aptitude', name ='domain_name'),
        server_default='DSA'
    )
    difficulty: so.Mapped[str] = so.mapped_column(
        sa.Enum('Easy', 'Medium', 'Hard', name='diff_status'),
        server_default='Easy'
    )
    
    status: so.Mapped[str] = so.mapped_column(
        sa.Enum('Not Started', 'Ongoing', 'Completed', name='prep_status'),
        server_default='Not Started'
    )
    last_touched: so.Mapped[Optional[date]] = so.mapped_column()
    deadline: so.Mapped[Optional[date]] = so.mapped_column()

    mastered : so.Mapped[str] = so.mapped_column(
        sa.Enum( '0', '1', '2', '3', '4', '5', name='mastery_level'),
        server_default='0'
    )
    next_review_date: so.Mapped[datetime] = so.mapped_column(
        sa.DateTime, 
        default=lambda: datetime.now(timezone.utc)
    )
    # In your Prep class, add these two lines alongside your other columns:

    ease_factor: so.Mapped[float] = so.mapped_column(
        sa.Float, 
        default=2.5   # SM-2 standard starting value
    )

    interval: so.Mapped[int] = so.mapped_column(
        sa.Integer, 
        default=1     # Start at 1 day
    )
    consecutive_correct : so.Mapped[int] = so.mapped_column(sa.Integer, default = 0)

    user_id: so.Mapped[int] = so.mapped_column(sa.ForeignKey('user.id'))
    
    # This is the explicit reverse side of the relationship mentioned in the User model
    user: so.Mapped['User'] = so.relationship(back_populates='preparations')

    def __repr__(self):
        return f'<Preparation: {self.topic} - {self.status}>'
    
class ReviewLog(db.Model):
    id : so.Mapped[int] = so.mapped_column(primary_key = True)
    reviewed_date : so.Mapped[date] = so.mapped_column(sa.Date, nullable = False)
    user_id : so.Mapped[int] = so.mapped_column(sa.ForeignKey('user.id'))

    user : so.Mapped['User'] = so.relationship()

    def __repr__(self):
        return f'<ReviewLog: {self.date}>'