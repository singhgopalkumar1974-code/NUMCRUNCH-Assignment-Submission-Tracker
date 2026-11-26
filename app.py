from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory
import sqlite3
import os
from datetime import datetime
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = "assignment-tracker-demo-secret"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "database.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {"pdf", "doc", "docx", "ppt", "pptx", "txt", "zip", "jpg", "jpeg", "png"}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('student','instructor'))
    );

    CREATE TABLE IF NOT EXISTS courses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        code TEXT NOT NULL,
        instructor_id INTEGER
    );

    CREATE TABLE IF NOT EXISTS assignments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        course_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        description TEXT,
        due_date TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY(course_id) REFERENCES courses(id)
    );

    CREATE TABLE IF NOT EXISTS submissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        assignment_id INTEGER NOT NULL,
        student_id INTEGER NOT NULL,
        file_name TEXT,
        link TEXT,
        submitted_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Submitted',
        review_status TEXT NOT NULL DEFAULT 'Pending Review',
        marks INTEGER,
        feedback TEXT,
        FOREIGN KEY(assignment_id) REFERENCES assignments(id),
        FOREIGN KEY(student_id) REFERENCES users(id)
    );
    """)

    # Demo users
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        conn.execute("INSERT INTO users (name,email,password,role) VALUES (?,?,?,?)",
                     ("Krish Raj","student@demo.com","1234","student"))
        conn.execute("INSERT INTO users (name,email,password,role) VALUES (?,?,?,?)",
                     ("Dr. Sharma","instructor@demo.com","1234","instructor"))

    if conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 0:
        instructor_id = conn.execute("SELECT id FROM users WHERE role='instructor'").fetchone()["id"]
        conn.execute("INSERT INTO courses (name,code,instructor_id) VALUES (?,?,?)",
                     ("Python Programming","CSE101",instructor_id))
        conn.execute("INSERT INTO courses (name,code,instructor_id) VALUES (?,?,?)",
                     ("Web Development","CSE102",instructor_id))
        courses = conn.execute("SELECT id FROM courses ORDER BY id").fetchall()
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        conn.execute("INSERT INTO assignments (course_id,title,description,due_date,created_at) VALUES (?,?,?,?,?)",
                     (courses[0]["id"], "Python Functions Assignment",
                      "Create a Python program demonstrating functions, parameters and arguments.",
                      "2026-12-01 23:59", now))
        conn.execute("INSERT INTO assignments (course_id,title,description,due_date,created_at) VALUES (?,?,?,?,?)",
                     (courses[1]["id"], "Responsive Portfolio Page",
                      "Build a responsive personal portfolio using HTML, CSS and JavaScript.",
                      "2026-12-05 23:59", now))
        conn.execute("INSERT INTO assignments (course_id,title,description,due_date,created_at) VALUES (?,?,?,?,?)",
                     (courses[0]["id"], "Dictionary Practice",
                      "Write programs using Python dictionaries and demonstrate common operations.",
                      "2026-11-20 23:59", now))
    conn.commit()
    conn.close()

def logged_in():
    return "user_id" in session

def is_late(due_date, submitted_at=None):
    now = datetime.now()
    due = datetime.strptime(due_date, "%Y-%m-%d %H:%M")
    if submitted_at:
        submitted = datetime.strptime(submitted_at, "%Y-%m-%d %H:%M")
        return submitted > due
    return now > due

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route("/")
def index():
    if logged_in():
        return redirect(url_for("dashboard"))
    return render_template("login.html")

@app.route("/login", methods=["POST"])
def login():
    email = request.form.get("email","").strip()
    password = request.form.get("password","")
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE email=? AND password=?", (email,password)).fetchone()
    conn.close()
    if not user:
        flash("Invalid email or password.", "error")
        return redirect(url_for("index"))
    session["user_id"] = user["id"]
    session["name"] = user["name"]
    session["role"] = user["role"]
    return redirect(url_for("dashboard"))

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

@app.route("/dashboard")
def dashboard():
    if not logged_in():
        return redirect(url_for("index"))
    if session["role"] == "instructor":
        return redirect(url_for("instructor_dashboard"))

    conn = get_db()
    assignments = conn.execute("""
        SELECT a.*, c.name AS course_name, c.code,
               s.id AS submission_id, s.status, s.review_status, s.marks, s.feedback
        FROM assignments a
        JOIN courses c ON a.course_id=c.id
        LEFT JOIN submissions s ON s.assignment_id=a.id AND s.student_id=?
        ORDER BY a.due_date ASC
    """, (session["user_id"],)).fetchall()
    courses = conn.execute("SELECT * FROM courses ORDER BY name").fetchall()
    conn.close()

    total = len(assignments)
    submitted = sum(1 for a in assignments if a["submission_id"])
    late = sum(1 for a in assignments if a["submission_id"] and a["status"] == "Late")
    pending = total - submitted
    return render_template("student_dashboard.html", assignments=assignments, courses=courses,
                           total=total, submitted=submitted, late=late, pending=pending)

@app.route("/assignments")
def assignments():
    if not logged_in():
        return redirect(url_for("index"))
    conn = get_db()
    rows = conn.execute("""
        SELECT a.*, c.name AS course_name, c.code,
               s.id AS submission_id, s.status, s.review_status, s.marks
        FROM assignments a
        JOIN courses c ON a.course_id=c.id
        LEFT JOIN submissions s ON s.assignment_id=a.id AND s.student_id=?
        ORDER BY a.due_date ASC
    """, (session["user_id"],)).fetchall()
    conn.close()
    return render_template("assignments.html", assignments=rows)

@app.route("/submit/<int:assignment_id>", methods=["GET","POST"])
def submit_assignment(assignment_id):
    if not logged_in() or session["role"] != "student":
        return redirect(url_for("index"))
    conn = get_db()
    assignment = conn.execute("""
        SELECT a.*, c.name AS course_name, c.code
        FROM assignments a JOIN courses c ON a.course_id=c.id
        WHERE a.id=?
    """, (assignment_id,)).fetchone()

    if not assignment:
        conn.close()
        flash("Assignment not found.", "error")
        return redirect(url_for("assignments"))

    existing = conn.execute(
        "SELECT * FROM submissions WHERE assignment_id=? AND student_id=?",
        (assignment_id, session["user_id"])
    ).fetchone()

    if request.method == "POST":
        file = request.files.get("file")
        link = request.form.get("link","").strip()

        if not file and not link:
            flash("Please upload a file or provide a submission link.", "error")
            conn.close()
            return redirect(url_for("submit_assignment", assignment_id=assignment_id))

        file_name = existing["file_name"] if existing else None
        if file and file.filename:
            if not allowed_file(file.filename):
                flash("Unsupported file type.", "error")
                conn.close()
                return redirect(url_for("submit_assignment", assignment_id=assignment_id))
            safe = secure_filename(file.filename)
            unique_name = f"{session['user_id']}_{assignment_id}_{safe}"
            file.save(os.path.join(UPLOAD_FOLDER, unique_name))
            file_name = unique_name

        submitted_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        status = "Late" if is_late(assignment["due_date"], submitted_at) else "Submitted"

        if existing:
            conn.execute("""
                UPDATE submissions
                SET file_name=?, link=?, submitted_at=?, status=?, review_status='Pending Review'
                WHERE id=?
            """, (file_name, link, submitted_at, status, existing["id"]))
        else:
            conn.execute("""
                INSERT INTO submissions
                (assignment_id,student_id,file_name,link,submitted_at,status)
                VALUES (?,?,?,?,?,?)
            """, (assignment_id, session["user_id"], file_name, link, submitted_at, status))
        conn.commit()
        conn.close()
        flash("Assignment submitted successfully.", "success")
        return redirect(url_for("dashboard"))

    conn.close()
    return render_template("submit.html", assignment=assignment, existing=existing)

@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    if not logged_in():
        return redirect(url_for("index"))
    return send_from_directory(UPLOAD_FOLDER, filename, as_attachment=True)

@app.route("/instructor")
def instructor_dashboard():
    if not logged_in() or session["role"] != "instructor":
        return redirect(url_for("index"))
    conn = get_db()
    assignments = conn.execute("""
        SELECT a.*, c.name AS course_name,
               COUNT(s.id) AS submission_count
        FROM assignments a
        JOIN courses c ON a.course_id=c.id
        LEFT JOIN submissions s ON s.assignment_id=a.id
        GROUP BY a.id
        ORDER BY a.due_date ASC
    """).fetchall()
    submissions = conn.execute("""
        SELECT s.*, a.title, a.due_date, u.name AS student_name, c.code
        FROM submissions s
        JOIN assignments a ON s.assignment_id=a.id
        JOIN users u ON s.student_id=u.id
        JOIN courses c ON a.course_id=c.id
        ORDER BY s.submitted_at DESC
    """).fetchall()
    courses = conn.execute("SELECT * FROM courses ORDER BY name").fetchall()
    conn.close()
    return render_template("instructor_dashboard.html", assignments=assignments,
                           submissions=submissions, courses=courses)

@app.route("/create-assignment", methods=["POST"])
def create_assignment():
    if not logged_in() or session["role"] != "instructor":
        return redirect(url_for("index"))
    course_id = request.form.get("course_id")
    title = request.form.get("title","").strip()
    description = request.form.get("description","").strip()
    due_date = request.form.get("due_date","").strip().replace("T"," ")
    if not all([course_id,title,due_date]):
        flash("Please fill all required fields.", "error")
        return redirect(url_for("instructor_dashboard"))
    conn = get_db()
    conn.execute("""
        INSERT INTO assignments (course_id,title,description,due_date,created_at)
        VALUES (?,?,?,?,?)
    """, (course_id,title,description,due_date,datetime.now().strftime("%Y-%m-%d %H:%M")))
    conn.commit()
    conn.close()
    flash("New assignment created.", "success")
    return redirect(url_for("instructor_dashboard"))

@app.route("/review/<int:submission_id>", methods=["GET","POST"])
def review_submission(submission_id):
    if not logged_in() or session["role"] != "instructor":
        return redirect(url_for("index"))
    conn = get_db()
    submission = conn.execute("""
        SELECT s.*, a.title, a.due_date, u.name AS student_name, u.email, c.code
        FROM submissions s
        JOIN assignments a ON s.assignment_id=a.id
        JOIN users u ON s.student_id=u.id
        JOIN courses c ON a.course_id=c.id
        WHERE s.id=?
    """, (submission_id,)).fetchone()
    if not submission:
        conn.close()
        flash("Submission not found.", "error")
        return redirect(url_for("instructor_dashboard"))

    if request.method == "POST":
        marks = request.form.get("marks") or None
        feedback = request.form.get("feedback","").strip()
        conn.execute("""
            UPDATE submissions SET marks=?, feedback=?, review_status='Reviewed'
            WHERE id=?
        """, (marks, feedback, submission_id))
        conn.commit()
        conn.close()
        flash("Review saved successfully.", "success")
        return redirect(url_for("instructor_dashboard"))

    conn.close()
    return render_template("review.html", submission=submission)

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
