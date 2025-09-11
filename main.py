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
import os
import logging
from contextlib import contextmanager

app = Flask(__name__)
# Use a secure secret key from environment variable or generate a random one
app.secret_key = os.environ.get('SECRET_KEY') or secrets.token_hex(32)

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Database configuration
DATABASE_PATH = 'mental_health.db'

@contextmanager
def get_db_connection():
    """Context manager for database connections with proper error handling"""
    conn = None
    try:
        conn = sqlite3.connect(DATABASE_PATH)
        conn.row_factory = sqlite3.Row  # Enable column access by name
        yield conn
    except sqlite3.Error as e:
        logger.error(f"Database error: {e}")
        if conn:
            conn.rollback()
        raise
    except Exception as e:
        logger.error(f"Unexpected error during database operation: {e}")
        if conn:
            conn.rollback()
        raise
    finally:
        if conn:
            conn.close()

def execute_db_query(query, params=None, fetch_one=False, fetch_all=False, commit=False):
    """Execute database query with proper error handling"""
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            
            if commit:
                conn.commit()
            
            if fetch_one:
                return cursor.fetchone()
            elif fetch_all:
                return cursor.fetchall()
            
            # For UPDATE/DELETE queries, return rowcount to indicate affected rows
            # For INSERT queries, return lastrowid
            query_upper = query.strip().upper()
            if query_upper.startswith(('UPDATE', 'DELETE')):
                return cursor.rowcount
            else:
                return cursor.lastrowid
    except sqlite3.Error as e:
        logger.error(f"Database query failed: {query}, params: {params}, error: {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error executing query: {query}, error: {e}")
        return None

# Database initialization
def init_db():
    """Initialize database with proper error handling and connection management"""
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            
            # Users table for gamification
            cursor.execute('''CREATE TABLE IF NOT EXISTS users (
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
            cursor.execute('''CREATE TABLE IF NOT EXISTS screenings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_hash TEXT,
                screening_type TEXT NOT NULL,
                responses TEXT NOT NULL,
                score INTEGER NOT NULL,
                interpretation TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )''')
            
            # Bookings table
            cursor.execute('''CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                preferred_slot TEXT NOT NULL,
                counsellor TEXT NOT NULL,
                message TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )''')
            
            # Crisis alerts table
            cursor.execute('''CREATE TABLE IF NOT EXISTS crisis_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_hash TEXT,
                message TEXT NOT NULL,
                alert_type TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )''')
            
            # Resource completions table
            cursor.execute('''CREATE TABLE IF NOT EXISTS resource_completions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_hash TEXT NOT NULL,
                resource_id TEXT NOT NULL,
                resource_type TEXT NOT NULL,
                completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )''')
            
            # Rewards and coupons table
            cursor.execute('''CREATE TABLE IF NOT EXISTS user_rewards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_hash TEXT NOT NULL,
                reward_type TEXT NOT NULL,
                reward_title TEXT NOT NULL,
                reward_description TEXT NOT NULL,
                coupon_code TEXT,
                points_milestone INTEGER NOT NULL,
                earned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                claimed BOOLEAN DEFAULT FALSE,
                expires_at TIMESTAMP
            )''')
            
            # Resources table
            cursor.execute('''CREATE TABLE IF NOT EXISTS resources (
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
                cursor.execute('''INSERT OR IGNORE INTO resources (title, description, resource_type, language, url, content) 
                                 VALUES (?, ?, ?, ?, ?, ?)''', resource)
            
            conn.commit()
            logger.info("Database initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        raise

# User management functions
def get_or_create_user():
    """Get or create user with proper error handling"""
    if 'user_hash' not in session:
        session['user_hash'] = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('INSERT OR IGNORE INTO users (user_hash) VALUES (?)', (session['user_hash'],))
            conn.commit()
            logger.debug(f"User created/retrieved: {session['user_hash'][:8]}...")
    except Exception as e:
        logger.error(f"Failed to get or create user: {e}")
        # Return the user_hash anyway since it's in session
        # This allows the app to continue functioning even with DB issues
    
    return session['user_hash']

# Authentication functions
def get_current_user():
    """Get current user data including registration status with proper error handling"""
    user_hash = get_or_create_user()
    
    try:
        result = execute_db_query(
            'SELECT id, user_hash, email, password_hash, total_points, badges, created_at, is_registered FROM users WHERE user_hash = ?',
            params=(user_hash,),
            fetch_one=True
        )
        
        if result:
            return {
                'id': result[0],
                'user_hash': result[1],
                'email': result[2],
                'is_registered': bool(result[7]),
                'total_points': result[4] or 0,
                'badges': json.loads(result[5] or '[]')
            }
    except Exception as e:
        logger.error(f"Failed to get current user data: {e}")
        # Return basic user data structure to prevent crashes
        return {
            'id': None,
            'user_hash': user_hash,
            'email': None,
            'is_registered': False,
            'total_points': 0,
            'badges': []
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
    """Login user with email and password with proper error handling"""
    try:
        result = execute_db_query(
            'SELECT user_hash, password_hash FROM users WHERE email = ? AND is_registered = TRUE',
            params=(email,),
            fetch_one=True
        )
        
        if result and check_password_hash(result[1], password):
            session['user_hash'] = result[0]
            session['user_email'] = email
            logger.info(f"User logged in successfully: {email}")
            return True, "Login successful"
        
        logger.warning(f"Failed login attempt for email: {email}")
        return False, "Invalid email or password"
    except Exception as e:
        logger.error(f"Database error during login for {email}: {e}")
        return False, "Login system temporarily unavailable. Please try again later."

def add_points(user_hash, points, badge=None):
    """Add points to user account with proper error handling"""
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            
            # Ensure user exists first
            cursor.execute('INSERT OR IGNORE INTO users (user_hash) VALUES (?)', (user_hash,))
            
            # Get current points before adding new ones
            current_result = execute_db_query(
                'SELECT total_points FROM users WHERE user_hash = ?',
                params=(user_hash,),
                fetch_one=True
            )
            current_points = current_result[0] if current_result else 0
            
            # Add points
            new_total = current_points + points
            execute_db_query(
                'UPDATE users SET total_points = ? WHERE user_hash = ?',
                params=(new_total, user_hash),
                commit=True
            )
            
            # Add badge if provided
            if badge:
                badge_result = execute_db_query(
                    'SELECT badges FROM users WHERE user_hash = ?',
                    params=(user_hash,),
                    fetch_one=True
                )
                if badge_result:
                    badges = json.loads(badge_result[0] or '[]')  # Handle None case
                    if badge not in badges:
                        badges.append(badge)
                        execute_db_query(
                            'UPDATE users SET badges = ? WHERE user_hash = ?',
                            params=(json.dumps(badges), user_hash),
                            commit=True
                        )
                        logger.info(f"Badge awarded to user {user_hash[:8]}...: {badge}")
            
            # Check for milestone rewards
            check_and_award_milestone_rewards(user_hash, current_points, new_total, cursor)
            
            conn.commit()
            logger.debug(f"Added {points} points to user {user_hash[:8]}... (total: {new_total})")
    except Exception as e:
        logger.error(f"Failed to add points to user {user_hash[:8] if user_hash else 'unknown'}...: {e}")
        # Don't raise exception to prevent breaking the app flow

# Reward system functions
def check_and_award_milestone_rewards(user_hash, old_points, new_points, cursor):
    """Check if user has reached new milestones and award rewards"""
    
    # Define reward milestones
    milestones = [
        {
            'points': 50,
            'type': 'coupon',
            'title': '🎉 Welcome Gift!',
            'description': 'Free wellness starter pack with meditation guides',
            'coupon_code': f'WELCOME{secrets.token_hex(4).upper()}'
        },
        {
            'points': 100,
            'type': 'voucher',
            'title': '💝 Mental Health Book Voucher',
            'description': '25% off on recommended mental health books',
            'coupon_code': f'BOOK25{secrets.token_hex(4).upper()}'
        },
        {
            'points': 200,
            'type': 'session',
            'title': '🧠 Free Counseling Session',
            'description': 'One complimentary 30-minute counseling session',
            'coupon_code': f'COUNSEL{secrets.token_hex(4).upper()}'
        },
        {
            'points': 300,
            'type': 'premium',
            'title': '⭐ Premium Features Unlock',
            'description': '1-month access to premium meditation content',
            'coupon_code': f'PREMIUM{secrets.token_hex(4).upper()}'
        },
        {
            'points': 500,
            'type': 'wellness',
            'title': '🌟 Wellness Package',
            'description': 'Complete wellness kit: journal, relaxation tools, & resources',
            'coupon_code': f'WELLNESS{secrets.token_hex(4).upper()}'
        },
        {
            'points': 750,
            'type': 'masterclass',
            'title': '🎓 Mental Health Masterclass',
            'description': 'Access to exclusive mental wellness masterclass series',
            'coupon_code': f'MASTER{secrets.token_hex(4).upper()}'
        },
        {
            'points': 1000,
            'type': 'champion',
            'title': '🏆 Mental Health Champion',
            'description': 'VIP access: priority counselor booking + exclusive resources',
            'coupon_code': f'CHAMPION{secrets.token_hex(4).upper()}'
        }
    ]
    
    # Check which milestones were crossed
    for milestone in milestones:
        milestone_points = milestone['points']
        
        # If user crossed this milestone (old points < milestone <= new points)
        if old_points < milestone_points <= new_points:
            # Check if reward already exists
            cursor.execute('SELECT id FROM user_rewards WHERE user_hash = ? AND points_milestone = ?', 
                          (user_hash, milestone_points))
            existing_reward = cursor.fetchone()
            
            if not existing_reward:
                # Award new reward with 30-day expiry
                expires_at = datetime.datetime.now() + datetime.timedelta(days=30)
                
                cursor.execute('''INSERT INTO user_rewards 
                                (user_hash, reward_type, reward_title, reward_description, 
                                 coupon_code, points_milestone, expires_at) 
                                VALUES (?, ?, ?, ?, ?, ?, ?)''',
                              (user_hash, milestone['type'], milestone['title'], 
                               milestone['description'], milestone['coupon_code'], 
                               milestone_points, expires_at))
                
                # Flash success message
                flash(f"🎉 Milestone Reached! You earned: {milestone['title']}", "success")

def get_user_rewards(user_hash):
    """Get all rewards for a user with proper error handling"""
    try:
        rewards = execute_db_query(
            'SELECT * FROM user_rewards WHERE user_hash = ? ORDER BY earned_at DESC',
            params=(user_hash,),
            fetch_all=True
        )
        return rewards or []
    except Exception as e:
        logger.error(f"Failed to get user rewards for {user_hash[:8] if user_hash else 'unknown'}...: {e}")
        return []

def claim_reward(user_hash, reward_id):
    """Mark a reward as claimed with proper error handling"""
    try:
        result = execute_db_query(
            'UPDATE user_rewards SET claimed = TRUE WHERE id = ? AND user_hash = ?',
            params=(reward_id, user_hash),
            commit=True
        )
        if result is not None and result > 0:
            logger.info(f"Reward {reward_id} claimed by user {user_hash[:8] if user_hash else 'unknown'}...")
            return True
        return False
    except Exception as e:
        logger.error(f"Failed to claim reward {reward_id} for user {user_hash[:8] if user_hash else 'unknown'}...: {e}")
        return False
    

# Language detection helper function
def detect_language(text):
    """Detect primary language of the input text"""
    # Hindi/Devanagari script detection
    hindi_chars = re.search(r'[\u0900-\u097F]', text)
    
    # Marathi words (some unique words)
    marathi_words = ['काय', 'कसा', 'कसं', 'मला', 'तुला', 'येत', 'जात', 'आहे', 'होते', 'झाले']
    has_marathi = any(word in text for word in marathi_words)
    
    # Hindi words
    hindi_words = ['क्या', 'कैसे', 'कैसा', 'मुझे', 'तुम्हें', 'तुझे', 'है', 'था', 'हो', 'गया', 'रहा', 'कर', 'नहीं']
    has_hindi = any(word in text for word in hindi_words)
    
    # Hinglish detection (mix of English and Hindi/transliterated words)
    hinglish_words = ['hai', 'nahi', 'kya', 'kaise', 'tum', 'mujhe', 'tumhe', 'kuch', 'kaam', 'accha', 'thik', 'samjha', 'baat', 'kar', 'raha', 'rehna', 'jana']
    has_hinglish = any(word in text.lower() for word in hinglish_words)
    
    if hindi_chars and has_marathi:
        return 'marathi'
    elif hindi_chars and has_hindi:
        return 'hindi'
    elif has_hinglish and not hindi_chars:
        return 'hinglish'
    elif hindi_chars:
        return 'hindi'  # Default for Devanagari script
    else:
        return 'english'

# Enhanced crisis detection function with multilingual support
def detect_crisis(text):
    # English crisis keywords
    english_keywords = [
        r'\b(suicide|suicidal|kill myself|end it all|can\'t go on|hopeless|worthless|better off dead)\b',
        r'\b(no point|give up|can\'t take|hate myself|want to die|tired of living)\b',
        r'\b(self harm|cut myself|hurt myself|overdose|jump off)\b'
    ]
    
    # Hindi crisis keywords (Devanagari script)
    hindi_keywords = [
        r'\b(आत्महत्या|मरना चाहता|जीना नहीं|खत्म करना|कोई फायदा नहीं|निराश|बेकार|मर जाना)\b',
        r'\b(हार मान|छोड़ना|सह नहीं सकता|नफरत करता|थक गया|जीने का मन नहीं)\b',
        r'\b(खुद को नुकसान|काटना|चोट पहुंचाना|दवा खाना|कूदना)\b'
    ]
    
    # Marathi crisis keywords
    marathi_keywords = [
        r'\b(आत्महत्या|मरायचं|जगायचं नाही|संपवायचं|काही फायदा नाही|निराश|निकामी|मरून जायचं)\b',
        r'\b(हार मानायची|सोडायचं|सहन होत नाही|तिरस्कार|थकलो|जगण्याची इच्छा नाही)\b',
        r'\b(स्वतःला इजा|कापायचं|दुखवायचं|औषध घ्यायचं|उडी मारायची)\b'
    ]
    
    # Hinglish crisis keywords (transliterated)
    hinglish_keywords = [
        r'\b(suicide|mar jana|jee nahi sakta|khatam karna|koi faida nahi|pareshaan|bekar|mar jaana)\b',
        r'\b(haar mann|chod dena|sah nahi sakta|nafrat|thak gaya|jeene ka mann nahi)\b',
        r'\b(khud ko nuksan|katna|chot pahunchana|dawa khana|koodna)\b'
    ]
    
    text_lower = text.lower()
    
    # Check all keyword patterns
    all_keywords = english_keywords + hindi_keywords + marathi_keywords + hinglish_keywords
    for pattern in all_keywords:
        if re.search(pattern, text_lower):
            return True
    return False

def log_crisis_alert(user_hash, message, alert_type):
    """Log crisis alert with proper error handling"""
    try:
        result = execute_db_query(
            'INSERT INTO crisis_alerts (user_hash, message, alert_type) VALUES (?, ?, ?)',
            params=(user_hash, message, alert_type),
            commit=True
        )
        if result is not None:
            logger.warning(f"CRISIS ALERT logged for user {user_hash[:8] if user_hash else 'unknown'}...: {alert_type}")
            return True
        return False
    except Exception as e:
        logger.error(f"Failed to log crisis alert for user {user_hash[:8] if user_hash else 'unknown'}...: {e}")
        # This is a critical function, so we should still try to log to system logs
        logger.critical(f"CRISIS ALERT (failed to save to DB): user={user_hash}, type={alert_type}, message={message[:100]}...")
        return False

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

# Enhanced AI Chatbot with multilingual and friendly responses
def get_chatbot_response(message):
    user_hash = get_or_create_user()
    detected_lang = detect_language(message)
    
    # Crisis detection with multilingual support
    if detect_crisis(message):
        log_crisis_alert(user_hash, message, "chatbot_crisis")
        
        crisis_responses = {
            'english': {
                "response": "💙 I'm really concerned about what you've shared. You matter, and there are people who want to help you right now. Please reach out immediately - you don't have to go through this alone.",
                "helplines": {
                    "India": "📞 1860-2662-345 Vandrevala Foundation | 9152987821 AASRA",
                    "US": "📞 988 Suicide & Crisis Lifeline",
                    "UK": "📞 116 123 Samaritans", 
                    "International": "🌐 https://findahelpline.com"
                }
            },
            'hindi': {
                "response": "💙 आपने जो बात कही है, मुझे बहुत चिंता हो रही है। आप महत्वपूर्ण हैं और लोग आपकी मदद करना चाहते हैं। कृपया तुरंत सहायता लें - आपको अकेले नहीं रहना है।",
                "helplines": {
                    "भारत": "📞 1860-2662-345 वंद्रेवाला फाउंडेशन | 9152987821 आसरा",
                    "अंतर्राष्ट्रीय": "🌐 https://findahelpline.com"
                }
            },
            'hinglish': {
                "response": "💙 Yaar, aapne jo baat kahi hai usse mujhe bahut chinta ho rahi hai. Aap important hain aur log aapki madad karna chahte hain. Please turant help lein - aapko akele nahi rehna hai.",
                "helplines": {
                    "India": "📞 1860-2662-345 Vandrevala Foundation | 9152987821 AASRA",
                    "International": "🌐 https://findahelpline.com"
                }
            },
            'marathi': {
                "response": "💙 तुम्ही जे सांगितले त्यामुळे मला खूप काळजी वाटते आहे। तुम्ही महत्वाचे आहात आणि लोक तुम्हाला मदत करू इच्छितात। कृपया लगेच मदत घ्या - तुम्हाला एकट्याने राहावे लागणार नाही.",
                "helplines": {
                    "भारत": "📞 1860-2662-345 वंद्रेवाला फाउंडेशन | 9152987821 आसरा",
                    "आंतरराष्ट्रीय": "🌐 https://findahelpline.com"
                }
            }
        }
        
        response_data = crisis_responses.get(detected_lang, crisis_responses['english'])
        return {
            "response": response_data["response"],
            "crisis": True,
            "helplines": response_data["helplines"]
        }
    
    message_lower = message.lower()
    
    # Greeting responses (more friendly and cultural)
    greeting_keywords = {
        'english': ['hello', 'hi', 'hey', 'good morning', 'good evening', 'good afternoon'],
        'hindi': ['हैलो', 'हाय', 'नमस्ते', 'सुप्रभात', 'शुभ संध्या', 'प्रणाम'],
        'hinglish': ['hello', 'hi', 'namaste', 'kaise hain', 'kya haal', 'kaise ho'],
        'marathi': ['हॅलो', 'नमस्कार', 'काय चालू आहे', 'कसे आहात', 'कसा आहे']
    }
    
    for lang, keywords in greeting_keywords.items():
        if any(keyword in message_lower for keyword in keywords):
            greetings = {
                'english': "Hello there! 😊 I'm so glad you're here. I'm your caring AI companion, ready to listen and support you through anything you're going through. How are you feeling today?",
                'hindi': "नमस्ते! 😊 मुझे खुशी है कि आप यहाँ आए। मैं आपका देखभाल करने वाला AI साथी हूँ, जो आपकी हर बात सुनने और आपका साथ देने के लिए तैयार है। आज आप कैसा महसूस कर रहे हैं?",
                'hinglish': "Hello ji! 😊 Bahut khushi hui aapko yahan dekh kar. Main aapka caring AI dost hun, aapki har baat sunne aur support karne ke liye ready hun. Aaj aap kaisa feel kar rahe hain?",
                'marathi': "नमस्कार! 😊 तुम्हाला इथे बघून मला खूप आनंद झाला. मी तुमचा काळजीवाहू AI मित्र आहे, तुमचे सगळे बोलणे ऐकायला आणि तुम्हाला support करायला तयार आहे. आज तुम्ही कसे feel करत आहात?"
            }
            return {
                "response": greetings.get(detected_lang, greetings['english']),
                "crisis": False
            }
    
    # Stress responses (multilingual and empathetic)
    stress_keywords = {
        'english': ['stress', 'stressed', 'pressure', 'overwhelmed', 'burden', 'tense'],
        'hindi': ['तनाव', 'परेशान', 'दबाव', 'बोझ', 'चिंता', 'टेंशन'],
        'hinglish': ['stress', 'tension', 'pareshaan', 'dabav', 'bojh', 'tense'],
        'marathi': ['ताण', 'चिंता', 'दबाव', 'ओझे', 'त्रास', 'टेंशन']
    }
    
    if any(any(keyword in message_lower for keyword in keywords) for keywords in stress_keywords.values()):
        stress_responses = {
            'english': "I can really hear the stress in your words, and I want you to know that what you're feeling is completely valid. 🤗 Let's work through this together:\n\n✨ **Immediate Relief:**\n• Take 3 slow, deep breaths with me right now\n• Place your hand on your heart and feel it beating - you're alive and strong\n\n🌱 **Gentle Strategies:**\n• Try the 4-7-8 breathing (inhale 4, hold 7, exhale 8)\n• Do some light stretching or walk for 5 minutes\n• Listen to calming music or sounds of nature\n• Talk to someone who makes you feel safe\n\nStress is temporary, beta. You've handled difficult things before, and you'll get through this too. Would you like me to guide you through a quick relaxation exercise? 💙",
            
            'hindi': "मैं समझ रहा हूँ कि आप बहुत तनाव में हैं, और आपका यह महसूस करना बिल्कुल सही है। 🤗 आइए मिलकर इससे निपटते हैं:\n\n✨ **तुरंत राहत:**\n• मेरे साथ 3 गहरी सांस लें\n• अपना हाथ दिल पर रखें और महसूस करें - आप जिंदा और मजबूत हैं\n\n🌱 **सौम्य तरीके:**\n• 4-7-8 की सांस लें (4 में सांस अंदर, 7 रोकें, 8 में छोड़ें)\n• हल्की स्ट्रेचिंग या 5 मिनट टहलें\n• शांत संगीत सुनें\n• किसी भरोसेमंद व्यक्ति से बात करें\n\nतनाव अस्थायी है, बेटा। आपने पहले भी कठिन समय देखा है, यह भी निकल जाएगा। क्या आप चाहेंगे कि मैं आपको एक छोटी सी relaxation exercise बताऊँ? 💙",
            
            'hinglish': "Main samajh raha hun ki aap bahut stress mein hain, aur aapka feel karna bilkul natural hai. 🤗 Chaliye saath mein handle karte hain:\n\n✨ **Immediate Relief:**\n• Mere saath 3 deep breaths lein abhi\n• Apna haath heart par rakhiye aur feel kariye - aap zinda aur strong hain\n\n🌱 **Gentle Ways:**\n• 4-7-8 breathing try kariye (4 mein inhale, 7 hold, 8 mein exhale)\n• Thodi stretching ya 5 minute walk kariye\n• Peaceful music suniye\n• Kisi trusted person se baat kariye\n\nStress temporary hai, yaar. Aapne pehle bhi difficult times handle kiye hain, ye bhi nikal jaayega. Kya aap chahoge ki main aapko ek quick relaxation exercise bataaun? 💙",
            
            'marathi': "मला समजत आहे की तुम्ही खूप stress मध्ये आहात, आणि तुमचे असे feel करणे अगदी नैसर्गिक आहे। 🤗 चला मिळून handle करूया:\n\n✨ **Immediate Relief:**\n• माझ्यासोबत आता 3 deep breaths घ्या\n• तुमचा हात heart वर ठेवा आणि feel करा - तुम्ही जिवंत आणि strong आहात\n\n🌱 **हळुवार Ways:**\n• 4-7-8 breathing try करा (4 मध्ये inhale, 7 hold, 8 मध्ये exhale)\n• थोडी stretching किंवा 5 मिनिट walk करा\n• शांत music ऐका\n• कुणा trusted व्यक्तीशी बोला\n\nStress temporary असते, मित्रा। तुम्ही आधीही difficult times handle केले आहेत, हे पण निघून जाईल। तुम्हाला हवे आहे का की मी तुम्हाला एक quick relaxation exercise सांगू? 💙"
        }
        
        return {
            "response": stress_responses.get(detected_lang, stress_responses['english']),
            "crisis": False
        }
    
    # Anxiety responses (multilingual and comprehensive)
    anxiety_keywords = {
        'english': ['anxious', 'anxiety', 'worried', 'panic', 'nervous', 'fear', 'scared'],
        'hindi': ['चिंता', 'घबराहट', 'डर', 'बेचैनी', 'परेशानी', 'भय'],
        'hinglish': ['anxiety', 'worried', 'ghabrahat', 'dar', 'pareshaan', 'nervous'],
        'marathi': ['चिंता', 'घाबरणे', 'भीती', 'अस्वस्थता', 'काळजी']
    }
    
    if any(any(keyword in message_lower for keyword in keywords) for keywords in anxiety_keywords.values()):
        anxiety_responses = {
            'english': "I hear you, and I want you to know that anxiety is something many of us experience - you're definitely not alone in this. 🫂 Let's ground you right now:\n\n🌈 **5-4-3-2-1 Grounding Technique:**\n• Look around and name 5 things you can SEE\n• Touch and notice 4 things you can FEEL\n• Listen for 3 things you can HEAR\n• Find 2 things you can SMELL\n• Think of 1 thing you can TASTE\n\n💨 **Calming Breath Work:**\n• Box breathing: Inhale 4, hold 4, exhale 4, hold 4\n• Repeat 'I am safe, this will pass' with each breath\n\n🤲 **Gentle Reminders:**\n• This anxiety is temporary - like clouds, it will move on\n• You've survived anxious moments before\n• Your feelings are valid, and so are you\n\nWould you like to try the grounding technique together right now? I'm here with you. 💚",
            
            'hindi': "मैं आपकी बात सुन रहा हूँ, और मैं चाहता हूँ कि आप जानें कि चिंता कुछ ऐसी चीज़ है जो हम में से कई लोग महसूस करते हैं - इसमें आप बिल्कुल अकेले नहीं हैं। 🫂 आइए अभी आपको स्थिर करते हैं:\n\n🌈 **5-4-3-2-1 ग्राउंडिंग तकनीक:**\n• चारों ओर देखें और 5 चीज़ों के नाम बताएं जो आप देख सकते हैं\n• 4 चीज़ों को छूकर महसूस करें\n• 3 आवाज़ों को सुनने की कोशिश करें\n• 2 खुशबू खोजें\n• 1 स्वाद के बारे में सोचें\n\n💨 **शांत करने वाली सांस:**\n• बॉक्स ब्रीदिंग: 4 में सांस लें, 4 रोकें, 4 में छोड़ें, 4 रोकें\n• हर सांस के साथ कहें 'मैं सुरक्षित हूँ, यह निकल जाएगा'\n\n🤲 **कोमल याद दिलाना:**\n• यह चिंता अस्थायी है - बादलों की तरह, यह भी चली जाएगी\n• आपने पहले भी चिंता के पलों का सामना किया है\n• आपकी भावनाएं सही हैं, और आप भी सही हैं\n\nक्या आप अभी मेरे साथ ग्राउंडिंग तकनीक आज़माना चाहेंगे? मैं आपके साथ हूँ। 💚",
            
            'hinglish': "Main aapki baat sun raha hun, aur main chahta hun ki aap jaanein ki anxiety aisi cheez hai jo hum mein se kayi log feel karte hain - isme aap bilkul akele nahi hain. 🫂 Chaliye abhi aapko ground karte hain:\n\n🌈 **5-4-3-2-1 Grounding Technique:**\n• Around dekhiye aur 5 cheezein bataaiye jo aap dekh sakte hain\n• 4 cheezon ko touch karke feel kariye\n• 3 sounds sunने ki koshish kariye\n• 2 smells dhoondhiye\n• 1 taste ke baare mein sochiye\n\n💨 **Calming Breath Work:**\n• Box breathing: 4 mein inhale, 4 hold, 4 mein exhale, 4 hold\n• Har breath ke saath kehiye 'Main safe hun, ye pass ho jaayega'\n\n🤲 **Gentle Reminders:**\n• Ye anxiety temporary hai - clouds ki tarah, ye bhi move on ho jaayegi\n• Aapne pehle bhi anxious moments survive kiye hain\n• Aapke feelings valid hain, aur aap bhi valid hain\n\nKya aap abhi mere saath grounding technique try karna chahoge? Main aapke saath hun. 💚",
            
            'marathi': "मी तुमचे बोलणे ऐकत आहे, आणि मला तुम्हाला हे कळावे अशी इच्छा आहे की anxiety अशी गोष्ट आहे जी आमच्यापैकी अनेकजण अनुभवतात - यात तुम्ही अगदीच एकटे नाही आहात. 🫂 चला आता तुम्हाला ground करूया:\n\n🌈 **5-4-3-2-1 Grounding Technique:**\n• आजूबाजूला पहा आणि 5 गोष्टींची नावे सांगा ज्या तुम्ही पाहू शकता\n• 4 गोष्टींना स्पर्श करून feel करा\n• 3 आवाज ऐकण्याचा प्रयत्न करा\n• 2 वास शोधा\n• 1 चव बद्दल विचार करा\n\n💨 **शांत करणारे श्वास:**\n• Box breathing: 4 मध्ये inhale, 4 hold, 4 मध्ये exhale, 4 hold\n• प्रत्येक श्वासासोबत म्हणा 'मी safe आहे, हे निघून जाईल'\n\n🤲 **सौम्य आठवण करून देणे:**\n• ही anxiety temporary आहे - ढगांप्रमाणे, ती पण पुढे जाईल\n• तुम्ही आधीही anxious moments survive केले आहेत\n• तुमच्या भावना valid आहेत, आणि तुम्हीही valid आहात\n\nतुम्हाला आता माझ्यासोबत grounding technique try करायची आहे का? मी तुमच्यासोबत आहे. 💚"
        }
        
        return {
            "response": anxiety_responses.get(detected_lang, anxiety_responses['english']),
            "crisis": False
        }
    
    # Sleep-related responses
    sleep_keywords = {
        'english': ['sleep', 'insomnia', 'tired', 'exhausted', 'sleepy', 'rest', 'bed'],
        'hindi': ['नींद', 'सोना', 'थकान', 'आराम', 'सुस्ती', 'बिस्तर'],
        'hinglish': ['neend', 'sona', 'sleep', 'tired', 'thakan', 'rest'],
        'marathi': ['झोप', 'झोपणे', 'थकवा', 'आराम', 'विश्रांती']
    }
    
    if any(any(keyword in message_lower for keyword in keywords) for keywords in sleep_keywords.values()):
        sleep_responses = {
            'english': "Sleep is so important for your mental and physical wellbeing, and I understand you might be struggling with it. 😴 Let me share some caring suggestions:\n\n🌙 **Creating Your Sleep Sanctuary:**\n• Keep your room cool (around 65-68°F) and dark\n• Try some gentle, calming music or white noise\n• Put your phone away 1 hour before bed - your mind needs to unwind\n\n✨ **Soothing Bedtime Rituals:**\n• Take a warm shower or bath before bed\n• Practice some gentle stretches or yoga\n• Try reading something light and pleasant\n• Write down 3 things you're grateful for today\n\n🕐 **Healthy Sleep Schedule:**\n• Try to go to bed and wake up at the same time daily\n• Limit caffeine after 2 PM\n• If you can't sleep within 20 minutes, get up and do a quiet activity\n\nRemember, good sleep is not a luxury - it's a necessity for your healing and happiness. Sweet dreams when they come to you! 💤",
            
            'hindi': "नींद आपके मानसिक और शारीरिक स्वास्थ्य के लिए बहुत महत्वपूर्ण है, और मैं समझता हूँ कि आप इससे परेशान हो सकते हैं। 😴 मैं कुछ देखभाल भरे सुझाव साझा करता हूँ:\n\n🌙 **अपना नींद का अभयारण्य बनाएं:**\n• अपने कमरे को ठंडा (18-20°C के आसपास) और अंधेरा रखें\n• कुछ कोमल, शांत संगीत या व्हाइट नॉइज़ ट्राई करें\n• सोने से 1 घंटे पहले फोन बंद कर दें - आपके दिमाग को आराम चाहिए\n\n✨ **आरामदायक सोने के समय की रस्में:**\n• सोने से पहले गर्म स्नान या नहाना\n• कुछ हल्की स्ट्रेचिंग या योग करें\n• कुछ हल्का और सुखद पढ़ने की कोशिश करें\n• आज के 3 चीज़ों के लिए आभार लिखें\n\n🕐 **स्वस्थ नींद का कार्यक्रम:**\n• रोज़ाना एक ही समय पर सोने और उठने की कोशिश करें\n• दोपहर 2 बजे के बाद कैफीन सीमित करें\n• अगर 20 मिनट में नींद नहीं आती, तो उठकर कोई शांत गतिविधि करें\n\nयाद रखें, अच्छी नींद कोई लक्जरी नहीं - यह आपके उपचार और खुशी के लिए ज़रूरी है। जब नींद आए तो मीठे सपने! 💤",
            
            'hinglish': "Neend aapki mental aur physical wellbeing ke liye bahut important hai, aur main samajh raha hun ki aap isse struggle kar rahe honge. 😴 Main kuch caring suggestions share karta hun:\n\n🌙 **Apna Sleep Sanctuary banaaiye:**\n• Apne room ko cool (18-20°C ke around) aur dark rakhiye\n• Kuch gentle, calming music ya white noise try kariye\n• Sone se 1 ghanta pehle phone band kar diye - aapke mind ko unwind karna hai\n\n✨ **Soothing Bedtime Rituals:**\n• Sone se pehle warm shower ya bath liye\n• Kuch gentle stretches ya yoga kariye\n• Kuch light aur pleasant padhne ki koshish kariye\n• Aaj ke 3 cheezon ke liye gratitude likh liye\n\n🕐 **Healthy Sleep Schedule:**\n• Roz same time pe sone aur uthne ki try kariye\n• Dopahar 2 baje ke baad caffeine limit kariye\n• Agar 20 minute mein neend nahi aati, to uthkar koi quiet activity kariye\n\nYaad rakhiye, good sleep koi luxury nahi - ye aapki healing aur happiness ke liye necessity hai. Jab neend aaye to sweet dreams! 💤",
            
            'marathi': "झोप तुमच्या मानसिक आणि शारीरिक कल्याणासाठी खूप महत्वाची आहे, आणि मला समजत आहे की तुम्ही यामुळे त्रस्त असाल. 😴 मी काही काळजीपूर्वक सल्ले शेअर करतो:\n\n🌙 **तुमचे Sleep Sanctuary तयार करा:**\n• तुमची खोली थंड (18-20°C च्या आसपास) आणि अंधारमय ठेवा\n• काही सौम्य, शांत संगीत किंवा white noise try करा\n• झोपण्याच्या 1 तास आधी फोन बंद करा - तुमच्या मनाला unwind करायला हवे\n\n✨ **शांतकारक झोपण्याच्या वेळेच्या विधी:**\n• झोपण्याआधी उबदार आंघोळ किंवा बाथ घ्या\n• काही gentle stretches किंवा yoga करा\n• काहीतरी हलके आणि आनंददायी वाचण्याचा प्रयत्न करा\n• आजच्या 3 गोष्टींसाठी कृतज्ञता लिहा\n\n🕐 **निरोगी झोपेचे वेळापत्रक:**\n• दररोज समान वेळी झोपण्याचा आणि उठण्याचा प्रयत्न करा\n• दुपारी 2 नंतर कॅफीन मर्यादित करा\n• जर 20 मिनिटांत झोप येत नसेल तर उठा आणि काहीतरी शांत काम करा\n\nलक्षात ठेवा, चांगली झोप ही लक्झरी नाही - ती तुमच्या बरे होण्यासाठी आणि आनंदासाठी आवश्यक आहे. झोप आल्यावर गोड स्वप्ने! 💤"
        }
        
        return {
            "response": sleep_responses.get(detected_lang, sleep_responses['english']),
            "crisis": False
        }
    
    # Depression/Sadness responses
    sadness_keywords = {
        'english': ['sad', 'depressed', 'down', 'lonely', 'empty', 'hopeless', 'worthless'],
        'hindi': ['दुखी', 'उदास', 'अकेला', 'खाली', 'निराश', 'अवसाद'],
        'hinglish': ['sad', 'udaas', 'lonely', 'down', 'depressed', 'akela'],
        'marathi': ['दुःखी', 'उदास', 'एकटे', 'निराश', 'रिकामे']
    }
    
    if any(any(keyword in message_lower for keyword in keywords) for keywords in sadness_keywords.values()):
        sadness_responses = {
            'english': "I can feel the heaviness in your words, and I want you to know that your pain is real and valid. You're being so brave by reaching out. 💙 Let me sit with you in this moment:\n\n🫂 **You Are Not Alone:**\n• What you're feeling is part of the human experience\n• Many people have walked this path and found their way to brighter days\n• Reaching out like this shows incredible strength\n\n🌱 **Small Steps Forward:**\n• Try to do one tiny thing that usually brings you comfort\n• Step outside for just 2 minutes if possible - fresh air can help\n• Reach out to one person who cares about you\n• Remember to eat something nourishing today\n\n🤗 **Gentle Self-Compassion:**\n• Speak to yourself like you would to a dear friend\n• It's okay to not be okay right now\n• Healing isn't linear - small steps count\n• You matter, even when it doesn't feel like it\n\nIf these feelings persist or get stronger, please consider talking to a counselor. You deserve professional support and care. I believe in your ability to get through this. 🌅",
            
            'hindi': "मैं आपके शब्दों में भारीपन महसूस कर रहा हूँ, और मैं चाहता हूँ कि आप जानें कि आपका दर्द वास्तविक और सही है। आपने संपर्क करके बहुत बहादुरी दिखाई है। 💙 मुझे इस पल में आपके साथ बैठने दें:\n\n🫂 **आप अकेले नहीं हैं:**\n• आप जो महसूस कर रहे हैं वह मानवीय अनुभव का हिस्सा है\n• कई लोगों ने इस रास्ते पर चलकर उज्जवल दिनों का रास्ता खोजा है\n• इस तरह से संपर्क करना अविश्वसनीय शक्ति दिखाता है\n\n🌱 **आगे की छोटी शुरुआत:**\n• एक छोटी सी चीज़ करने की कोशिश करें जो आमतौर पर आपको सुकून देती है\n• यदि संभव हो तो सिर्फ 2 मिनट के लिए बाहर जाएं - ताजी हवा मदद कर सकती है\n• किसी ऐसे व्यक्ति से संपर्क करें जो आपकी परवाह करता है\n• आज कुछ पौष्टिक खाना याद रखें\n\n🤗 **कोमल आत्म-करुणा:**\n• अपने साथ वैसे बात करें जैसे आप किसी प्रिय मित्र से करते हैं\n• अभी ठीक न होना ठीक है\n• उपचार एक सीधी रेखा में नहीं होता - छोटे कदम मायने रखते हैं\n• आप महत्वपूर्ण हैं, भले ही यह महसूस न हो\n\nयदि ये भावनाएं बनी रहती हैं या तेज़ हो जाती हैं, तो कृपया किसी काउंसलर से बात करने पर विचार करें। आप पेशेवर सहायता और देखभाल के हकदार हैं। मुझे आपकी इससे गुजरने की क्षमता पर विश्वास है। 🌅",
            
            'hinglish': "Main aapke words mein heaviness feel kar raha hun, aur main chahta hun ki aap jaanein ki aapka pain real aur valid hai. Aapne reach out karke bahut brave kaam kiya hai. 💙 Mujhe is moment mein aapke saath baithne dein:\n\n🫂 **Aap Akele Nahi Hain:**\n• Aap jo feel kar rahe hain wo human experience ka hissa hai\n• Bahut log is path pe chale hain aur brighter days ka raasta dhundha hai\n• Aise reach out karna incredible strength dikhata hai\n\n🌱 **Aage Ki Chhoti Shuruyaat:**\n• Ek tiny cheez karne ki try kariye jo usually aapko comfort deti hai\n• Possible ho to sirf 2 minute ke liye bahar jaayiye - fresh air help kar sakti hai\n• Kisi aise person ko reach out kariye jo aapki care karta hai\n• Aaj kuch nourishing khana yaad rakhiyega\n\n🤗 **Gentle Self-Compassion:**\n• Apne saath waise baat kariye jaise koi dear friend se karte hain\n• Abhi okay na hona, okay hai\n• Healing linear nahi hoti - small steps count karte hain\n• Aap matter karte hain, even jab aisa feel nahi hota\n\nAgar ye feelings persist kare ya stronger ho jaaye, to please counselor se baat karne ka consider kariye. Aap professional support aur care ke deserve karte hain. Mujhe aapki is se guzarne ki ability pe belief hai. 🌅",
            
            'marathi': "मी तुमच्या शब्दांत जडपणा feel करत आहे, आणि मला तुम्हाला हे कळावे अशी इच्छा आहे की तुमचे pain खरे आणि valid आहे. तुम्ही reach out करून खूप brave काम केले आहे. 💙 मला या क्षणात तुमच्यासोबत बसू द्या:\n\n🫂 **तुम्ही एकटे नाही आहात:**\n• तुम्ही जे feel करत आहात ते human experience चा भाग आहे\n• बरेच लोक या path वर चालले आहेत आणि त्यांनी brighter days चा रस्ता शोधला आहे\n• अशा प्रकारे reach out करणे incredible strength दाखवते\n\n🌱 **पुढची छोटी सुरुवात:**\n• एक tiny गोष्ट करण्याचा प्रयत्न करा जी सहसा तुम्हाला comfort देते\n• शक्य असल्यास फक्त 2 मिनिटांसाठी बाहेर जा - fresh air मदत करू शकते\n• अशा एखाद्या व्यक्तीला reach out करा जी तुमची care करते\n• आज काहीतरी पौष्टिक खाणे लक्षात ठेवा\n\n🤗 **सौम्य Self-Compassion:**\n• स्वतःशी असे बोला जसे तुम्ही एखाद्या dear मित्राशी बोलता\n• आता okay नसणे, okay आहे\n• Healing linear नसते - small steps चे महत्त्व आहे\n• तुमचे महत्त्व आहे, जरी असे वाटत नसले तरी\n\nजर ही feelings कायम राहतात किंवा मजबूत होतात, तर कृपया counselor शी बोलण्याचा विचार करा. तुम्ही professional support आणि care ला deserve करता. मला तुमच्या यातून बाहेर पडण्याच्या क्षमतेवर विश्वास आहे. 🌅"
        }
        
        return {
            "response": sadness_responses.get(detected_lang, sadness_responses['english']),
            "crisis": False
        }
    
    # Default friendly responses based on language
    default_responses = {
        'english': "Thank you so much for sharing with me - it means a lot that you trust me with your thoughts. 😊 I'm here to listen and support you through whatever you're experiencing.\n\n💬 **I'm here for you with:**\n• Stress and anxiety support\n• Sleep guidance and relaxation techniques\n• Emotional support and coping strategies\n• Mental health resources and information\n• Just someone to listen when you need it\n\n🌟 **Remember:** You're taking a positive step by being here. Mental health conversations take courage, and I'm honored to be part of your journey.\n\nHow can I best support you today? What's on your mind? 💙",
        
        'hindi': "मेरे साथ साझा करने के लिए आपका बहुत-बहुत धन्यवाद - यह मेरे लिए बहुत मायने रखता है कि आपने मुझ पर अपने विचारों को साझा करने का भरोसा किया। 😊 मैं यहाँ आपकी बात सुनने और आपके जो भी अनुभव हो रहे हैं, उसमें आपका साथ देने के लिए हूँ।\n\n💬 **मैं आपके लिए यहाँ हूँ:**\n• तनाव और चिंता का समर्थन\n• नींद की मार्गदर्शन और विश्राम तकनीक\n• भावनात्मक समर्थन और निपटने की रणनीति\n• मानसिक स्वास्थ्य संसाधन और जानकारी\n• बस कोई जो सुने जब आपको इसकी ज़रूरत हो\n\n🌟 **याद रखें:** यहाँ होकर आप एक सकारात्मक कदम उठा रहे हैं। मानसिक स्वास्थ्य की बातचीत में साहस लगता है, और मैं आपकी यात्रा का हिस्सा होने से सम्मानित महसूस करता हूँ।\n\nआज मैं आपकी सबसे अच्छी तरह से कैसे सहायता कर सकता हूँ? आपके मन में क्या है? 💙",
        
        'hinglish': "Mere saath share karne ke liye aapka bahut-bahut dhanywaad - ye mere liye bahut matter karta hai ki aapne mujhpe apne thoughts share karne ka bharosa kiya. 😊 Main yahan aapki baat sunने aur jo bhi aap experience kar rahe hain, usमें aapka saath dene के liye hun.\n\n💬 **Main aapके liye yahan hun:**\n• Stress aur anxiety का support\n• Sleep guidance aur relaxation techniques\n• Emotional support aur coping strategies\n• Mental health resources aur information\n• Bas koi jo सुने jab aapko zaroorat ho\n\n🌟 **Yaad rakhiye:** Yahan hokar aap ek positive step utha rahe hain. Mental health conversations mein courage lagta hai, aur main aapki journey ka hissa hone se honored feel karta hun.\n\nAaj main aapki sabse acchi tarah se kaise help kar sakta hun? Aapके mind mein kya hai? 💙",
        
        'marathi': "माझ्यासोबत share करण्याबद्दल तुमचे खूप-खूप धन्यवाद - हे माझ्यासाठी खूप महत्त्वाचे आहे की तुम्ही तुमचे विचार share करण्यासाठी माझ्यावर विश्वास ठेवला. 😊 मी इथे तुमचे बोलणे ऐकण्यासाठी आणि तुम्ही जे काही experience करत आहात त्यात तुम्हाला साथ देण्यासाठी आहे.\n\n💬 **मी तुमच्यासाठी इथे आहे:**\n• Stress आणि anxiety चा support\n• Sleep guidance आणि relaxation techniques\n• Emotional support आणि coping strategies\n• Mental health resources आणि information\n• फक्त कोणी जो ऐकेल जेव्हा तुम्हाला गरज असेल\n\n🌟 **लक्षात ठेवा:** इथे असून तुम्ही एक positive step उचलत आहात. Mental health conversations मध्ये courage लागते, आणि मी तुमच्या journey चा भाग असण्याने honored feel करतो.\n\nआज मी तुमची सर्वोत्तम पद्धतीने कशी मदत करू शकतो? तुमच्या मनात काय आहे? 💙"
    }
    
    return {
        "response": default_responses.get(detected_lang, default_responses['english']),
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

@app.route('/rewards')
def rewards():
    """Display user rewards and coupons"""
    user_hash = get_or_create_user()
    user_rewards = get_user_rewards(user_hash)
    
    # Get user data for points display
    conn = sqlite3.connect('mental_health.db')
    c = conn.cursor()
    c.execute('SELECT total_points FROM users WHERE user_hash = ?', (user_hash,))
    result = c.fetchone()
    current_points = result[0] if result else 0
    conn.close()
    
    # Calculate next milestone
    milestones = [50, 100, 200, 300, 500, 750, 1000]
    next_milestone = None
    points_to_next = 0
    
    for milestone in milestones:
        if current_points < milestone:
            next_milestone = milestone
            points_to_next = milestone - current_points
            break
    
    template = get_base_template().replace('{% block content %}{% endblock %}', '''
    <div class="row">
        <div class="col-md-8">
            <div class="d-flex justify-content-between align-items-center mb-4">
                <h2><i class="fas fa-gift text-warning"></i> Your Rewards & Coupons</h2>
                <div class="points-display">
                    <h5><i class="fas fa-star"></i> {{ current_points }} Points</h5>
                    {% if next_milestone %}
                    <small>{{ points_to_next }} points to next reward!</small>
                    {% else %}
                    <small>🏆 All milestones reached!</small>
                    {% endif %}
                </div>
            </div>
            
            {% if rewards %}
            <div class="row">
                {% for reward in rewards %}
                <div class="col-md-6 mb-4">
                    <div class="card reward-card h-100">
                        <div class="card-header bg-gradient text-white text-center" 
                             style="background: linear-gradient(135deg, #667eea, #764ba2);">
                            <h5 class="mb-0">{{ reward[3] }}</h5>
                        </div>
                        <div class="card-body text-center">
                            <p class="card-text mb-3">{{ reward[4] }}</p>
                            {% if reward[5] %}
                            <div class="coupon-code p-3 mb-3" style="background: rgba(102, 126, 234, 0.1); border-radius: 10px;">
                                <strong>Coupon Code:</strong><br>
                                <span class="h4 text-primary font-monospace">{{ reward[5] }}</span>
                            </div>
                            {% endif %}
                            <div class="mb-3">
                                <small class="text-muted">
                                    Earned: {{ reward[7][:10] }}<br>
                                    {% if reward[9] %}
                                    Expires: {{ reward[9][:10] }}
                                    {% endif %}
                                </small>
                            </div>
                            {% if not reward[8] %}
                            <form method="POST" action="/rewards/claim">
                                <input type="hidden" name="reward_id" value="{{ reward[0] }}">
                                <button type="submit" class="btn btn-success">
                                    <i class="fas fa-check"></i> Claim Reward
                                </button>
                            </form>
                            {% else %}
                            <span class="badge bg-success">✓ Claimed</span>
                            {% endif %}
                        </div>
                    </div>
                </div>
                {% endfor %}
            </div>
            {% else %}
            <div class="card text-center">
                <div class="card-body py-5">
                    <i class="fas fa-gift fa-4x text-muted mb-4"></i>
                    <h4>No Rewards Yet</h4>
                    <p class="lead">Start earning points to unlock amazing rewards!</p>
                    <a href="/screening" class="btn btn-primary me-2">Take Assessment (+10 points)</a>
                    <a href="/chatbot" class="btn btn-success">Chat with AI (+5 points)</a>
                </div>
            </div>
            {% endif %}
        </div>
        
        <div class="col-md-4">
            <div class="card">
                <div class="card-header bg-info text-white">
                    <h5><i class="fas fa-trophy"></i> Reward Milestones</h5>
                </div>
                <div class="card-body">
                    <div class="milestone-list">
                        <div class="milestone-item d-flex justify-content-between align-items-center mb-3 p-2 rounded" 
                             style="background: {{ 'rgba(40, 167, 69, 0.1)' if current_points >= 50 else 'rgba(108, 117, 125, 0.1)' }};">
                            <div>
                                <strong>🎉 Welcome Gift</strong><br>
                                <small>Wellness starter pack</small>
                            </div>
                            <div class="text-end">
                                {% if current_points >= 50 %}
                                <i class="fas fa-check-circle text-success"></i>
                                {% else %}
                                <span class="badge bg-secondary">50 pts</span>
                                {% endif %}
                            </div>
                        </div>
                        
                        <div class="milestone-item d-flex justify-content-between align-items-center mb-3 p-2 rounded" 
                             style="background: {{ 'rgba(40, 167, 69, 0.1)' if current_points >= 100 else 'rgba(108, 117, 125, 0.1)' }};">
                            <div>
                                <strong>💝 Book Voucher</strong><br>
                                <small>25% off books</small>
                            </div>
                            <div class="text-end">
                                {% if current_points >= 100 %}
                                <i class="fas fa-check-circle text-success"></i>
                                {% else %}
                                <span class="badge bg-secondary">100 pts</span>
                                {% endif %}
                            </div>
                        </div>
                        
                        <div class="milestone-item d-flex justify-content-between align-items-center mb-3 p-2 rounded" 
                             style="background: {{ 'rgba(40, 167, 69, 0.1)' if current_points >= 200 else 'rgba(108, 117, 125, 0.1)' }};">
                            <div>
                                <strong>🧠 Free Session</strong><br>
                                <small>Counseling session</small>
                            </div>
                            <div class="text-end">
                                {% if current_points >= 200 %}
                                <i class="fas fa-check-circle text-success"></i>
                                {% else %}
                                <span class="badge bg-secondary">200 pts</span>
                                {% endif %}
                            </div>
                        </div>
                        
                        <div class="milestone-item d-flex justify-content-between align-items-center mb-3 p-2 rounded" 
                             style="background: {{ 'rgba(40, 167, 69, 0.1)' if current_points >= 300 else 'rgba(108, 117, 125, 0.1)' }};">
                            <div>
                                <strong>⭐ Premium Access</strong><br>
                                <small>1-month premium</small>
                            </div>
                            <div class="text-end">
                                {% if current_points >= 300 %}
                                <i class="fas fa-check-circle text-success"></i>
                                {% else %}
                                <span class="badge bg-secondary">300 pts</span>
                                {% endif %}
                            </div>
                        </div>
                        
                        <div class="milestone-item d-flex justify-content-between align-items-center mb-3 p-2 rounded" 
                             style="background: {{ 'rgba(40, 167, 69, 0.1)' if current_points >= 500 else 'rgba(108, 117, 125, 0.1)' }};">
                            <div>
                                <strong>🌟 Wellness Kit</strong><br>
                                <small>Complete package</small>
                            </div>
                            <div class="text-end">
                                {% if current_points >= 500 %}
                                <i class="fas fa-check-circle text-success"></i>
                                {% else %}
                                <span class="badge bg-secondary">500 pts</span>
                                {% endif %}
                            </div>
                        </div>
                        
                        <div class="milestone-item d-flex justify-content-between align-items-center mb-3 p-2 rounded" 
                             style="background: {{ 'rgba(40, 167, 69, 0.1)' if current_points >= 750 else 'rgba(108, 117, 125, 0.1)' }};">
                            <div>
                                <strong>🎓 Masterclass</strong><br>
                                <small>Exclusive series</small>
                            </div>
                            <div class="text-end">
                                {% if current_points >= 750 %}
                                <i class="fas fa-check-circle text-success"></i>
                                {% else %}
                                <span class="badge bg-secondary">750 pts</span>
                                {% endif %}
                            </div>
                        </div>
                        
                        <div class="milestone-item d-flex justify-content-between align-items-center mb-3 p-2 rounded" 
                             style="background: {{ 'rgba(40, 167, 69, 0.1)' if current_points >= 1000 else 'rgba(108, 117, 125, 0.1)' }};">
                            <div>
                                <strong>🏆 Champion</strong><br>
                                <small>VIP access</small>
                            </div>
                            <div class="text-end">
                                {% if current_points >= 1000 %}
                                <i class="fas fa-check-circle text-success"></i>
                                {% else %}
                                <span class="badge bg-secondary">1000 pts</span>
                                {% endif %}
                            </div>
                        </div>
                    </div>
                </div>
            </div>
            
            <div class="card mt-4">
                <div class="card-header bg-primary text-white">
                    <h5><i class="fas fa-info-circle"></i> How to Earn Points</h5>
                </div>
                <div class="card-body">
                    <ul class="list-unstyled">
                        <li class="mb-2"><i class="fas fa-clipboard-check text-primary"></i> Complete Assessment: <strong>+10 points</strong></li>
                        <li class="mb-2"><i class="fas fa-robot text-success"></i> Chat with AI: <strong>+5 points</strong></li>
                        <li class="mb-2"><i class="fas fa-book text-info"></i> Use Resources: <strong>+3 points</strong></li>
                        <li class="mb-2"><i class="fas fa-calendar text-warning"></i> Book Counselor: <strong>+15 points</strong></li>
                        <li class="mb-2"><i class="fas fa-user-plus text-secondary"></i> Complete Profile: <strong>+20 points</strong></li>
                    </ul>
                </div>
            </div>
        </div>
    </div>
    ''')
    
    return render_template_string(template, rewards=user_rewards, current_points=current_points, 
                                next_milestone=next_milestone, points_to_next=points_to_next)

@app.route('/rewards/claim', methods=['POST'])
def claim_reward_route():
    """Claim a reward"""
    user_hash = get_or_create_user()
    reward_id = request.form.get('reward_id')
    
    if reward_id:
        claim_reward(user_hash, reward_id)
        flash('🎉 Reward claimed successfully! Check your email for details.', 'success')
    
    return redirect(url_for('rewards'))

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
    <link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>💙</text></svg>">
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css" rel="stylesheet">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <style>
        /* === PREMIUM TYPOGRAPHY === */
        * {{
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
        }}
        
        /* === PREMIUM BODY & BACKGROUNDS === */
        body {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            background-attachment: fixed;
            font-weight: 400;
            letter-spacing: -0.01em;
        }}
        
        [data-bs-theme="dark"] body {{
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
        }}
        
        /* === GLASSMORPHISM CONTAINER === */
        .container {{
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
        }}
        
        /* === PREMIUM NAVBAR === */
        .navbar {{
            background: rgba(255, 255, 255, 0.1) !important;
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border-bottom: 1px solid rgba(255, 255, 255, 0.2);
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.1);
            transition: all 0.3s ease;
        }}
        
        [data-bs-theme="dark"] .navbar {{
            background: rgba(0, 0, 0, 0.2) !important;
            border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        }}
        
        .navbar-brand {{
            font-weight: 700;
            font-size: 1.5rem;
            color: white !important;
            text-shadow: 0 2px 10px rgba(0, 0, 0, 0.3);
        }}
        
        .nav-link {{
            color: rgba(255, 255, 255, 0.9) !important;
            font-weight: 500;
            transition: all 0.3s ease;
            padding: 0.75rem 1rem !important;
            border-radius: 8px;
            margin: 0 2px;
        }}
        
        .nav-link:hover {{
            color: white !important;
            background: rgba(255, 255, 255, 0.1);
            transform: translateY(-1px);
        }}
        
        /* === PREMIUM CARDS === */
        .card {{
            background: rgba(255, 255, 255, 0.1);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border: 1px solid rgba(255, 255, 255, 0.2);
            border-radius: 20px;
            box-shadow: 0 20px 40px rgba(0, 0, 0, 0.1);
            transition: all 0.4s cubic-bezier(0.4, 0, 0.2, 1);
            overflow: hidden;
        }}
        
        .card:hover {{
            transform: translateY(-8px);
            box-shadow: 0 30px 60px rgba(0, 0, 0, 0.2);
            border-color: rgba(255, 255, 255, 0.3);
        }}
        
        [data-bs-theme="dark"] .card {{
            background: rgba(0, 0, 0, 0.2);
            border: 1px solid rgba(255, 255, 255, 0.1);
        }}
        
        [data-bs-theme="dark"] .card:hover {{
            border-color: rgba(255, 255, 255, 0.2);
        }}
        
        .card-body {{
            padding: 2rem;
            color: white;
        }}
        
        /* === PREMIUM BUTTONS === */
        .btn {{
            border-radius: 12px;
            padding: 12px 24px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            font-size: 0.875rem;
            border: none;
            position: relative;
            overflow: hidden;
            transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
            box-shadow: 0 8px 25px rgba(0, 0, 0, 0.15);
        }}
        
        .btn::before {{
            content: '';
            position: absolute;
            top: 0;
            left: -100%;
            width: 100%;
            height: 100%;
            background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.2), transparent);
            transition: left 0.5s;
        }}
        
        .btn:hover::before {{
            left: 100%;
        }}
        
        .btn-primary {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }}
        
        .btn-primary:hover {{
            background: linear-gradient(135deg, #5a6fd8 0%, #6a4190 100%);
            transform: translateY(-2px);
            box-shadow: 0 12px 35px rgba(102, 126, 234, 0.4);
        }}
        
        .btn-success {{
            background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%);
        }}
        
        .btn-success:hover {{
            background: linear-gradient(135deg, #0f8a7f 0%, #32d470 100%);
            transform: translateY(-2px);
            box-shadow: 0 12px 35px rgba(17, 153, 142, 0.4);
        }}
        
        .btn-info {{
            background: linear-gradient(135deg, #3b82f6 0%, #8b5cf6 100%);
        }}
        
        .btn-info:hover {{
            background: linear-gradient(135deg, #2563eb 0%, #7c3aed 100%);
            transform: translateY(-2px);
            box-shadow: 0 12px 35px rgba(59, 130, 246, 0.4);
        }}
        
        .btn-warning {{
            background: linear-gradient(135deg, #f59e0b 0%, #ef4444 100%);
        }}
        
        .btn-warning:hover {{
            background: linear-gradient(135deg, #d97706 0%, #dc2626 100%);
            transform: translateY(-2px);
            box-shadow: 0 12px 35px rgba(245, 158, 11, 0.4);
        }}
        
        /* === PREMIUM FORMS === */
        .form-control, .form-select {{
            background: rgba(255, 255, 255, 0.1);
            border: 1px solid rgba(255, 255, 255, 0.2);
            border-radius: 12px;
            padding: 12px 18px;
            color: white;
            font-weight: 400;
            transition: all 0.3s ease;
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
        }}
        
        .form-control::placeholder {{
            color: rgba(255, 255, 255, 0.6);
        }}
        
        .form-control:focus, .form-select:focus {{
            background: rgba(255, 255, 255, 0.15);
            border-color: rgba(255, 255, 255, 0.4);
            box-shadow: 0 0 20px rgba(255, 255, 255, 0.1);
            color: white;
            outline: none;
        }}
        
        [data-bs-theme="dark"] .form-control,
        [data-bs-theme="dark"] .form-select {{
            background: rgba(0, 0, 0, 0.2);
            border-color: rgba(255, 255, 255, 0.1);
        }}
        
        [data-bs-theme="dark"] .form-control:focus,
        [data-bs-theme="dark"] .form-select:focus {{
            background: rgba(0, 0, 0, 0.3);
            border-color: rgba(255, 255, 255, 0.2);
        }}
        
        /* === PREMIUM ALERTS === */
        .alert {{
            background: rgba(255, 255, 255, 0.1);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border: 1px solid rgba(255, 255, 255, 0.2);
            border-radius: 16px;
            color: white;
            box-shadow: 0 15px 35px rgba(0, 0, 0, 0.1);
        }}
        
        .alert-success {{
            background: rgba(17, 153, 142, 0.2);
            border-color: rgba(17, 153, 142, 0.3);
        }}
        
        .alert-danger {{
            background: rgba(239, 68, 68, 0.2);
            border-color: rgba(239, 68, 68, 0.3);
        }}
        
        /* === CRISIS ALERT === */
        .crisis-alert {{
            background: linear-gradient(135deg, rgba(239, 68, 68, 0.2) 0%, rgba(220, 38, 38, 0.3) 100%);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            color: white;
            padding: 24px;
            border-radius: 20px;
            margin: 24px 0;
            border: 1px solid rgba(239, 68, 68, 0.4);
            box-shadow: 0 20px 40px rgba(239, 68, 68, 0.1);
            animation: pulse 2s infinite;
        }}
        
        @keyframes pulse {{
            0% {{ box-shadow: 0 20px 40px rgba(239, 68, 68, 0.1); }}
            50% {{ box-shadow: 0 25px 50px rgba(239, 68, 68, 0.2); }}
            100% {{ box-shadow: 0 20px 40px rgba(239, 68, 68, 0.1); }}
        }}
        
        /* === BADGE ITEMS === */
        .badge-item {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 12px 20px;
            margin: 6px;
            border-radius: 25px;
            display: inline-block;
            font-weight: 600;
            box-shadow: 0 8px 25px rgba(102, 126, 234, 0.3);
            transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
            border: 1px solid rgba(255, 255, 255, 0.2);
        }}
        
        .badge-item:hover {{
            transform: translateY(-2px);
            box-shadow: 0 12px 35px rgba(102, 126, 234, 0.4);
        }}
        
        /* === RESOURCE CARDS === */
        .resource-card {{
            transition: all 0.4s cubic-bezier(0.4, 0, 0.2, 1);
            position: relative;
        }}
        
        .resource-card:hover {{
            transform: translateY(-10px) scale(1.02);
        }}
        
        .resource-card::after {{
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: linear-gradient(135deg, rgba(255, 255, 255, 0.1) 0%, rgba(255, 255, 255, 0.05) 100%);
            opacity: 0;
            transition: opacity 0.3s ease;
            border-radius: 20px;
            pointer-events: none;
        }}
        
        .resource-card:hover::after {{
            opacity: 1;
        }}
        
        /* === POINTS DISPLAY === */
        .points-display {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 20px;
            border-radius: 20px;
            text-align: center;
            box-shadow: 0 20px 40px rgba(102, 126, 234, 0.2);
            border: 1px solid rgba(255, 255, 255, 0.2);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
        }}
        
        /* === JUMBOTRON === */
        .jumbotron {{
            background: rgba(255, 255, 255, 0.1) !important;
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border: 1px solid rgba(255, 255, 255, 0.2);
            border-radius: 24px;
            color: white;
            box-shadow: 0 25px 50px rgba(0, 0, 0, 0.1);
        }}
        
        /* === PREMIUM ICONS === */
        .fa-3x {{
            filter: drop-shadow(0 4px 8px rgba(0, 0, 0, 0.2));
            transition: all 0.3s ease;
        }}
        
        .card:hover .fa-3x {{
            transform: scale(1.1);
        }}
        
        /* === PREMIUM HEADINGS === */
        h1, h2, h3, h4, h5, h6 {{
            font-weight: 700;
            color: white;
            text-shadow: 0 2px 4px rgba(0, 0, 0, 0.2);
        }}
        
        .display-4 {{
            font-weight: 800;
            background: linear-gradient(135deg, #ffffff 0%, #f8f9ff 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }}
        
        /* === ENHANCED SCROLLBAR === */
        ::-webkit-scrollbar {{
            width: 8px;
        }}
        
        ::-webkit-scrollbar-track {{
            background: rgba(255, 255, 255, 0.1);
        }}
        
        ::-webkit-scrollbar-thumb {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            border-radius: 4px;
        }}
        
        ::-webkit-scrollbar-thumb:hover {{
            background: linear-gradient(135deg, #5a6fd8 0%, #6a4190 100%);
        }}
        
        /* === ANIMATIONS === */
        @keyframes fadeInUp {{
            from {{
                opacity: 0;
                transform: translateY(30px);
            }}
            to {{
                opacity: 1;
                transform: translateY(0);
            }}
        }}
        
        .card {{
            animation: fadeInUp 0.6s ease forwards;
        }}
        
        .card:nth-child(2) {{ animation-delay: 0.1s; }}
        .card:nth-child(3) {{ animation-delay: 0.2s; }}
        .card:nth-child(4) {{ animation-delay: 0.3s; }}
        
        /* === RESPONSIVE ENHANCEMENTS === */
        @media (max-width: 768px) {{
            .card-body {{
                padding: 1.5rem;
            }}
            
            .btn {{
                padding: 10px 20px;
                font-size: 0.8rem;
            }}
            
            .navbar-brand {{
                font-size: 1.3rem;
            }}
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
                <a class="nav-link" href="/rewards"><i class="fas fa-gift"></i> Rewards</a>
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
@app.route('/', methods=['GET', 'POST'])
def home():
    # If user is not registered, redirect to welcome/signin page
    if not session.get('user_email'):
        return redirect(url_for('welcome'))
    
    # If user is signed in, show the dashboard
    user_hash = get_or_create_user()
    
    # Get user data for progress display with error handling
    user_data = None
    try:
        result = execute_db_query(
            'SELECT total_points, badges FROM users WHERE user_hash = ?',
            params=(user_hash,),
            fetch_one=True
        )
        if result:
            user_data = {
                'total_points': result[0] or 0,
                'badges': json.loads(result[1] or '[]')
            }
    except Exception as e:
        logger.error(f"Failed to get user data for home page: {e}")
        # Provide fallback data to prevent page crash
        user_data = {'total_points': 0, 'badges': []}
    
    template = get_base_template().replace('{% block content %}{% endblock %}', get_home_template())
    return render_template_string(template, user_data=user_data)

@app.route('/welcome')
def welcome():
    """Welcome page that serves as the start page with signup/signin options"""
    template = get_base_template().replace('{% block content %}{% endblock %}', '''
    <div class="hero-section text-center py-5 mb-5">
        <div class="container">
            <div class="row justify-content-center">
                <div class="col-lg-8">
                    <div class="hero-card p-5 rounded shadow-lg">
                        <i class="fas fa-heart hero-icon mb-4"></i>
                        <h1 class="display-4 fw-bold mb-3">Welcome to Your Mental Wellness Journey</h1>
                        <p class="lead mb-4">A safe, private space for mental health support with AI guidance, assessments, and resources in multiple languages</p>
                        
                        <div class="row g-4 mb-5">
                            <div class="col-md-4">
                                <div class="feature-card h-100 p-3">
                                    <i class="fas fa-shield-alt feature-icon mb-3"></i>
                                    <h5>Complete Privacy</h5>
                                    <p class="small">No names required. Your mental health journey stays anonymous.</p>
                                </div>
                            </div>
                            <div class="col-md-4">
                                <div class="feature-card h-100 p-3">
                                    <i class="fas fa-language feature-icon mb-3"></i>
                                    <h5>Multi-Language</h5>
                                    <p class="small">Support in English, Hindi, Hinglish & Marathi</p>
                                </div>
                            </div>
                            <div class="col-md-4">
                                <div class="feature-card h-100 p-3">
                                    <i class="fas fa-robot feature-icon mb-3"></i>
                                    <h5>AI-Powered</h5>
                                    <p class="small">Intelligent chatbot with crisis detection & support</p>
                                </div>
                            </div>
                        </div>
                        
                        <div class="auth-buttons">
                            <a href="/signup" class="btn btn-primary btn-lg me-3 px-4">
                                <i class="fas fa-user-plus me-2"></i>Get Started
                            </a>
                            <a href="/signin" class="btn btn-outline-primary btn-lg px-4">
                                <i class="fas fa-sign-in-alt me-2"></i>Sign In
                            </a>
                        </div>
                        
                        <div class="mt-4">
                            <p class="small text-muted">
                                Or <a href="/dashboard" class="text-decoration-none">continue anonymously</a> without creating an account
                            </p>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
    
    <div class="container">
        <div class="row">
            <div class="col-md-4">
                <div class="info-card text-center p-4 mb-4">
                    <i class="fas fa-clipboard-check info-icon mb-3"></i>
                    <h5>Mental Health Assessments</h5>
                    <p>PHQ-9 & GAD-7 screenings with instant results</p>
                </div>
            </div>
            <div class="col-md-4">
                <div class="info-card text-center p-4 mb-4">
                    <i class="fas fa-book-open info-icon mb-3"></i>
                    <h5>Resource Library</h5>
                    <p>Curated mental health resources in multiple languages</p>
                </div>
            </div>
            <div class="col-md-4">
                <div class="info-card text-center p-4 mb-4">
                    <i class="fas fa-calendar-alt info-icon mb-3"></i>
                    <h5>Professional Support</h5>
                    <p>Connect with licensed counselors confidentially</p>
                </div>
            </div>
        </div>
        
        <div class="crisis-card text-center p-4 mt-4">
            <h5><i class="fas fa-exclamation-triangle me-2"></i>Need Immediate Help?</h5>
            <div class="row mt-3">
                <div class="col-md-4"><strong>US:</strong> 988 Suicide & Crisis Lifeline</div>
                <div class="col-md-4"><strong>UK:</strong> 116 123 Samaritans</div>
                <div class="col-md-4"><strong>India:</strong> 1860-2662-345 Vandrevala</div>
            </div>
        </div>
    </div>
    ''')
    return render_template_string(template)

@app.route('/dashboard')
def dashboard():
    """Original dashboard - accessible for anonymous users"""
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
            .then(response => {
                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                return response.json();
            })
            .then(data => {
                addMessageToChat('AI Assistant', data.response, 'ai');
                
                if (data.crisis) {
                    showCrisisAlert(data.helplines);
                }
            })
            .catch(error => {
                console.error('Chatbot API Error:', {
                    message: error.message || 'Unknown error',
                    name: error.name || 'Error',
                    stack: error.stack || 'No stack trace available'
                });
                addMessageToChat('AI Assistant', 'Sorry, I encountered an error connecting to the chat service. Please try again.', 'ai');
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
    try:
        resources_list = execute_db_query(
            'SELECT * FROM resources ORDER BY language, resource_type',
            fetch_all=True
        )
        if resources_list is None:
            resources_list = []
            logger.warning("No resources found or database error occurred")
    except Exception as e:
        logger.error(f"Failed to fetch resources: {e}")
        resources_list = []
    
    # Group resources by language
    resources_by_lang = {}
    if resources_list and isinstance(resources_list, list):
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
                .then(response => {
                    if (!response.ok) {
                        throw new Error(`HTTP error! status: ${response.status}`);
                    }
                    return response.json();
                })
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
                    console.error('Resource completion error:', {
                        message: error.message || 'Unknown error',
                        name: error.name || 'Error',
                        stack: error.stack || 'No stack trace available',
                        resourceId: resourceId,
                        resourceType: resourceType
                    });
                    
                    // Show user-friendly error message
                    const alert = document.createElement('div');
                    alert.className = 'alert alert-danger alert-dismissible fade show';
                    alert.innerHTML = `
                        <strong>Error:</strong> Failed to mark resource as completed. Please try again.
                        <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
                    `;
                    document.querySelector('.container').insertBefore(alert, document.querySelector('h2').nextSibling);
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
    
    try:
        # Check if already completed
        existing_completion = execute_db_query(
            'SELECT id FROM resource_completions WHERE user_hash = ? AND resource_id = ?',
            params=(user_hash, resource_id),
            fetch_one=True
        )
        
        if existing_completion:
            return jsonify({'success': False, 'message': 'Already completed'})
        
        # Mark as completed
        completion_result = execute_db_query(
            'INSERT INTO resource_completions (user_hash, resource_id, resource_type) VALUES (?, ?, ?)',
            params=(user_hash, resource_id, resource_type),
            commit=True
        )
        
        if completion_result is None:
            logger.error(f"Failed to mark resource {resource_id} as completed for user {user_hash[:8]}...")
            return jsonify({'success': False, 'message': 'Database error occurred'})
        
        # Award points and check for badges
        add_points(user_hash, 15)
        
        # Check for resource-related badges
        count_result = execute_db_query(
            'SELECT COUNT(*) FROM resource_completions WHERE user_hash = ?',
            params=(user_hash,),
            fetch_one=True
        )
        
        completion_count = count_result[0] if count_result else 0
        
        if completion_count >= 5:
            add_points(user_hash, 0, "Resource Explorer")
        if completion_count >= 10:
            add_points(user_hash, 0, "Knowledge Seeker")
        
        logger.info(f"Resource {resource_id} completed by user {user_hash[:8]}... (total completions: {completion_count})")
        return jsonify({'success': True, 'points_earned': 15})
        
    except Exception as e:
        logger.error(f"Error completing resource {resource_id} for user {user_hash[:8] if user_hash else 'unknown'}...: {e}")
        return jsonify({'success': False, 'message': 'System error. Please try again later.'})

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
    
    # Store booking with error handling
    try:
        booking_result = execute_db_query(
            'INSERT INTO bookings (name, email, preferred_slot, counsellor, message) VALUES (?, ?, ?, ?, ?)',
            params=(name, email, preferred_slot, counsellor, message),
            commit=True
        )
        
        if booking_result is None:
            logger.error(f"Failed to store booking for {email}")
            flash("Sorry, there was an error processing your booking. Please try again.", "error")
            return redirect(url_for('booking'))
        
        logger.info(f"Booking submitted successfully for {email} with {counsellor}")
    except Exception as e:
        logger.error(f"Database error during booking submission for {email}: {e}")
        flash("Sorry, there was an error processing your booking. Please try again.", "error")
        return redirect(url_for('booking'))
    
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
    
    # Get user data with error handling
    user_data = {'total_points': 0, 'badges': []}
    try:
        user_result = execute_db_query(
            'SELECT total_points, badges FROM users WHERE user_hash = ?',
            params=(user_hash,),
            fetch_one=True
        )
        if user_result:
            user_data = {
                'total_points': user_result[0] or 0,
                'badges': json.loads(user_result[1] or '[]')
            }
    except Exception as e:
        logger.error(f"Failed to get user data for progress page: {e}")
    
    # Get screening history with error handling
    screenings = []
    try:
        screenings = execute_db_query(
            'SELECT screening_type, score, interpretation, created_at FROM screenings WHERE user_hash = ? ORDER BY created_at DESC LIMIT 10',
            params=(user_hash,),
            fetch_all=True
        ) or []
    except Exception as e:
        logger.error(f"Failed to get screening history for progress page: {e}")
    
    # Get resource completions with error handling
    resource_count = 0
    try:
        count_result = execute_db_query(
            'SELECT COUNT(*) FROM resource_completions WHERE user_hash = ?',
            params=(user_hash,),
            fetch_one=True
        )
        resource_count = count_result[0] if count_result else 0
    except Exception as e:
        logger.error(f"Failed to get resource completion count for progress page: {e}")
    
    # Generate badges HTML
    badges_html = ''
    if user_data['badges']:
        for badge in user_data['badges']:
            badges_html += f'<span class="badge-item"><i class="fas fa-award"></i> {badge}</span>'
    else:
        badges_html = '<p class="text-muted">No badges earned yet. Complete activities to earn your first badge!</p>'
    
    # Generate screenings HTML
    screenings_html = ''
    if screenings and isinstance(screenings, list):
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
                        <li class="mb-2"><i class="fas fa-clipboard-check text-primary"></i> <strong>{len(screenings) if isinstance(screenings, list) else 0}</strong> Screenings completed</li>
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