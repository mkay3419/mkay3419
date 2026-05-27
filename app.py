from flask import (
    Flask, render_template, jsonify,
    request, session, redirect, url_for, flash
)
from flask_migrate import Migrate
from functools import wraps
import datetime
import json
import os
from typing import Dict, Any
from models import db, User, Question, ExamResult, AIAlertLog, DetectionRecord

app = Flask(__name__)
app.secret_key = "ai_secure_exam_2024_secret_x9k#"
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///exam_portal.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)
migrate = Migrate(app, db)


# ══════════════════════════════════════════════════════
#  DATABASE HELPERS
# ══════════════════════════════════════════════════════

def get_questions():
    questions = Question.query.all()
    if not questions:
        # Fallback if DB not seeded
        return [
            {"id": 1, "text": "What does CPU stand for?", "options": ["Central Processing Unit", "Central Program Unit", "Computer Personal Unit", "Central Processor Unification"], "answer": 0},
            {"id": 2, "text": "Which programming language is known for its use in AI?", "options": ["C++", "Python", "HTML", "PHP"], "answer": 1},
            {"id": 3, "text": "What is the primary purpose of an Operating System?", "options": ["Gaming", "Manage resources", "Browsing", "Documents"], "answer": 1},
            {"id": 4, "text": "Which is non-volatile memory?", "options": ["RAM", "Cache", "ROM", "Registers"], "answer": 2},
            {"id": 5, "text": "What does HTML stand for?", "options": ["Hyper Text Markup Language", "High Tech Multi Language", "Hyper Transfer", "Home Tool"], "answer": 0}
        ]
    return [
        {
            "id": q.id,
            "text": q.text,
            "options": q.options,
            "answer": q.correct_answer
        } for q in questions
    ]

CHECKLIST_ITEMS = [
    {"id": "camera",   "icon": "fa-camera",       "label": "Camera Check",       "status": "verified"},
    {"id": "mic",      "icon": "fa-microphone",    "label": "Microphone Check",   "status": "verified"},
    {"id": "speaker",  "icon": "fa-volume-up",     "label": "Speaker Check",      "status": "verified"},
    {"id": "internet", "icon": "fa-wifi",          "label": "Internet Check",     "status": "verified"},
    {"id": "face",     "icon": "fa-user-circle",   "label": "Face Verification",  "status": "verified"},
    {"id": "id_card",  "icon": "fa-id-card",       "label": "ID Verification",    "status": "verified"},
    {"id": "room",     "icon": "fa-search",        "label": "Room Scan",          "status": "verified"},
]

STEPS = [
    {"num": 1, "label": "Camera",   "icon": "fa-camera"},
    {"num": 2, "label": "Audio",    "icon": "fa-microphone"},
    {"num": 3, "label": "Internet", "icon": "fa-wifi"},
    {"num": 4, "label": "Face",     "icon": "fa-user-circle"},
    {"num": 5, "label": "ID Card",  "icon": "fa-id-card"},
    {"num": 6, "label": "Room",     "icon": "fa-search"},
    {"num": 7, "label": "Ready",    "icon": "fa-check"},
]


# ══════════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════════
def build_nav(role: str, active_label: str):
    links = []
    if role == "admin":
        links = [
            {"label": "Dashboard",   "icon": "fa-th-large",  "href": "/dashboard"},
            {"label": "Camera Feed", "icon": "fa-video",     "href": "/camera"},
            {"label": "Alerts",      "icon": "fa-bell",      "href": "/alerts"},
            {"label": "Reports",     "icon": "fa-chart-bar", "href": "/reports"},
            {"label": "Settings",    "icon": "fa-cog",       "href": "/settings"},
            {"label": "Help",        "icon": "fa-question-circle", "href": "/help"},
        ]
    else:
        links = [
            {"label": "Pre-Exam Check", "icon": "fa-clipboard-check", "href": "/"},
            {"label": "Exam",           "icon": "fa-book-open",        "href": "/exam"},
        ]
    
    # Create copies to avoid mutating shared state if any, though it's local here
    processed_links = []
    for link in links:
        new_link = dict(link)
        new_link["active"] = (link["label"] == active_label)
        processed_links.append(new_link)
    
    processed_links.append({"label": "Logout", "icon": "fa-sign-out-alt", "active": False, "href": "/logout"})
    return processed_links

def get_current_user():
    username = session.get("user_id")
    if not username: return None
    
    u = User.query.filter_by(username=username).first()
    if not u: return None
    
    return {
        "name": u.full_name,
        "id": f"ID: {u.username}",
        "avatar": u.full_name[0].upper() if u.full_name else "?",
        "role": u.role,
        "subject": u.subject or "Exam System"
    }


# ══════════════════════════════════════════════════════
#  DECORATORS
# ══════════════════════════════════════════════════════
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get("role") != "admin":
            return redirect(url_for("index"))
        return f(*args, **kwargs)
    return decorated

def student_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get("role") != "student":
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated


# ══════════════════════════════════════════════════════
#  AUTH ROUTES
# ══════════════════════════════════════════════════════
@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard" if session["role"] == "admin" else "index"))

    error = None
    if request.method == "POST":
        uid  = request.form.get("student_id", "").strip()
        pw   = request.form.get("password", "").strip()
        role = request.form.get("role", "student")

        user = User.query.filter_by(username=uid, role=role).first()
        if user and user.password == pw: # Note: In production use password hashing
            session["user_id"] = uid
            session["role"]    = role
            session["verified"] = False
            return redirect(url_for("dashboard" if role == "admin" else "index"))
        else:
            error = "Invalid credentials. Please register first."

    return render_template("login.html", error=error)

@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        uid  = request.form.get("username", "").strip()
        name = request.form.get("full_name", "").strip()
        pw   = request.form.get("password", "").strip()
        role = request.form.get("role", "student")

        if not uid or not pw or not name:
            error = "Please fill in all fields."
        elif User.query.filter_by(username=uid).first():
            error = "Username/ID already exists."
        else:
            new_user = User(username=uid, password=pw, full_name=name, role=role)
            db.session.add(new_user)
            db.session.commit()
            
            flash("Registration successful! Please login.", "success")
            return redirect(url_for("login"))

    return render_template("register.html", error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ══════════════════════════════════════════════════════
#  PORTAL ROUTES
# ══════════════════════════════════════════════════════
@app.route("/")
@login_required
@student_required
def index():
    return render_template("index.html", student=get_current_user(), nav_links=build_nav("student", "Pre-Exam Check"), checklist=CHECKLIST_ITEMS, steps=STEPS, alerts=[], alert_count=0)

@app.route("/exam")
@login_required
@student_required
def exam():
    if not session.get("verified", False):
        return redirect(url_for("index"))
    return render_template("exam.html", student=get_current_user(), nav_links=build_nav("student", "Exam"), questions=get_questions())

@app.route("/dashboard")
@login_required
@admin_required
def dashboard():
    stats = {
        "students_count": User.query.filter_by(role='student').count(),
        "exams_count": ExamResult.query.count(),
        "alerts_count": AIAlertLog.query.count(),
        "avg_score": db.session.query(db.func.avg(ExamResult.score)).scalar() or 0
    }
    
    recent_alerts = AIAlertLog.query.order_by(AIAlertLog.timestamp.desc()).limit(5).all()
    formatted_recent = [
        {
            "id": a.id,
            "user": a.user.full_name,
            "type": a.alert_type,
            "severity": a.severity,
            "time": a.timestamp.strftime("%H:%M %p")
        } for a in recent_alerts
    ]
    
    return render_template("dashboard.html", student=get_current_user(), nav_links=build_nav("admin", "Dashboard"), stats=stats, alerts=formatted_recent)

@app.route("/camera")
@login_required
@admin_required
def camera():
    return render_template("camera.html", student=get_current_user(), nav_links=build_nav("admin", "Camera Feed"))

@app.route("/alerts")
@login_required
@admin_required
def alerts():
    all_alerts = AIAlertLog.query.order_by(AIAlertLog.timestamp.desc()).all()
    formatted_alerts = [
        {
            "id": a.id,
            "user": a.user.full_name,
            "type": a.alert_type,
            "message": a.message,
            "severity": a.severity,
            "time": a.timestamp.strftime("%H:%M:%S")
        } for a in all_alerts
    ]
    return render_template("alerts.html", student=get_current_user(), nav_links=build_nav("admin", "Alerts"), alerts=formatted_alerts)

@app.route("/reports")
@login_required
@admin_required
def reports():
    return render_template("reports.html", student=get_current_user(), nav_links=build_nav("admin", "Reports"))

@app.route("/settings")
@login_required
@admin_required
def settings():
    return render_template("settings.html", student=get_current_user(), nav_links=build_nav("admin", "Settings"))

@app.route("/help")
@login_required
@admin_required
def help_page():
    return render_template("help.html", student=get_current_user(), nav_links=build_nav("admin", "Help"))

@app.route("/api/verify_session", methods=["POST"])
@login_required
def verify_session():
    session["verified"] = True
    return jsonify({"status": "verified"})

@app.route("/api/record_detection", methods=["POST"])
@login_required
def record_detection():
    data = request.json
    det_type = data.get("type")
    status = data.get("status", "verified")
    
    user = User.query.filter_by(username=session["user_id"]).first()
    if user:
        record = DetectionRecord(
            user_id=user.id,
            detection_type=det_type,
            status=status
        )
        db.session.add(record)
        db.session.commit()
    return jsonify({"status": "recorded"})

@app.route("/api/log_alert", methods=["POST"])
@login_required
def log_alert():
    data = request.json
    alert_type = data.get("type")
    message = data.get("message")
    severity = data.get("severity", "medium")
    
    user = User.query.filter_by(username=session["user_id"]).first()
    if user:
        alert = AIAlertLog(
            user_id=user.id,
            alert_type=alert_type,
            message=message,
            severity=severity
        )
        db.session.add(alert)
        db.session.commit()
    return jsonify({"status": "logged"})

@app.route("/api/status")
def api_status():
    return jsonify({"face_detected": True, "system_status": "Secure"})

@app.route("/submit_exam", methods=["POST"])
@login_required
@student_required
def submit_exam():
    answers_payload = request.form.get("answers", "[]")
    try:
        answers_data = json.loads(answers_payload)
    except ValueError:
        answers_data = []

    questions = get_questions()
    total_questions = len(questions)
    correct_count = 0
    for idx, question in enumerate(questions):
        if idx < len(answers_data) and isinstance(answers_data[idx], int) and answers_data[idx] == question["answer"]:
            correct_count += 1

    score = round((correct_count / total_questions) * 100) if total_questions > 0 else 0
    passed = score >= 60

    # Save to database
    user = User.query.filter_by(username=session["user_id"]).first()
    if user:
        result = ExamResult(
            user_id=user.id,
            score=float(score),
            total_questions=total_questions,
            correct_count=correct_count,
            passed=passed,
            answers_json=answers_payload
        )
        db.session.add(result)
        db.session.commit()

    return render_template(
        "exam_result.html",
        student=get_current_user(),
        nav_links=build_nav("student", "Exam"),
        total=total_questions,
        correct=correct_count,
        score=score,
        passed=passed,
        results=[
            {
                "number": idx + 1,
                "question": q["text"],
                "selected": answers_data[idx] if idx < len(answers_data) else None,
                "correct": q["answer"],
                "options": q["options"],
            }
            for idx, q in enumerate(questions)
        ],
    )

if __name__ == "__main__":
    app.run(host="0.0.0.0", debug=True, port=5000)
