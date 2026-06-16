from flask_wtf import FlaskForm
from wtforms import StringField, SelectField, DateField, SubmitField, PasswordField, BooleanField
from wtforms.validators import DataRequired, Email, EqualTo

class PrepForm(FlaskForm):
    topic = StringField('Add Preparation Topic: ', validators=[DataRequired()])
    domain = SelectField('Domain', choices=[
        ('DSA', 'DSA'),
        ('AI/ML', 'AI/ML'),
        ('Development', 'Development'),
        ('Projects', 'Projects'),
        ('System Design', 'System Design'),
        ('CS Fundamentals', 'CS Fundamentals'),
        ('Aptitude', 'Aptitude')
    ])
    difficulty = SelectField('Difficulty', choices=[
        ('Easy', 'Easy'),
        ('Medium', 'Medium'),
        ('Hard', 'Hard')
    ])
    status = SelectField('Current Status', choices=[
        ('Not Started', 'Not Started'),
        ('Ongoing', 'Ongoing'),
        ('Completed', 'Completed')
    ])
    mastered = SelectField('Mastery Level', choices=[
        ('0', '0'),
        ('1', '1'),
        ('2', '2'),
        ('3', '3'),
        ('4', '4'),
        ('5', '5')
    ])
    last_touched = DateField("Last Touched", format = '%Y-%m-%d')
    deadline = DateField("Deadline", format = '%Y-%m-%d')
    submit = SubmitField('Add to Tracker')

class Register(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    email = StringField('Email Address', validators=[DataRequired(), Email(message="Enter a valid email adress.")])
    password = PasswordField('Password', validators=[DataRequired()])
    confirm_password = PasswordField('Confirm Password', validators=[
        DataRequired(), 
        EqualTo('password', message='Passwords should match')
    ])
    submit = SubmitField('Register')

class Login(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    remember_me  = BooleanField('Remember Me')
    submit = SubmitField('Login')
