from flask import Flask, render_template, request, redirect, session
import sqlite3
import os
from werkzeug.utils import secure_filename
from flask import send_from_directory

app = Flask(__name__)
app.secret_key = "peermark_secret"
UPLOAD_FOLDER = "uploads"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

def get_db():
    conn = sqlite3.connect("peermark.db")
    conn.row_factory = sqlite3.Row
    return conn

def login_required(role=None):
    def decorator(f):
        from functools import wraps
        @wraps(f)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return redirect("/login")
            if role and session["user_role"] != role:
                return redirect("/dashboard")
            return f(*args, **kwargs)
        return wrapper
    return decorator

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL
        )
    ''')

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        filename TEXT NOT NULL,
        student_id INTEGER NOT NULL,
        assigned_faculty_id INTEGER,
        status TEXT DEFAULT 'submitted',
        faculty_feedback TEXT,
        faculty_decision TEXT,
        hod_approval TEXT,
        revision_notes TEXT,
        submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS peer_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL,
            reviewer_id INTEGER NOT NULL,
            clarity INTEGER,
            completeness INTEGER,
            relevance INTEGER,
            comments TEXT,
            reviewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    conn.commit()
    conn.close()

@app.route("/")
def home():
    return redirect("/login")

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]
        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE email=? AND password=?",
            (email, password)
        ).fetchone()
        conn.close()
        if user:
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session["user_role"] = user["role"]
            return redirect("/dashboard")
        else:
            error = "Invalid email or password"
    return render_template("login.html", error=error)

@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        password = request.form["password"]
        role = request.form["role"]
        try:
            conn = get_db()
            conn.execute(
                "INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)",
                (name, email, password, role)
            )
            conn.commit()
            conn.close()
            return redirect("/login")
        except:
            error = "Email already exists"
    return render_template("register.html", error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect("/login")
    return render_template("dashboard.html")



ALLOWED_EXTENSIONS = {"pdf", "doc", "docx"}

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route("/submit", methods=["GET", "POST"])
def submit():
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "student":
        return redirect("/dashboard")

    success = None
    error = None

    # Get all faculty for dropdown
    conn = get_db()
    faculties = conn.execute(
        "SELECT id, name, email FROM users WHERE role='faculty'"
    ).fetchall()
    conn.close()

    if request.method == "POST":
        title = request.form["title"]
        file = request.files["file"]
        faculty_id = request.form["faculty_id"]

        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            file.save(filepath)

            conn = get_db()
            conn.execute(
                "INSERT INTO reports (title, filename, student_id, assigned_faculty_id) VALUES (?, ?, ?, ?)",
                (title, filename, session["user_id"], faculty_id)
            )

            # Auto assign to 2 peer reviewers randomly
            reviewers = conn.execute(
                "SELECT id FROM users WHERE role='peer_reviewer' AND id != ? ORDER BY RANDOM() LIMIT 2",
                (session["user_id"],)
            ).fetchall()

            report_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

            for reviewer in reviewers:
                conn.execute(
                    "INSERT INTO peer_reviews (report_id, reviewer_id) VALUES (?, ?)",
                    (report_id, reviewer["id"])
                )
            conn.commit()
            conn.close()
            success = "Report submitted successfully!"
        else:
            error = "Only PDF, DOC, DOCX files are allowed"

    return render_template("submit.html", success=success, error=error, faculties=faculties)

@app.route("/my_reports")
def my_reports():
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()
    reports = conn.execute('''
        SELECT r.*, u.name as faculty_name, u.email as faculty_email
        FROM reports r
        LEFT JOIN users u ON r.assigned_faculty_id = u.id
        WHERE r.student_id=?
        ORDER BY r.submitted_at DESC
    ''', (session["user_id"],)).fetchall()
    conn.close()
    return render_template("my_reports.html", reports=reports)

@app.route("/peer_review")
def peer_review():
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "peer_reviewer":
        return redirect("/dashboard")

    conn = get_db()
    assigned = conn.execute('''
        SELECT pr.id as review_id, r.title, r.filename, r.submitted_at,
               pr.clarity, pr.completeness, pr.relevance, pr.comments
        FROM peer_reviews pr
        JOIN reports r ON pr.report_id = r.id
        WHERE pr.reviewer_id = ?
    ''', (session["user_id"],)).fetchall()
    conn.close()

    return render_template("peer_review.html", assigned=assigned)


@app.route("/submit_peer_review/<int:review_id>", methods=["GET", "POST"])
def submit_peer_review(review_id):
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "peer_reviewer":
        return redirect("/dashboard")

    conn = get_db()

    review = conn.execute(
        "SELECT * FROM peer_reviews WHERE id=? AND reviewer_id=?",
        (review_id, session["user_id"])
    ).fetchone()

    if not review:
        conn.close()
        return redirect("/peer_review")

    report = conn.execute(
        "SELECT * FROM reports WHERE id=?",
        (review["report_id"],)
    ).fetchone()

    success = None

    if request.method == "POST":
        clarity = request.form["clarity"]
        completeness = request.form["completeness"]
        relevance = request.form["relevance"]
        comments = request.form["comments"]

        conn.execute('''
            UPDATE peer_reviews
            SET clarity=?, completeness=?, relevance=?, comments=?
            WHERE id=?
        ''', (clarity, completeness, relevance, comments, review_id))

        # Check if both peer reviews are done for this report
        total = conn.execute(
            "SELECT COUNT(*) as cnt FROM peer_reviews WHERE report_id=?",
            (review["report_id"],)
        ).fetchone()["cnt"]

        done = conn.execute(
            "SELECT COUNT(*) as cnt FROM peer_reviews WHERE report_id=? AND clarity IS NOT NULL",
            (review["report_id"],)
        ).fetchone()["cnt"]

        # If both peers reviewed, check average score
        if done >= total:
            avg = conn.execute('''
                SELECT AVG(clarity + completeness + relevance) as avg_score
                FROM peer_reviews WHERE report_id=?
            ''', (review["report_id"],)).fetchone()["avg_score"]

            # If average total score below 6 out of 15, send for revision
            if avg and avg < 6:
                conn.execute(
                    "UPDATE reports SET status='revision' WHERE id=?",
                    (review["report_id"],)
                )
            else:
                conn.execute(
                    "UPDATE reports SET status='peer_reviewed' WHERE id=?",
                    (review["report_id"],)
                )

        conn.commit()
        conn.close()
        success = "Review submitted successfully!"
        return render_template("peer_review_form.html",
                               review=review, report=report, success=success)

    conn.close()
    return render_template("peer_review_form.html",
                           review=review, report=report, success=success)



@app.route("/download/<filename>")
def download_file(filename):
    if "user_id" not in session:
        return redirect("/login")
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename, as_attachment=True)

@app.route("/faculty_review")
def faculty_review():
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "faculty":
        return redirect("/dashboard")

    conn = get_db()
    reports = conn.execute('''
        SELECT r.*, u.name as student_name,
               AVG(pr.clarity) as avg_clarity,
               AVG(pr.completeness) as avg_completeness,
               AVG(pr.relevance) as avg_relevance,
               COUNT(pr.id) as total_reviews
        FROM reports r
        JOIN users u ON r.student_id = u.id
        LEFT JOIN peer_reviews pr ON r.id = pr.report_id
        WHERE r.assigned_faculty_id = ?
        AND r.status IN ('peer_reviewed', 'faculty_reviewed', 'revision', 'approved', 'rejected')
        GROUP BY r.id
        ORDER BY r.submitted_at DESC
    ''', (session["user_id"],)).fetchall()
    conn.close()

    return render_template("faculty_review.html", reports=reports)


@app.route("/faculty_feedback/<int:report_id>", methods=["GET", "POST"])
def faculty_feedback(report_id):
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "faculty":
        return redirect("/dashboard")

    conn = get_db()

    report = conn.execute('''
        SELECT r.*, u.name as student_name
        FROM reports r
        JOIN users u ON r.student_id = u.id
        WHERE r.id=?
    ''', (report_id,)).fetchone()

    peer_reviews = conn.execute('''
        SELECT pr.*
        FROM peer_reviews pr
        WHERE pr.report_id=? AND pr.clarity IS NOT NULL
    ''', (report_id,)).fetchall()

    avg_scores = conn.execute('''
        SELECT AVG(clarity) as avg_clarity,
               AVG(completeness) as avg_completeness,
               AVG(relevance) as avg_relevance,
               AVG(clarity + completeness + relevance) as avg_total
        FROM peer_reviews
        WHERE report_id=? AND clarity IS NOT NULL
    ''', (report_id,)).fetchone()

    if request.method == "POST":
        feedback = request.form["feedback"]
        decision = request.form["decision"]

        if decision == "approve":
            new_status = "faculty_reviewed"
        elif decision == "revision":
            new_status = "revision"
        elif decision == "rejected":
            new_status = "rejected"

        conn.execute('''
            UPDATE reports
            SET faculty_feedback=?, faculty_decision=?, status=?
            WHERE id=?
        ''', (feedback, decision, new_status, report_id))
        conn.commit()
        conn.close()
        return redirect("/faculty_review")

    conn.close()
    return render_template("faculty_feedback.html",
                           report=report,
                           peer_reviews=peer_reviews,
                           avg_scores=avg_scores)

@app.route("/resubmit/<int:report_id>", methods=["GET", "POST"])
def resubmit(report_id):
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "student":
        return redirect("/dashboard")

    conn = get_db()
    report = conn.execute(
        "SELECT * FROM reports WHERE id=? AND student_id=? AND status='revision'",
        (report_id, session["user_id"])
    ).fetchone()

    if not report:
        conn.close()
        return redirect("/my_reports")

    error = None

    if request.method == "POST":
        revision_notes = request.form["revision_notes"]
        file = request.files["file"]

        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            file.save(filepath)

            # Status goes directly to peer_reviewed — skips peer review
            conn.execute('''
                UPDATE reports
                SET filename=?, revision_notes=?, status='peer_reviewed',
                    faculty_feedback=NULL, faculty_decision=NULL
                WHERE id=?
            ''', (filename, revision_notes, report_id))

            conn.commit()
            conn.close()
            return redirect("/my_reports")
        else:
            error = "Only PDF, DOC, DOCX files are allowed"

    conn.close()
    return render_template("resubmit.html", report=report, error=error)

@app.route("/hod_approval")
def hod_approval():
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "hod":
        return redirect("/dashboard")

    conn = get_db()
    reports = conn.execute('''
        SELECT r.*, u.name as student_name, u.email as student_email,
               f.name as faculty_name,
               AVG(pr.clarity) as avg_clarity,
               AVG(pr.completeness) as avg_completeness,
               AVG(pr.relevance) as avg_relevance,
               AVG(pr.clarity + pr.completeness + pr.relevance) as avg_total
        FROM reports r
        JOIN users u ON r.student_id = u.id
        LEFT JOIN users f ON r.assigned_faculty_id = f.id
        LEFT JOIN peer_reviews pr ON r.id = pr.report_id
        WHERE r.status IN ('faculty_reviewed', 'approved', 'hod_rejected')
        GROUP BY r.id
        ORDER BY r.submitted_at DESC
    ''').fetchall()
    conn.close()

    return render_template("hod_approval.html", reports=reports)


@app.route("/hod_decision/<int:report_id>", methods=["GET", "POST"])
def hod_decision(report_id):
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "hod":
        return redirect("/dashboard")

    conn = get_db()

    report = conn.execute('''
        SELECT r.*, u.name as student_name, u.email as student_email,
               f.name as faculty_name, f.email as faculty_email
        FROM reports r
        JOIN users u ON r.student_id = u.id
        LEFT JOIN users f ON r.assigned_faculty_id = f.id
        WHERE r.id=?
    ''', (report_id,)).fetchone()

    peer_reviews = conn.execute('''
        SELECT pr.*
        FROM peer_reviews pr
        WHERE pr.report_id=? AND pr.clarity IS NOT NULL
    ''', (report_id,)).fetchall()

    avg_scores = conn.execute('''
        SELECT AVG(clarity) as avg_clarity,
               AVG(completeness) as avg_completeness,
               AVG(relevance) as avg_relevance,
               AVG(clarity + completeness + relevance) as avg_total
        FROM peer_reviews
        WHERE report_id=? AND clarity IS NOT NULL
    ''', (report_id,)).fetchone()

    if request.method == "POST":
        decision = request.form["decision"]
        hod_comment = request.form["hod_comment"]

        if decision == "approved":
            new_status = "approved"
        elif decision == "hod_rejected":
            new_status = "hod_rejected"

        conn.execute('''
            UPDATE reports
            SET status=?, hod_approval=?
            WHERE id=?
        ''', (new_status, hod_comment, report_id))
        conn.commit()
        conn.close()
        return redirect("/hod_approval")

    conn.close()
    return render_template("hod_decision.html",
                           report=report,
                           peer_reviews=peer_reviews,
                           avg_scores=avg_scores)

@app.route("/admin_users")
def admin_users():
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "admin":
        return redirect("/dashboard")

    conn = get_db()
    users = conn.execute(
        "SELECT * FROM users ORDER BY role, name"
    ).fetchall()
    conn.close()

    return render_template("admin_users.html", users=users)


@app.route("/admin_delete_user/<int:user_id>")
def admin_delete_user(user_id):
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "admin":
        return redirect("/dashboard")

    conn = get_db()
    conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.commit()
    conn.close()
    return redirect("/admin_users")


@app.route("/admin_reports")
def admin_reports():
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "admin":
        return redirect("/dashboard")

    conn = get_db()
    reports = conn.execute('''
        SELECT r.*, u.name as student_name,
               f.name as faculty_name,
               AVG(pr.clarity + pr.completeness + pr.relevance) as avg_total
        FROM reports r
        JOIN users u ON r.student_id = u.id
        LEFT JOIN users f ON r.assigned_faculty_id = f.id
        LEFT JOIN peer_reviews pr ON r.id = pr.report_id
        GROUP BY r.id
        ORDER BY r.submitted_at DESC
    ''').fetchall()

    # Count summaries
    total = len(reports)
    approved = sum(1 for r in reports if r["status"] == "approved")
    pending = sum(1 for r in reports if r["status"] in ("submitted", "peer_reviewed"))
    revision = sum(1 for r in reports if r["status"] == "revision")
    rejected = sum(1 for r in reports if r["status"] in ("rejected", "hod_rejected"))

    conn.close()

    return render_template("admin_reports.html",
                           reports=reports,
                           total=total,
                           approved=approved,
                           pending=pending,
                           revision=revision,
                           rejected=rejected)


@app.route("/admin_delete_report/<int:report_id>")
def admin_delete_report(report_id):
    if "user_id" not in session:
        return redirect("/login")
    if session["user_role"] != "admin":
        return redirect("/dashboard")

    conn = get_db()
    conn.execute("DELETE FROM peer_reviews WHERE report_id=?", (report_id,))
    conn.execute("DELETE FROM reports WHERE id=?", (report_id,))
    conn.commit()
    conn.close()
    return redirect("/admin_reports")

if __name__ == "__main__":
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    init_db()
    print("----------------------------------")
    print("  PeerMark LMS is running!")
    print("  Open: http://127.0.0.1:5000")
    print("----------------------------------")
    app.run(debug=False)