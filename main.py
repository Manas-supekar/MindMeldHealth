#!/usr/bin/env python3
# Digital Mental Health Platform - Single Flask App
# Features: PHQ-9/GAD-7 screening, AI chatbot, crisis detection, resource hub, booking, gamification

from flask import Flask, render_template_string, request, jsonify, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import json
import re
import datetime
import hashlib
import secrets

app = Flask(__name__)
# Use a consistent secret key for session management (in production, use environment variable)
app.secret_key = 'mental-health-platform-secret-key-2025-secure'

# Database initialization
def init_db():
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    
    # Users table for gamification
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_hash TEXT UNIQUE NOT NULL,
        email TEXT UNIQUE,
        password_hash TEXT,
        total_points INTEGER DEFAULT 0,
        badges TEXT DEFAULT '[]',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        is_registered BOOLEAN DEFAULT FALSE
    )''')
    
    # Screening results table
    c.execute('''CREATE TABLE IF NOT EXISTS screenings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_hash TEXT,
        screening_type TEXT NOT NULL,
        responses TEXT NOT NULL,
        score INTEGER NOT NULL,
        interpretation TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    # Bookings table
    c.execute('''CREATE TABLE IF NOT EXISTS bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL,
        preferred_slot TEXT NOT NULL,
        counsellor TEXT NOT NULL,
        message TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    # Crisis alerts table
    c.execute('''CREATE TABLE IF NOT EXISTS crisis_alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_hash TEXT,
        message TEXT NOT NULL,
        alert_type TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    # Resource completions table
    c.execute('''CREATE TABLE IF NOT EXISTS resource_completions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_hash TEXT NOT NULL,
        resource_id TEXT NOT NULL,
        resource_type TEXT NOT NULL,
        completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    # Insert sample resources if not exists
    c.execute('''CREATE TABLE IF NOT EXISTS resources (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        resource_type TEXT NOT NULL,
        language TEXT NOT NULL,
        url TEXT,
        content TEXT
    )''')
    
    # Insert sample resources
    sample_resources = [
        ("Deep Breathing Exercise", "5-minute guided breathing exercise for stress relief", "audio", "English", "#", "Focus on your breath for relaxation"),
        ("Mindfulness Meditation", "10-minute mindfulness session", "video", "English", "#", "Practice present moment awareness"),
        ("Sleep Hygiene Guide", "Comprehensive guide to better sleep habits", "pdf", "English", "#", "Tips for improving sleep quality"),
        ("Ejercicio de Respiración", "Ejercicio de respiración guiada de 5 minutos", "audio", "Spanish", "#", "Enfócate en tu respiración para relajarte"),
        ("Guide de Méditation", "Session de pleine conscience de 10 minutes", "video", "French", "#", "Pratique de la conscience du moment présent"),
        ("Anxiety Coping Strategies", "Practical techniques for managing anxiety", "pdf", "English", "#", "Evidence-based strategies for anxiety management")
    ]
    
    for resource in sample_resources:
        c.execute('''INSERT OR IGNORE INTO resources (title, description, resource_type, language, url, content) 
                     VALUES (?, ?, ?, ?, ?, ?)''', resource)
    
    conn.commit()
    conn.close()

# User management functions
def get_or_create_user():
    if 'user_hash' not in session:
        session['user_hash'] = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('INSERT OR IGNORE INTO users (user_hash) VALUES (?)', (session['user_hash'],))
    conn.commit()
    conn.close()
    
    return session['user_hash']

# Authentication functions
def get_current_user():
    """Get current user data including registration status"""
    user_hash = get_or_create_user()
    
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('SELECT * FROM users WHERE user_hash = ?', (user_hash,))
    user = c.fetchone()
    conn.close()
    
    if user:
        return {
            'id': user[0],
            'user_hash': user[1],
            'email': user[2],
            'is_registered': user[7],
            'total_points': user[4],
            'badges': json.loads(user[5])
        }
    return None

def register_user(email, password):
    """Register a new user with email and password"""
    user_hash = session.get('user_hash') or hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    password_hash = generate_password_hash(password)
    
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    
    try:
        # Check if email already exists
        c.execute('SELECT id FROM users WHERE email = ?', (email,))
        if c.fetchone():
            return False, "Email already registered"
        
        # Update existing anonymous user or create new one
        c.execute('SELECT id FROM users WHERE user_hash = ?', (user_hash,))
        existing_user = c.fetchone()
        
        if existing_user:
            # Update anonymous user with registration details
            c.execute('''UPDATE users SET email = ?, password_hash = ?, is_registered = TRUE 
                        WHERE user_hash = ?''', (email, password_hash, user_hash))
        else:
            # Create new registered user
            c.execute('''INSERT INTO users (user_hash, email, password_hash, is_registered) 
                        VALUES (?, ?, ?, TRUE)''', (user_hash, email, password_hash))
        
        conn.commit()
        session['user_hash'] = user_hash
        session['user_email'] = email
        return True, "Registration successful"
        
    except sqlite3.IntegrityError:
        return False, "Email already registered"
    finally:
        conn.close()

def login_user(email, password):
    """Login user with email and password"""
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('SELECT user_hash, password_hash FROM users WHERE email = ? AND is_registered = TRUE', (email,))
    user = c.fetchone()
    conn.close()
    
    if user and check_password_hash(user[1], password):
        session['user_hash'] = user[0]
        session['user_email'] = email
        return True, "Login successful"
    
    return False, "Invalid email or password"

def add_points(user_hash, points, badge=None):
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    
    # Ensure user exists first
    c.execute('INSERT OR IGNORE INTO users (user_hash) VALUES (?)', (user_hash,))
    
    # Add points
    c.execute('UPDATE users SET total_points = total_points + ? WHERE user_hash = ?', (points, user_hash))
    
    # Add badge if provided
    if badge:
        c.execute('SELECT badges FROM users WHERE user_hash = ?', (user_hash,))
        result = c.fetchone()
        if result:
            badges = json.loads(result[0] or '[]')  # Handle None case
            if badge not in badges:
                badges.append(badge)
                c.execute('UPDATE users SET badges = ? WHERE user_hash = ?', (json.dumps(badges), user_hash))
    
    conn.commit()
    conn.close()
    

# Crisis detection function
def detect_crisis(text):
    crisis_keywords = [
        r'\b(suicide|suicidal|kill myself|end it all|can\'t go on|hopeless|worthless|better off dead)\b',
        r'\b(no point|give up|can\'t take|hate myself|want to die|tired of living)\b',
        r'\b(self harm|cut myself|hurt myself|overdose|jump off)\b'
    ]
    
    text_lower = text.lower()
    for pattern in crisis_keywords:
        if re.search(pattern, text_lower):
            return True
    return False

def log_crisis_alert(user_hash, message, alert_type):
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('INSERT INTO crisis_alerts (user_hash, message, alert_type) VALUES (?, ?, ?)',
              (user_hash, message, alert_type))
    conn.commit()
    conn.close()

# PHQ-9 and GAD-7 scoring functions
def calculate_phq9_score(responses):
    score = sum(int(r) for r in responses)
    if score >= 20:
        interpretation = "Severe depression - Immediate professional help recommended"
    elif score >= 15:
        interpretation = "Moderately severe depression - Professional consultation advised"
    elif score >= 10:
        interpretation = "Moderate depression - Consider professional support"
    elif score >= 5:
        interpretation = "Mild depression - Monitor symptoms"
    else:
        interpretation = "Minimal depression symptoms"
    
    return score, interpretation

def calculate_gad7_score(responses):
    score = sum(int(r) for r in responses)
    if score >= 15:
        interpretation = "Severe anxiety - Professional help strongly recommended"
    elif score >= 10:
        interpretation = "Moderate anxiety - Consider professional consultation"
    elif score >= 5:
        interpretation = "Mild anxiety - Monitor symptoms"
    else:
        interpretation = "Minimal anxiety symptoms"
    
    return score, interpretation

# AI Chatbot responses
def get_chatbot_response(message):
    user_hash = get_or_create_user()
    
    # Crisis detection
    if detect_crisis(message):
        log_crisis_alert(user_hash, message, "chatbot_crisis")
        return {
            "response": "I'm concerned about what you've shared. Please reach out for immediate help:",
            "crisis": True,
            "helplines": {
                "US": "988 Suicide & Crisis Lifeline",
                "UK": "116 123 Samaritans",
                "India": "1860-2662-345 Vandrevala Foundation",
                "International": "https://findahelpline.com"
            }
        }
    
    message_lower = message.lower()
    
    # Stress responses
    if any(word in message_lower for word in ['stress', 'stressed', 'pressure', 'overwhelmed']):
        return {
            "response": "I understand you're feeling stressed. Here are some coping strategies: 1) Take slow, deep breaths 2) Try progressive muscle relaxation 3) Take short breaks throughout your day 4) Practice mindfulness 5) Talk to someone you trust. Would you like me to guide you through a breathing exercise?",
            "crisis": False
        }
    
    # Anxiety responses
    if any(word in message_lower for word in ['anxious', 'anxiety', 'worried', 'panic', 'nervous']):
        return {
            "response": "Anxiety can be challenging. Try these techniques: 1) Ground yourself using the 5-4-3-2-1 technique (5 things you see, 4 you touch, 3 you hear, 2 you smell, 1 you taste) 2) Practice box breathing (4 counts in, hold 4, out 4, hold 4) 3) Challenge negative thoughts 4) Move your body gently. Remember, anxiety is temporary and you can manage it.",
            "crisis": False
        }
    
    # Sleep responses
    if any(word in message_lower for word in ['sleep', 'insomnia', 'tired', 'exhausted', 'can\'t sleep']):
        return {
            "response": "Sleep issues can affect your well-being. Try these sleep hygiene tips: 1) Keep a consistent sleep schedule 2) Create a relaxing bedtime routine 3) Avoid screens 1 hour before bed 4) Keep your room cool and dark 5) Limit caffeine after 2 PM 6) Try relaxation techniques before bed. Good sleep is essential for mental health.",
            "crisis": False
        }
    
    # Depression responses
    if any(word in message_lower for word in ['depressed', 'sad', 'down', 'lonely', 'empty']):
        return {
            "response": "I hear that you're going through a difficult time. These feelings are valid and you're not alone. Consider: 1) Reaching out to friends or family 2) Engaging in small, manageable activities 3) Getting some sunlight and fresh air 4) Practicing self-compassion 5) Seeking professional support if feelings persist. Small steps can make a difference.",
            "crisis": False
        }
    
    # Default response
    return {
        "response": "Thank you for sharing. I'm here to listen and provide support. If you're experiencing stress, anxiety, sleep issues, or any other mental health concerns, I can offer some coping strategies. How are you feeling today?",
        "crisis": False
    }

# Theme management
def get_theme():
    return session.get('theme', 'light')

@app.route('/toggle_theme')
def toggle_theme():
    current_theme = get_theme()
    new_theme = 'dark' if current_theme == 'light' else 'light'
    session['theme'] = new_theme
    return redirect(request.referrer or '/')

# Authentication routes
@app.route('/signin', methods=['GET', 'POST'])
def signin():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        
        if not email or not password:
            flash('Email and password are required', 'error')
        else:
            success, message = login_user(email, password)
            if success:
                flash(message, 'success')
                return redirect(url_for('home'))
            else:
                flash(message, 'error')
    
    template = get_base_template().replace('{% block content %}{% endblock %}', '''
    <div class="row justify-content-center">
        <div class="col-md-6">
            <div class="card">
                <div class="card-header bg-primary text-white text-center">
                    <h3><i class="fas fa-sign-in-alt"></i> Sign In</h3>
                </div>
                <div class="card-body">
                    <p class="text-center mb-4">Sign in to save your progress and access your mental health journey across devices.</p>
                    
                    <form method="POST">
                        <div class="mb-3">
                            <label for="email" class="form-label">Email</label>
                            <input type="email" class="form-control" id="email" name="email" required 
                                   placeholder="your@email.com">
                        </div>
                        <div class="mb-3">
                            <label for="password" class="form-label">Password</label>
                            <input type="password" class="form-control" id="password" name="password" required 
                                   placeholder="Your password">
                        </div>
                        <button type="submit" class="btn btn-primary w-100">
                            <i class="fas fa-sign-in-alt"></i> Sign In
                        </button>
                    </form>
                    
                    <div class="text-center mt-3">
                        <p>Don't have an account? <a href="/signup">Sign up here</a></p>
                    </div>
                    
                    <div class="alert alert-info mt-3">
                        <small><i class="fas fa-shield-alt"></i> We only require an email and password. No personal names or details needed for privacy.</small>
                    </div>
                </div>
            </div>
        </div>
    </div>
    ''')
    return render_template_string(template)

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        
        if not email or not password or not confirm_password:
            flash('All fields are required', 'error')
        elif password != confirm_password:
            flash('Passwords do not match', 'error')
        elif len(password) < 6:
            flash('Password must be at least 6 characters', 'error')
        else:
            success, message = register_user(email, password)
            if success:
                flash(message, 'success')
                return redirect(url_for('home'))
            else:
                flash(message, 'error')
    
    template = get_base_template().replace('{% block content %}{% endblock %}', '''
    <div class="row justify-content-center">
        <div class="col-md-6">
            <div class="card">
                <div class="card-header bg-success text-white text-center">
                    <h3><i class="fas fa-user-plus"></i> Sign Up</h3>
                </div>
                <div class="card-body">
                    <p class="text-center mb-4">Create an account to save your mental health progress and access your journey from any device.</p>
                    
                    <form method="POST">
                        <div class="mb-3">
                            <label for="email" class="form-label">Email</label>
                            <input type="email" class="form-control" id="email" name="email" required 
                                   placeholder="your@email.com">
                            <div class="form-text">We'll never share your email with anyone else.</div>
                        </div>
                        <div class="mb-3">
                            <label for="password" class="form-label">Password</label>
                            <input type="password" class="form-control" id="password" name="password" required 
                                   placeholder="At least 6 characters" minlength="6">
                        </div>
                        <div class="mb-3">
                            <label for="confirm_password" class="form-label">Confirm Password</label>
                            <input type="password" class="form-control" id="confirm_password" name="confirm_password" required 
                                   placeholder="Confirm your password">
                        </div>
                        <button type="submit" class="btn btn-success w-100">
                            <i class="fas fa-user-plus"></i> Create Account
                        </button>
                    </form>
                    
                    <div class="text-center mt-3">
                        <p>Already have an account? <a href="/signin">Sign in here</a></p>
                    </div>
                    
                    <div class="alert alert-info mt-3">
                        <small><i class="fas fa-shield-alt"></i> <strong>Privacy First:</strong> We only ask for email and password. No names, phone numbers, or personal details required. Your mental health journey stays private.</small>
                    </div>
                </div>
            </div>
        </div>
    </div>
    ''')
    return render_template_string(template)

@app.route('/logout')
def logout():
    session.pop('user_email', None)
    flash('You have been logged out', 'success')
    return redirect(url_for('home'))

# HTML Templates as strings (for single-file app)
def get_base_template():
    theme = get_theme()
    
    if theme == 'dark':
        navbar_class = "navbar-dark bg-dark"
        body_class = "bg-dark text-light"
        card_class = "bg-dark text-light"
        theme_icon = "fas fa-sun"
        theme_text = "Light Mode"
    else:
        navbar_class = "navbar-dark bg-primary"
        body_class = ""
        card_class = ""
        theme_icon = "fas fa-moon"
        theme_text = "Dark Mode"
    
    base_html = f'''
<!DOCTYPE html>
<html lang="en" data-bs-theme="{theme}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Mental Health Platform</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css" rel="stylesheet">
    <style>
        .crisis-alert {{
            background: linear-gradient(45deg, #ff6b6b, #ff8e8e);
            color: white;
            padding: 20px;
            border-radius: 10px;
            margin: 20px 0;
            border: 2px solid #ff4444;
        }}
        .badge-item {{
            background: linear-gradient(45deg, #4ecdc4, #44a08d);
            color: white;
            padding: 10px 15px;
            margin: 5px;
            border-radius: 20px;
            display: inline-block;
        }}
        .resource-card {{
            transition: transform 0.3s;
        }}
        .resource-card:hover {{
            transform: translateY(-5px);
        }}
        .points-display {{
            background: linear-gradient(45deg, #667eea, #764ba2);
            color: white;
            padding: 15px;
            border-radius: 10px;
            text-align: center;
        }}
        
        /* Dark mode specific styles */
        [data-bs-theme="dark"] .card {{
            background-color: #2d3748;
            border-color: #4a5568;
        }}
        [data-bs-theme="dark"] .form-control, [data-bs-theme="dark"] .form-select {{
            background-color: #4a5568;
            border-color: #6c757d;
            color: #fff;
        }}
        [data-bs-theme="dark"] .form-control:focus, [data-bs-theme="dark"] .form-select:focus {{
            background-color: #4a5568;
            border-color: #80bdff;
            color: #fff;
        }}
    </style>
</head>
<body class="{body_class}">
    <nav class="navbar navbar-expand-lg {navbar_class}">
        <div class="container">
            <a class="navbar-brand" href="/"><i class="fas fa-heart"></i> Mental Health Platform</a>
            <div class="navbar-nav ms-auto">
                <a class="nav-link" href="/">Home</a>
                <a class="nav-link" href="/screening">Screening</a>
                <a class="nav-link" href="/chatbot">AI Support</a>
                <a class="nav-link" href="/resources">Resources</a>
                <a class="nav-link" href="/booking">Book Counselor</a>
                <a class="nav-link" href="/progress">My Progress</a>
                <a class="nav-link" href="/toggle_theme"><i class="{theme_icon}"></i> {theme_text}</a>
                <div class="navbar-nav ms-2">
                    {{% if session.get('user_email') %}}
                        <span class="nav-link text-light"><i class="fas fa-user-circle"></i> {{{{ session.get('user_email') }}}}</span>
                        <a class="nav-link" href="/logout">Logout</a>
                    {{% else %}}
                        <a class="nav-link" href="/signin">Sign In</a>
                        <a class="nav-link" href="/signup">Sign Up</a>
                    {{% endif %}}
                </div>
            </div>
        </div>
    </nav>
    
    <div class="container mt-4">
''' + '''
        {% with messages = get_flashed_messages(with_categories=true) %}
            {% if messages %}
                {% for category, message in messages %}
                    <div class="alert alert-{{ 'danger' if category == 'error' else 'success' }} alert-dismissible fade show">
                        {{ message }}
                        <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
                    </div>
                {% endfor %}
            {% endif %}
        {% endwith %}
        
        {% block content %}{% endblock %}
    </div>
    
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    {% block scripts %}{% endblock %}
</body>
</html>
'''
    return base_html

def get_home_template():
    return '''
<div class="row">
    <div class="col-md-8">
        <div class="jumbotron bg-light p-5 rounded">
            <h1 class="display-4">Welcome to Your Mental Health Hub</h1>
            <p class="lead">A safe, confidential space for mental health support and resources.</p>
            <hr class="my-4">
            <p>Take screenings, chat with our AI support, access resources, and track your progress.</p>
        </div>
        
        <div class="row mt-4">
            <div class="col-md-6 mb-3">
                <div class="card h-100">
                    <div class="card-body text-center">
                        <i class="fas fa-clipboard-check fa-3x text-primary mb-3"></i>
                        <h5>Mental Health Screening</h5>
                        <p>Take PHQ-9 or GAD-7 assessments to understand your mental health status.</p>
                        <a href="/screening" class="btn btn-primary">Start Screening</a>
                    </div>
                </div>
            </div>
            <div class="col-md-6 mb-3">
                <div class="card h-100">
                    <div class="card-body text-center">
                        <i class="fas fa-robot fa-3x text-success mb-3"></i>
                        <h5>AI Mental Health Support</h5>
                        <p>Chat with our AI assistant for immediate support and coping strategies.</p>
                        <a href="/chatbot" class="btn btn-success">Chat Now</a>
                    </div>
                </div>
            </div>
        </div>
        
        <div class="row">
            <div class="col-md-6 mb-3">
                <div class="card h-100">
                    <div class="card-body text-center">
                        <i class="fas fa-book fa-3x text-info mb-3"></i>
                        <h5>Resource Library</h5>
                        <p>Access audio, video, and PDF resources in multiple languages.</p>
                        <a href="/resources" class="btn btn-info">Browse Resources</a>
                    </div>
                </div>
            </div>
            <div class="col-md-6 mb-3">
                <div class="card h-100">
                    <div class="card-body text-center">
                        <i class="fas fa-calendar-alt fa-3x text-warning mb-3"></i>
                        <h5>Book Counselor</h5>
                        <p>Schedule a confidential session with a professional counselor.</p>
                        <a href="/booking" class="btn btn-warning">Book Session</a>
                    </div>
                </div>
            </div>
        </div>
    </div>
    
    <div class="col-md-4">
        {% if user_data %}
        <div class="points-display mb-4">
            <h5><i class="fas fa-star"></i> Your Progress</h5>
            <h3>{{ user_data.total_points }} Points</h3>
            <p>Keep going! Every step counts.</p>
            <a href="/progress" class="btn btn-light btn-sm">View Details</a>
        </div>
        {% endif %}
        
        <div class="card">
            <div class="card-header bg-danger text-white">
                <h5><i class="fas fa-exclamation-triangle"></i> Crisis Support</h5>
            </div>
            <div class="card-body">
                <p><strong>If you're in crisis, please reach out immediately:</strong></p>
                <ul class="list-unstyled">
                    <li><i class="fas fa-phone"></i> <strong>US:</strong> 988 Suicide & Crisis Lifeline</li>
                    <li><i class="fas fa-phone"></i> <strong>UK:</strong> 116 123 Samaritans</li>
                    <li><i class="fas fa-phone"></i> <strong>India:</strong> 1860-2662-345 Vandrevala Foundation</li>
                    <li><i class="fas fa-globe"></i> <a href="https://findahelpline.com" target="_blank">International Helplines</a></li>
                </ul>
            </div>
        </div>
    </div>
</div>
'''

# Routes
@app.route('/')
def home():
    user_hash = get_or_create_user()
    
    # Get user data for progress display
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('SELECT total_points, badges FROM users WHERE user_hash = ?', (user_hash,))
    result = c.fetchone()
    conn.close()
    
    user_data = None
    if result:
        user_data = {
            'total_points': result[0],
            'badges': json.loads(result[1])
        }
    
    template = get_base_template().replace('{% block content %}{% endblock %}', get_home_template())
    return render_template_string(template, user_data=user_data)

@app.route('/screening')
def screening():
    template = get_base_template().replace('{% block content %}{% endblock %}', '''
    <h2><i class="fas fa-clipboard-check"></i> Mental Health Screening</h2>
    <p class="lead">Choose a screening assessment to better understand your mental health status.</p>
    
    <div class="row">
        <div class="col-md-6">
            <div class="card">
                <div class="card-header bg-primary text-white">
                    <h4>PHQ-9 Depression Screening</h4>
                </div>
                <div class="card-body">
                    <p>The Patient Health Questionnaire-9 (PHQ-9) is a tool to help identify symptoms of depression.</p>
                    <a href="/screening/phq9" class="btn btn-primary">Take PHQ-9</a>
                </div>
            </div>
        </div>
        <div class="col-md-6">
            <div class="card">
                <div class="card-header bg-success text-white">
                    <h4>GAD-7 Anxiety Screening</h4>
                </div>
                <div class="card-body">
                    <p>The Generalized Anxiety Disorder-7 (GAD-7) helps identify symptoms of anxiety disorders.</p>
                    <a href="/screening/gad7" class="btn btn-success">Take GAD-7</a>
                </div>
            </div>
        </div>
    </div>
    
    <div class="alert alert-info mt-4">
        <h5><i class="fas fa-info-circle"></i> Important Note</h5>
        <p>These screenings are for educational purposes and are not a substitute for professional diagnosis. If you're experiencing significant distress, please consult with a mental health professional.</p>
    </div>
    ''')
    return render_template_string(template)

@app.route('/screening/phq9')
def phq9_form():
    questions = [
        "Little interest or pleasure in doing things",
        "Feeling down, depressed, or hopeless",
        "Trouble falling or staying asleep, or sleeping too much",
        "Feeling tired or having little energy",
        "Poor appetite or overeating",
        "Feeling bad about yourself or that you are a failure or have let yourself or your family down",
        "Trouble concentrating on things, such as reading the newspaper or watching television",
        "Moving or speaking so slowly that other people could have noticed, or the opposite",
        "Thoughts that you would be better off dead, or of hurting yourself"
    ]
    
    question_html = ''
    for i, question in enumerate(questions):
        question_html += f'''
        <div class="card mb-3">
            <div class="card-body">
                <h6>{i+1}. {question}</h6>
                <div class="form-check">
                    <input class="form-check-input" type="radio" name="q{i}" value="0" id="q{i}_0" required>
                    <label class="form-check-label" for="q{i}_0">Not at all</label>
                </div>
                <div class="form-check">
                    <input class="form-check-input" type="radio" name="q{i}" value="1" id="q{i}_1">
                    <label class="form-check-label" for="q{i}_1">Several days</label>
                </div>
                <div class="form-check">
                    <input class="form-check-input" type="radio" name="q{i}" value="2" id="q{i}_2">
                    <label class="form-check-label" for="q{i}_2">More than half the days</label>
                </div>
                <div class="form-check">
                    <input class="form-check-input" type="radio" name="q{i}" value="3" id="q{i}_3">
                    <label class="form-check-label" for="q{i}_3">Nearly every day</label>
                </div>
            </div>
        </div>
        '''
    
    template = get_base_template().replace('{% block content %}{% endblock %}', f'''
    <h2><i class="fas fa-clipboard-check"></i> PHQ-9 Depression Screening</h2>
    <p class="lead">Over the last 2 weeks, how often have you been bothered by any of the following problems?</p>
    
    <form method="POST" action="/screening/phq9/submit">
        {question_html}
        
        <button type="submit" class="btn btn-primary btn-lg">Submit Screening</button>
        <a href="/screening" class="btn btn-secondary btn-lg ms-2">Back</a>
    </form>
    ''')
    return render_template_string(template)

@app.route('/screening/phq9/submit', methods=['POST'])
def phq9_submit():
    user_hash = get_or_create_user()
    responses = [request.form.get(f'q{i}', '0') for i in range(9)]
    score, interpretation = calculate_phq9_score(responses)
    
    # Check for crisis response on question 9 (suicidal thoughts)
    crisis_detected = False
    if int(responses[8]) >= 1:  # Question 9: thoughts of being better off dead or hurting yourself
        crisis_detected = True
        log_crisis_alert(user_hash, f"PHQ-9 screening detected suicidal thoughts (Q9 score: {responses[8]})", "screening_crisis")
    
    # Store results
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('INSERT INTO screenings (user_hash, screening_type, responses, score, interpretation) VALUES (?, ?, ?, ?, ?)',
              (user_hash, 'PHQ-9', json.dumps(responses), score, interpretation))
    conn.commit()
    conn.close()
    
    # Award points and possibly badge
    add_points(user_hash, 10)
    if score >= 15:
        add_points(user_hash, 0, "Mental Health Warrior")
    
    crisis_alert_html = ''
    if crisis_detected:
        crisis_alert_html = '''
        <div class="crisis-alert mb-4">
            <h4><i class="fas fa-exclamation-triangle"></i> Immediate Support Available</h4>
            <p><strong>Your responses indicate you may be having thoughts of self-harm. Please reach out for immediate help:</strong></p>
            <ul>
                <li><strong>US:</strong> 988 Suicide & Crisis Lifeline</li>
                <li><strong>UK:</strong> 116 123 Samaritans</li>
                <li><strong>India:</strong> 1860-2662-345 Vandrevala Foundation</li>
                <li><strong>Emergency:</strong> Call 911/999/112</li>
                <li><strong>International:</strong> <a href="https://findahelpline.com" target="_blank" style="color: white;">Find local helpline</a></li>
            </ul>
            <p>You are not alone. Professional help is available 24/7.</p>
        </div>
        '''
    
    template = get_base_template().replace('{% block content %}{% endblock %}', f'''
    <h2><i class="fas fa-chart-line"></i> PHQ-9 Results</h2>
    
    {crisis_alert_html}
    
    <div class="row">
        <div class="col-md-8">
            <div class="card">
                <div class="card-header bg-primary text-white">
                    <h4>Your Results</h4>
                </div>
                <div class="card-body">
                    <h3>Score: {score}/27</h3>
                    <p class="lead">{interpretation}</p>
                    
                    <div class="progress mb-3">
                        <div class="progress-bar {'bg-success' if score < 5 else 'bg-warning' if score < 15 else 'bg-danger'}" 
                             style="width: {min(score/27*100, 100)}%"></div>
                    </div>
                    
                    <p><strong>Points Earned:</strong> +10 points for completing screening!</p>
                    
                    {'<div class="alert alert-warning"><strong>Recommendation:</strong> Consider speaking with a mental health professional about your results.</div>' if score >= 10 else ''}
                </div>
            </div>
        </div>
        
        <div class="col-md-4">
            <div class="card">
                <div class="card-header bg-info text-white">
                    <h5>Next Steps</h5>
                </div>
                <div class="card-body">
                    <ul class="list-unstyled">
                        <li><a href="/chatbot" class="btn btn-sm btn-outline-primary mb-2 w-100">Chat with AI Support</a></li>
                        <li><a href="/resources" class="btn btn-sm btn-outline-info mb-2 w-100">Browse Resources</a></li>
                        <li><a href="/booking" class="btn btn-sm btn-outline-warning mb-2 w-100">Book Counselor</a></li>
                        <li><a href="/screening/gad7" class="btn btn-sm btn-outline-success w-100">Take GAD-7</a></li>
                    </ul>
                </div>
            </div>
        </div>
    </div>
    
    <div class="mt-3">
        <a href="/screening" class="btn btn-secondary">Take Another Screening</a>
        <a href="/" class="btn btn-primary">Return Home</a>
    </div>
    ''')
    return render_template_string(template)

@app.route('/screening/gad7')
def gad7_form():
    questions = [
        "Feeling nervous, anxious, or on edge",
        "Not being able to stop or control worrying",
        "Worrying too much about different things",
        "Trouble relaxing",
        "Being so restless that it is hard to sit still",
        "Becoming easily annoyed or irritable",
        "Feeling afraid, as if something awful might happen"
    ]
    
    question_html = ''
    for i, question in enumerate(questions):
        question_html += f'''
        <div class="card mb-3">
            <div class="card-body">
                <h6>{i+1}. {question}</h6>
                <div class="form-check">
                    <input class="form-check-input" type="radio" name="q{i}" value="0" id="gq{i}_0" required>
                    <label class="form-check-label" for="gq{i}_0">Not at all</label>
                </div>
                <div class="form-check">
                    <input class="form-check-input" type="radio" name="q{i}" value="1" id="gq{i}_1">
                    <label class="form-check-label" for="gq{i}_1">Several days</label>
                </div>
                <div class="form-check">
                    <input class="form-check-input" type="radio" name="q{i}" value="2" id="gq{i}_2">
                    <label class="form-check-label" for="gq{i}_2">More than half the days</label>
                </div>
                <div class="form-check">
                    <input class="form-check-input" type="radio" name="q{i}" value="3" id="gq{i}_3">
                    <label class="form-check-label" for="gq{i}_3">Nearly every day</label>
                </div>
            </div>
        </div>
        '''
    
    template = get_base_template().replace('{% block content %}{% endblock %}', f'''
    <h2><i class="fas fa-clipboard-check"></i> GAD-7 Anxiety Screening</h2>
    <p class="lead">Over the last 2 weeks, how often have you been bothered by the following problems?</p>
    
    <form method="POST" action="/screening/gad7/submit">
        {question_html}
        
        <button type="submit" class="btn btn-success btn-lg">Submit Screening</button>
        <a href="/screening" class="btn btn-secondary btn-lg ms-2">Back</a>
    </form>
    ''')
    return render_template_string(template)

@app.route('/screening/gad7/submit', methods=['POST'])
def gad7_submit():
    user_hash = get_or_create_user()
    responses = [request.form.get(f'q{i}', '0') for i in range(7)]
    score, interpretation = calculate_gad7_score(responses)
    
    # Store results
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('INSERT INTO screenings (user_hash, screening_type, responses, score, interpretation) VALUES (?, ?, ?, ?, ?)',
              (user_hash, 'GAD-7', json.dumps(responses), score, interpretation))
    conn.commit()
    conn.close()
    
    # Award points and possibly badge
    add_points(user_hash, 10)
    if score >= 10:
        add_points(user_hash, 0, "Anxiety Awareness")
    
    template = get_base_template().replace('{% block content %}{% endblock %}', f'''
    <h2><i class="fas fa-chart-line"></i> GAD-7 Results</h2>
    
    <div class="row">
        <div class="col-md-8">
            <div class="card">
                <div class="card-header bg-success text-white">
                    <h4>Your Results</h4>
                </div>
                <div class="card-body">
                    <h3>Score: {score}/21</h3>
                    <p class="lead">{interpretation}</p>
                    
                    <div class="progress mb-3">
                        <div class="progress-bar {'bg-success' if score < 5 else 'bg-warning' if score < 15 else 'bg-danger'}" 
                             style="width: {min(score/21*100, 100)}%"></div>
                    </div>
                    
                    <p><strong>Points Earned:</strong> +10 points for completing screening!</p>
                    
                    {'<div class="alert alert-warning"><strong>Recommendation:</strong> Consider speaking with a mental health professional about your anxiety symptoms.</div>' if score >= 10 else ''}
                </div>
            </div>
        </div>
        
        <div class="col-md-4">
            <div class="card">
                <div class="card-header bg-info text-white">
                    <h5>Next Steps</h5>
                </div>
                <div class="card-body">
                    <ul class="list-unstyled">
                        <li><a href="/chatbot" class="btn btn-sm btn-outline-primary mb-2 w-100">Chat with AI Support</a></li>
                        <li><a href="/resources" class="btn btn-sm btn-outline-info mb-2 w-100">Browse Resources</a></li>
                        <li><a href="/booking" class="btn btn-sm btn-outline-warning mb-2 w-100">Book Counselor</a></li>
                        <li><a href="/screening/phq9" class="btn btn-sm btn-outline-primary w-100">Take PHQ-9</a></li>
                    </ul>
                </div>
            </div>
        </div>
    </div>
    
    <div class="mt-3">
        <a href="/screening" class="btn btn-secondary">Take Another Screening</a>
        <a href="/" class="btn btn-primary">Return Home</a>
    </div>
    ''')
    return render_template_string(template)

@app.route('/chatbot')
def chatbot():
    template = get_base_template().replace('{% block content %}{% endblock %}', '''
    <h2><i class="fas fa-robot"></i> AI Mental Health Support</h2>
    <p class="lead">Chat with our AI assistant for immediate support and coping strategies.</p>
    
    <div class="row">
        <div class="col-md-8">
            <div class="card">
                <div class="card-header bg-primary text-white">
                    <h5><i class="fas fa-comments"></i> Chat Interface</h5>
                </div>
                <div class="card-body" style="height: 400px; overflow-y: auto;" id="chat-messages">
                    <div class="alert alert-info">
                        <strong>AI Assistant:</strong> Hello! I'm here to provide mental health support and coping strategies. How are you feeling today?
                    </div>
                </div>
                <div class="card-footer">
                    <div class="input-group">
                        <input type="text" class="form-control" id="chat-input" placeholder="Type your message here..." maxlength="500">
                        <button class="btn btn-primary" type="button" id="send-btn">Send</button>
                    </div>
                </div>
            </div>
        </div>
        
        <div class="col-md-4">
            <div class="card">
                <div class="card-header bg-success text-white">
                    <h5><i class="fas fa-lightbulb"></i> Quick Tips</h5>
                </div>
                <div class="card-body">
                    <ul class="list-unstyled">
                        <li class="mb-2"><i class="fas fa-check text-success"></i> Share how you're feeling</li>
                        <li class="mb-2"><i class="fas fa-check text-success"></i> Ask for coping strategies</li>
                        <li class="mb-2"><i class="fas fa-check text-success"></i> Discuss stress, anxiety, or sleep</li>
                        <li class="mb-2"><i class="fas fa-check text-success"></i> Be honest about your feelings</li>
                    </ul>
                </div>
            </div>
            
            <div class="card mt-3">
                <div class="card-header bg-danger text-white">
                    <h5><i class="fas fa-exclamation-triangle"></i> Crisis Resources</h5>
                </div>
                <div class="card-body">
                    <p><small>If you're in immediate danger:</small></p>
                    <ul class="list-unstyled small">
                        <li><strong>US:</strong> 988 Suicide & Crisis Lifeline</li>
                        <li><strong>UK:</strong> 116 123 Samaritans</li>
                        <li><strong>India:</strong> 1860-2662-345 Vandrevala Foundation</li>
                        <li><strong>Emergency:</strong> Call 911/999/112</li>
                    </ul>
                </div>
            </div>
        </div>
    </div>
    ''').replace('{% block scripts %}{% endblock %}', '''
    <script>
        document.getElementById('send-btn').addEventListener('click', sendMessage);
        document.getElementById('chat-input').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') {
                sendMessage();
            }
        });
        
        function sendMessage() {
            const input = document.getElementById('chat-input');
            const message = input.value.trim();
            if (!message) return;
            
            // Add user message to chat
            addMessageToChat('You', message, 'user');
            input.value = '';
            
            // Send to backend
            fetch('/chatbot/message', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({message: message})
            })
            .then(response => response.json())
            .then(data => {
                addMessageToChat('AI Assistant', data.response, 'ai');
                
                if (data.crisis) {
                    showCrisisAlert(data.helplines);
                }
            })
            .catch(error => {
                console.error('Error:', error);
                addMessageToChat('AI Assistant', 'Sorry, I encountered an error. Please try again.', 'ai');
            });
        }
        
        function addMessageToChat(sender, message, type) {
            const chatMessages = document.getElementById('chat-messages');
            const messageDiv = document.createElement('div');
            messageDiv.className = `alert ${type === 'user' ? 'alert-light' : 'alert-primary'} mb-2`;
            messageDiv.innerHTML = `<strong>${sender}:</strong> ${message}`;
            chatMessages.appendChild(messageDiv);
            chatMessages.scrollTop = chatMessages.scrollHeight;
        }
        
        function showCrisisAlert(helplines) {
            const alertDiv = document.createElement('div');
            alertDiv.className = 'crisis-alert';
            alertDiv.innerHTML = `
                <h5><i class="fas fa-exclamation-triangle"></i> Immediate Help Available</h5>
                <p><strong>US:</strong> ${helplines.US}</p>
                <p><strong>UK:</strong> ${helplines.UK}</p>
                <p><strong>International:</strong> <a href="${helplines.International}" target="_blank" style="color: white;">Find local helpline</a></p>
            `;
            document.getElementById('chat-messages').appendChild(alertDiv);
        }
    </script>
    ''')
    return render_template_string(template)

@app.route('/chatbot/message', methods=['POST'])
def chatbot_message():
    data = request.get_json()
    message = data.get('message', '')
    
    response = get_chatbot_response(message)
    
    # Award points for chatbot interaction
    user_hash = get_or_create_user()
    add_points(user_hash, 2)
    
    return jsonify(response)

@app.route('/resources')
def resources():
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('SELECT * FROM resources ORDER BY language, resource_type')
    resources_list = c.fetchall()
    conn.close()
    
    # Group resources by language
    resources_by_lang = {}
    for resource in resources_list:
        lang = resource[4]  # language column
        if lang not in resources_by_lang:
            resources_by_lang[lang] = []
        resources_by_lang[lang].append(resource)
    
    resources_html = ''
    for lang, lang_resources in resources_by_lang.items():
        resources_html += f'''
        <h3><i class="fas fa-globe"></i> {lang} Resources</h3>
        <div class="row mb-4">
        '''
        
        for resource in lang_resources:
            icon = {'audio': 'fa-music', 'video': 'fa-video', 'pdf': 'fa-file-pdf'}.get(resource[3], 'fa-file')
            color = {'audio': 'primary', 'video': 'success', 'pdf': 'danger'}.get(resource[3], 'secondary')
            
            resources_html += f'''
            <div class="col-md-4 mb-3">
                <div class="card resource-card h-100">
                    <div class="card-body">
                        <h5 class="card-title">
                            <i class="fas {icon} text-{color}"></i> {resource[1]}
                        </h5>
                        <p class="card-text">{resource[2]}</p>
                        <span class="badge bg-{color}">{resource[3].upper()}</span>
                    </div>
                    <div class="card-footer">
                        <button class="btn btn-{color} btn-sm complete-resource" 
                                data-resource-id="{resource[0]}" 
                                data-resource-type="{resource[3]}">
                            Complete Resource
                        </button>
                    </div>
                </div>
            </div>
            '''
        
        resources_html += '</div>'
    
    template = get_base_template().replace('{% block content %}{% endblock %}', f'''
    <h2><i class="fas fa-book"></i> Psychoeducational Resource Hub</h2>
    <p class="lead">Access mental health resources in multiple languages. Complete resources to earn points!</p>
    
    <div class="alert alert-info">
        <h5><i class="fas fa-star"></i> Earn Points</h5>
        <p>Complete any resource to earn 15 points and work towards your next badge!</p>
    </div>
    
    {resources_html}
    ''').replace('{% block scripts %}{% endblock %}', '''
    <script>
        document.querySelectorAll('.complete-resource').forEach(button => {
            button.addEventListener('click', function() {
                const resourceId = this.getAttribute('data-resource-id');
                const resourceType = this.getAttribute('data-resource-type');
                
                fetch('/resources/complete', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        resource_id: resourceId,
                        resource_type: resourceType
                    })
                })
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        this.innerHTML = '<i class="fas fa-check"></i> Completed';
                        this.disabled = true;
                        this.className = 'btn btn-success btn-sm';
                        
                        // Show points earned
                        const alert = document.createElement('div');
                        alert.className = 'alert alert-success alert-dismissible fade show';
                        alert.innerHTML = `
                            <strong>Great job!</strong> You earned 15 points for completing this resource!
                            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
                        `;
                        document.querySelector('.container').insertBefore(alert, document.querySelector('h2').nextSibling);
                    }
                })
                .catch(error => {
                    console.error('Error:', error);
                });
            });
        });
    </script>
    ''')
    return render_template_string(template)

@app.route('/resources/complete', methods=['POST'])
def complete_resource():
    user_hash = get_or_create_user()
    data = request.get_json()
    resource_id = data.get('resource_id')
    resource_type = data.get('resource_type')
    
    # Check if already completed
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('SELECT id FROM resource_completions WHERE user_hash = ? AND resource_id = ?', 
              (user_hash, resource_id))
    
    if c.fetchone():
        conn.close()
        return jsonify({'success': False, 'message': 'Already completed'})
    
    # Mark as completed
    c.execute('INSERT INTO resource_completions (user_hash, resource_id, resource_type) VALUES (?, ?, ?)',
              (user_hash, resource_id, resource_type))
    conn.commit()
    conn.close()
    
    # Award points and check for badges
    add_points(user_hash, 15)
    
    # Check for resource-related badges
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('SELECT COUNT(*) FROM resource_completions WHERE user_hash = ?', (user_hash,))
    completion_count = c.fetchone()[0]
    conn.close()
    
    if completion_count >= 5:
        add_points(user_hash, 0, "Resource Explorer")
    if completion_count >= 10:
        add_points(user_hash, 0, "Knowledge Seeker")
    
    return jsonify({'success': True, 'points_earned': 15})

@app.route('/booking')
def booking():
    template = get_base_template().replace('{% block content %}{% endblock %}', '''
    <h2><i class="fas fa-calendar-alt"></i> Book a Counseling Session</h2>
    <p class="lead">Schedule a confidential session with one of our professional counselors.</p>
    
    <div class="row">
        <div class="col-md-8">
            <div class="card">
                <div class="card-header bg-warning text-dark">
                    <h4>Booking Form</h4>
                </div>
                <div class="card-body">
                    <form method="POST" action="/booking/submit">
                        <div class="row">
                            <div class="col-md-6 mb-3">
                                <label for="name" class="form-label">Full Name *</label>
                                <input type="text" class="form-control" id="name" name="name" required>
                            </div>
                            <div class="col-md-6 mb-3">
                                <label for="email" class="form-label">Email Address *</label>
                                <input type="email" class="form-control" id="email" name="email" required>
                            </div>
                        </div>
                        
                        <div class="row">
                            <div class="col-md-6 mb-3">
                                <label for="preferred_slot" class="form-label">Preferred Time Slot *</label>
                                <select class="form-select" id="preferred_slot" name="preferred_slot" required>
                                    <option value="">Choose a time slot...</option>
                                    <option value="Monday 9-10 AM">Monday 9-10 AM</option>
                                    <option value="Monday 2-3 PM">Monday 2-3 PM</option>
                                    <option value="Tuesday 10-11 AM">Tuesday 10-11 AM</option>
                                    <option value="Tuesday 3-4 PM">Tuesday 3-4 PM</option>
                                    <option value="Wednesday 9-10 AM">Wednesday 9-10 AM</option>
                                    <option value="Wednesday 1-2 PM">Wednesday 1-2 PM</option>
                                    <option value="Thursday 11 AM-12 PM">Thursday 11 AM-12 PM</option>
                                    <option value="Thursday 4-5 PM">Thursday 4-5 PM</option>
                                    <option value="Friday 9-10 AM">Friday 9-10 AM</option>
                                    <option value="Friday 2-3 PM">Friday 2-3 PM</option>
                                </select>
                            </div>
                            <div class="col-md-6 mb-3">
                                <label for="counsellor" class="form-label">Preferred Counselor *</label>
                                <select class="form-select" id="counsellor" name="counsellor" required>
                                    <option value="">Choose a counselor...</option>
                                    <option value="Dr. Sarah Johnson">Dr. Sarah Johnson (Anxiety & Depression)</option>
                                    <option value="Dr. Michael Chen">Dr. Michael Chen (Stress Management)</option>
                                    <option value="Dr. Emily Rodriguez">Dr. Emily Rodriguez (Student Counseling)</option>
                                    <option value="Dr. David Thompson">Dr. David Thompson (Crisis Intervention)</option>
                                    <option value="Dr. Lisa Park">Dr. Lisa Park (Group Therapy)</option>
                                </select>
                            </div>
                        </div>
                        
                        <div class="mb-3">
                            <label for="message" class="form-label">Additional Information (Optional)</label>
                            <textarea class="form-control" id="message" name="message" rows="4" 
                                      placeholder="Please share any specific concerns or topics you'd like to discuss..."></textarea>
                        </div>
                        
                        <div class="form-check mb-3">
                            <input class="form-check-input" type="checkbox" id="privacy_consent" name="privacy_consent" required>
                            <label class="form-check-label" for="privacy_consent">
                                I consent to my information being shared with the selected counselor for the purpose of scheduling and conducting the session. *
                            </label>
                        </div>
                        
                        <button type="submit" class="btn btn-warning btn-lg">Book Session</button>
                        <a href="/" class="btn btn-secondary btn-lg ms-2">Cancel</a>
                    </form>
                </div>
            </div>
        </div>
        
        <div class="col-md-4">
            <div class="card">
                <div class="card-header bg-info text-white">
                    <h5><i class="fas fa-shield-alt"></i> Confidentiality</h5>
                </div>
                <div class="card-body">
                    <ul class="list-unstyled">
                        <li class="mb-2"><i class="fas fa-check text-success"></i> All sessions are confidential</li>
                        <li class="mb-2"><i class="fas fa-check text-success"></i> Secure communication channels</li>
                        <li class="mb-2"><i class="fas fa-check text-success"></i> Professional counselors only</li>
                        <li class="mb-2"><i class="fas fa-check text-success"></i> No personal data in admin view</li>
                    </ul>
                </div>
            </div>
            
            <div class="card mt-3">
                <div class="card-header bg-success text-white">
                    <h5><i class="fas fa-clock"></i> What to Expect</h5>
                </div>
                <div class="card-body">
                    <p><small>
                        <strong>1. Confirmation:</strong> You'll receive email confirmation<br>
                        <strong>2. Preparation:</strong> Counselor will review your information<br>
                        <strong>3. Session:</strong> 50-minute confidential session<br>
                        <strong>4. Follow-up:</strong> Next steps if needed
                    </small></p>
                </div>
            </div>
        </div>
    </div>
    ''')
    return render_template_string(template)

@app.route('/booking/submit', methods=['POST'])
def booking_submit():
    name = request.form.get('name')
    email = request.form.get('email')
    preferred_slot = request.form.get('preferred_slot')
    counsellor = request.form.get('counsellor')
    message = request.form.get('message', '')
    
    # Store booking
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('INSERT INTO bookings (name, email, preferred_slot, counsellor, message) VALUES (?, ?, ?, ?, ?)',
              (name, email, preferred_slot, counsellor, message))
    conn.commit()
    conn.close()
    
    # Award points
    user_hash = get_or_create_user()
    add_points(user_hash, 20, "Help Seeker")
    
    flash("Your booking has been submitted successfully! You'll receive a confirmation email shortly.", "success")
    return redirect(url_for('booking_confirmation'))

@app.route('/booking/confirmation')
def booking_confirmation():
    template = get_base_template().replace('{% block content %}{% endblock %}', '''
    <div class="text-center">
        <i class="fas fa-check-circle fa-5x text-success mb-4"></i>
        <h2>Booking Confirmed!</h2>
        <p class="lead">Your counseling session has been successfully scheduled.</p>
        
        <div class="card mx-auto" style="max-width: 500px;">
            <div class="card-body">
                <h5><i class="fas fa-star"></i> Points Earned!</h5>
                <p>You've earned 20 points and the "Help Seeker" badge for taking this important step!</p>
            </div>
        </div>
        
        <div class="mt-4">
            <a href="/" class="btn btn-primary btn-lg">Return Home</a>
            <a href="/progress" class="btn btn-success btn-lg ms-2">View Progress</a>
        </div>
    </div>
    ''')
    return render_template_string(template)

@app.route('/progress')
def progress():
    user_hash = get_or_create_user()
    
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    
    # Get user data
    c.execute('SELECT total_points, badges FROM users WHERE user_hash = ?', (user_hash,))
    user_result = c.fetchone()
    
    # Get screening history
    c.execute('SELECT screening_type, score, interpretation, created_at FROM screenings WHERE user_hash = ? ORDER BY created_at DESC LIMIT 10', (user_hash,))
    screenings = c.fetchall()
    
    # Get resource completions
    c.execute('SELECT COUNT(*) FROM resource_completions WHERE user_hash = ?', (user_hash,))
    resource_count = c.fetchone()[0]
    
    conn.close()
    
    if not user_result:
        user_data = {'total_points': 0, 'badges': []}
    else:
        user_data = {
            'total_points': user_result[0],
            'badges': json.loads(user_result[1])
        }
    
    # Generate badges HTML
    badges_html = ''
    if user_data['badges']:
        for badge in user_data['badges']:
            badges_html += f'<span class="badge-item"><i class="fas fa-award"></i> {badge}</span>'
    else:
        badges_html = '<p class="text-muted">No badges earned yet. Complete activities to earn your first badge!</p>'
    
    # Generate screenings HTML
    screenings_html = ''
    if screenings:
        for screening in screenings:
            date = datetime.datetime.strptime(screening[3], '%Y-%m-%d %H:%M:%S').strftime('%B %d, %Y')
            screenings_html += f'''
            <div class="card mb-2">
                <div class="card-body py-2">
                    <div class="row align-items-center">
                        <div class="col-md-3"><strong>{screening[0]}</strong></div>
                        <div class="col-md-2">Score: {screening[1]}</div>
                        <div class="col-md-4">{screening[2]}</div>
                        <div class="col-md-3 text-muted small">{date}</div>
                    </div>
                </div>
            </div>
            '''
    else:
        screenings_html = '<p class="text-muted">No screenings completed yet.</p>'
    
    template = get_base_template().replace('{% block content %}{% endblock %}', f'''
    <h2><i class="fas fa-chart-line"></i> Your Mental Health Progress</h2>
    <p class="lead">Track your journey and celebrate your achievements!</p>
    
    <div class="row">
        <div class="col-md-4">
            <div class="points-display mb-4">
                <h3><i class="fas fa-star"></i> {user_data['total_points']} Points</h3>
                <p>Great job on your mental health journey!</p>
            </div>
            
            <div class="card">
                <div class="card-header bg-info text-white">
                    <h5><i class="fas fa-tasks"></i> Quick Stats</h5>
                </div>
                <div class="card-body">
                    <ul class="list-unstyled">
                        <li class="mb-2"><i class="fas fa-clipboard-check text-primary"></i> <strong>{len(screenings)}</strong> Screenings completed</li>
                        <li class="mb-2"><i class="fas fa-book text-success"></i> <strong>{resource_count}</strong> Resources completed</li>
                        <li class="mb-2"><i class="fas fa-award text-warning"></i> <strong>{len(user_data['badges'])}</strong> Badges earned</li>
                    </ul>
                </div>
            </div>
        </div>
        
        <div class="col-md-8">
            <div class="card mb-4">
                <div class="card-header bg-success text-white">
                    <h5><i class="fas fa-award"></i> Your Badges</h5>
                </div>
                <div class="card-body">
                    {badges_html}
                </div>
            </div>
            
            <div class="card">
                <div class="card-header bg-primary text-white">
                    <h5><i class="fas fa-history"></i> Screening History</h5>
                </div>
                <div class="card-body">
                    {screenings_html}
                </div>
            </div>
        </div>
    </div>
    
    <div class="row mt-4">
        <div class="col-12">
            <div class="card">
                <div class="card-header bg-warning text-dark">
                    <h5><i class="fas fa-target"></i> Available Badges</h5>
                </div>
                <div class="card-body">
                    <div class="row">
                        <div class="col-md-3 mb-2">
                            <small><i class="fas fa-award text-success"></i> <strong>Help Seeker:</strong> Book first counseling session</small>
                        </div>
                        <div class="col-md-3 mb-2">
                            <small><i class="fas fa-award text-info"></i> <strong>Mental Health Warrior:</strong> Complete high-score PHQ-9</small>
                        </div>
                        <div class="col-md-3 mb-2">
                            <small><i class="fas fa-award text-primary"></i> <strong>Anxiety Awareness:</strong> Complete moderate GAD-7</small>
                        </div>
                        <div class="col-md-3 mb-2">
                            <small><i class="fas fa-award text-warning"></i> <strong>Resource Explorer:</strong> Complete 5 resources</small>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
    
    <div class="text-center mt-4">
        <a href="/" class="btn btn-primary btn-lg">Continue Your Journey</a>
    </div>
    ''')
    return render_template_string(template)


@app.route('/admin')
def admin_dashboard():
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    
    # Get anonymous statistics
    c.execute('SELECT COUNT(*) FROM screenings')
    total_screenings = c.fetchone()[0]
    
    c.execute('SELECT AVG(score) FROM screenings WHERE screening_type = "PHQ-9"')
    avg_phq9 = c.fetchone()[0] or 0
    
    c.execute('SELECT AVG(score) FROM screenings WHERE screening_type = "GAD-7"')
    avg_gad7 = c.fetchone()[0] or 0
    
    c.execute('SELECT COUNT(*) FROM screenings WHERE (screening_type = "PHQ-9" AND score >= 15) OR (screening_type = "GAD-7" AND score >= 10)')
    high_risk_count = c.fetchone()[0]
    
    c.execute('SELECT COUNT(*) FROM bookings')
    total_bookings = c.fetchone()[0]
    
    c.execute('SELECT COUNT(*) FROM crisis_alerts')
    crisis_alerts = c.fetchone()[0]
    
    c.execute('SELECT COUNT(*) FROM users')
    total_users = c.fetchone()[0]
    
    # Recent crisis alerts (anonymized)
    c.execute('SELECT alert_type, created_at FROM crisis_alerts ORDER BY created_at DESC LIMIT 10')
    recent_alerts = c.fetchall()
    
    conn.close()
    
    risk_percentage = (high_risk_count / total_screenings * 100) if total_screenings > 0 else 0
    
    alerts_html = ''
    for alert in recent_alerts:
        date = datetime.datetime.strptime(alert[1], '%Y-%m-%d %H:%M:%S').strftime('%B %d, %Y at %H:%M')
        alerts_html += f'''
        <div class="alert alert-warning mb-2">
            <small><strong>{alert[0].title()}:</strong> Crisis detected on {date}</small>
        </div>
        '''
    
    if not alerts_html:
        alerts_html = '<p class="text-muted">No crisis alerts in the system.</p>'
    
    template = get_base_template().replace('{% block content %}{% endblock %}', f'''
    <h2><i class="fas fa-tachometer-alt"></i> Admin Dashboard</h2>
    <p class="lead">Anonymous aggregated mental health platform statistics</p>
    
    <div class="row">
        <div class="col-md-3 mb-4">
            <div class="card text-center">
                <div class="card-body">
                    <i class="fas fa-users fa-3x text-primary mb-3"></i>
                    <h3>{total_users}</h3>
                    <p>Total Users</p>
                </div>
            </div>
        </div>
        
        <div class="col-md-3 mb-4">
            <div class="card text-center">
                <div class="card-body">
                    <i class="fas fa-clipboard-check fa-3x text-success mb-3"></i>
                    <h3>{total_screenings}</h3>
                    <p>Screenings Completed</p>
                </div>
            </div>
        </div>
        
        <div class="col-md-3 mb-4">
            <div class="card text-center">
                <div class="card-body">
                    <i class="fas fa-calendar-alt fa-3x text-warning mb-3"></i>
                    <h3>{total_bookings}</h3>
                    <p>Counseling Bookings</p>
                </div>
            </div>
        </div>
        
        <div class="col-md-3 mb-4">
            <div class="card text-center">
                <div class="card-body">
                    <i class="fas fa-exclamation-triangle fa-3x text-danger mb-3"></i>
                    <h3>{crisis_alerts}</h3>
                    <p>Crisis Alerts</p>
                </div>
            </div>
        </div>
    </div>
    
    <div class="row">
        <div class="col-md-6">
            <div class="card">
                <div class="card-header bg-primary text-white">
                    <h5><i class="fas fa-chart-bar"></i> Screening Statistics</h5>
                </div>
                <div class="card-body">
                    <p><strong>Average PHQ-9 Score:</strong> {avg_phq9:.1f}/27</p>
                    <p><strong>Average GAD-7 Score:</strong> {avg_gad7:.1f}/21</p>
                    <p><strong>High-Risk Percentage:</strong> {risk_percentage:.1f}%</p>
                    
                    <div class="progress mt-3">
                        <div class="progress-bar {'bg-success' if risk_percentage < 20 else 'bg-warning' if risk_percentage < 40 else 'bg-danger'}" 
                             style="width: {min(risk_percentage, 100)}%"></div>
                    </div>
                    <small class="text-muted">Percentage of users showing high-risk scores</small>
                </div>
            </div>
        </div>
        
        <div class="col-md-6">
            <div class="card">
                <div class="card-header bg-danger text-white">
                    <h5><i class="fas fa-alert"></i> Recent Crisis Alerts</h5>
                </div>
                <div class="card-body" style="max-height: 300px; overflow-y: auto;">
                    {alerts_html}
                </div>
            </div>
        </div>
    </div>
    
    <div class="row mt-4">
        <div class="col-12">
            <div class="alert alert-info">
                <h5><i class="fas fa-shield-alt"></i> Privacy Notice</h5>
                <p>All data shown is anonymized and aggregated. No personal information is displayed or stored in this dashboard. Individual user data remains confidential and is only accessible to authorized counselors for their specific clients.</p>
            </div>
        </div>
    </div>
    ''')
    return render_template_string(template)

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=True)