from flask import Flask, flash, send_from_directory, render_template, abort, g, redirect, request, url_for
from jinja2 import select_autoescape
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import sqlite3
import secrets
from functools import wraps
from threading import RLock
from time import time
from werkzeug.security import check_password_hash
import os


app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024

COOKIE_NAME = "session_id"
SESSION_TTL = 30 * 60
sessions = {}
sessions_lock = RLock()
app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("SESSION_COOKIE_SECURE", "0").lower().strip() in {"1", "true", "yes"}
)
def create_session(user_id=None):
    sid = secrets.token_urlsafe(32)
    state = {
        "user_id": user_id,
        "csrf_token": secrets.token_urlsafe(32),
        "expires_at": time() + SESSION_TTL,
    }
    with sessions_lock:
        sessions[sid] = state
    return sid, state.copy()

def remove_session(sid):
    with sessions_lock:
        sessions.pop(sid, None)

def set_session_cookie(response, sid):
    response.set_cookie(
        COOKIE_NAME, sid, max_age=SESSION_TTL,
        httponly=True, secure=app.config["SESSION_COOKIE_SECURE"],
        samesite="Lax", path="/",
    )

@app.before_request
def load_current_user():
    if request.path == "/health":
        return
    g.sid = request.cookies.get(COOKIE_NAME)
    g.auth_session = None
    g.user = None
    now = time()
    with sessions_lock:
        expired = [sid for sid, state in sessions.items()
            if state["expires_at"] <= now]

        for sid in expired:
            sessions.pop(sid, None)
        state = sessions.get(g.sid)
        if state is not None:
            g.auth_session = state.copy()
    if g.auth_session and g.auth_session["user_id"] is not None:
        g.user = get_db().execute(
            "SELECT id, username FROM users WHERE id = ?",
            (g.auth_session["user_id"],),
        ).fetchone()
        if g.user is None:
            remove_session(g.sid)
            g.auth_session = None

@app.get("/health")
def health():
    return {"status": "ok"}, 200

@app.context_processor
def session_template_data():
    return {
        "csrf_token": (g.auth_session["csrf_token"]
            if g.auth_session else "")
    }

@app.after_request
def prevent_sensitive_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response

def require_csrf():
    token = request.form.get("csrf_token", "")
    if (not g.auth_session or not token or not token.isascii()
            or not secrets.compare_digest(
                token, g.auth_session["csrf_token"])):
        abort(403)

@app.route("/")
def index():
    return render_template("navigation.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        new_sid = None
        if g.auth_session is None:
            new_sid, g.auth_session = create_session()
        response = app.make_response(render_template("login.html", error=None))
        if new_sid:
            set_session_cookie(response, new_sid)
        return response

    require_csrf()
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    user = get_db().execute(
        "SELECT id, username, password_hash FROM users WHERE username = ?",
        (username,),
    ).fetchone()
    if (not username or not password or user is None
         or not check_password_hash(user["password_hash"], password)):
        return render_template(
            "login.html", error="Неправильний логін або пароль"
        ), 401

    remove_session(g.sid)
    sid, _ = create_session(user["id"])
    response = redirect(url_for("index"), code=303)
    set_session_cookie(response, sid)
    return response

LABELS = {
'name': 'Ім’я',
'email': 'Електронна адреса',
'quantity': 'Кількість учасників',
'topic': 'Тема участі',
}

LIMITS = {'name': 80, 'email': 254, 'quantity': 3, 'topic': 200}

storage_dir = Path(os.environ.get("DATA_DIR", "instance")).resolve()
storage_dir.mkdir(parents=True, exist_ok=True)
app.config["DATABASE"] = str(storage_dir / "app.sqlite3")
app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login"), code=303)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            require_csrf()
        return view(*args, **kwargs)
    return wrapped

@app.post("/logout")
@login_required
def logout():
    remove_session(g.sid)
    response = redirect(url_for("index"), code=303)
    response.delete_cookie(
        COOKIE_NAME, path="/", httponly=True,
        secure=app.config["SESSION_COOKIE_SECURE"], samesite="Lax",
    )
    return response

def validate(values):
    errors = {}
    for field in LABELS:
        value = values[field]
        if not value:
            errors[field] = 'Поле є обов’язковим.'
        elif len(value) > LIMITS[field]:
            errors[field] = f'Дозволено не більше {LIMITS[field]} символів.'
        elif any(char in value for char in '\r\n'):
            errors[field] = 'Введіть значення одним рядком.'

    if 'email' not in errors:
        if re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', values['email']) is None:
            errors['email'] = 'Перевірте формат електронної адреси.'

    if 'quantity' not in errors:
        number = values['quantity']
        if re.fullmatch(r'[0-9]+', number) is None:
            errors['quantity'] = 'Використовуйте лише цифри від 0 до 9.'
        elif not 1 <= int(number) <= 100:
            errors['quantity'] = 'Допустимий діапазон: від 1 до 100.'
    return errors

@app.route('/form', methods=['GET', 'POST'])
def form():
    values = {field: '' for field in LABELS}
    errors = {}

    if request.method == 'POST':
        values = {
            field: request.form.get(field, '').strip()
            for field in LABELS
        }
        errors = validate(values)
        if not errors:
            try:
                filename = save_submission(values)
            except OSError:
                app.logger.exception('Не вдалося зберегти відправлення')
                errors['_storage'] = 'Не вдалося зберегти дані. Спробуйте пізніше.'
                return render_template('form.html', values=values, errors=errors, labels=LABELS), 500
            return redirect(url_for('result', filename=filename, **values), code=303)
    status = 422 if errors else 200
    return render_template('form.html', values=values, errors=errors, labels=LABELS), status

SUBMISSIONS = storage_dir / 'submissions'

def save_submission(values):
    SUBMISSIONS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%d_%H-%M-%S_%f')
    filename = f'submission_{stamp}_{uuid4().hex}.txt'
    with (SUBMISSIONS / filename).open('x', encoding='utf-8') as output:
        for field, label in LABELS.items():
            output.write(f'{label}: {values[field]}\n')
    return filename

@app.get('/result')
def result():
    values = {field: request.args.get(field, '') for field in LABELS}
    filename = request.args.get('filename', '')
    return render_template('result.html', values=values, filename=filename, labels=LABELS)

@app.route("/info")
def info():
    return "Це інформаційний маршрут Flask.\n/ - головна сторінка\n/info - інформаційна сторінка, Ви зараз тут\n/hello/<name> - привітання за введеним вменем", 200, {
    "Content-Type": "text/plain; charset=utf-8"
    }

app.jinja_env.autoescape = select_autoescape (["html", "htm", "xml", "j2"])
@app.route("/hello/<name>")
def hello(name):
    return render_template("hello.html.j2", name=name)

@app.route("/templates/<path:filename>")
def templates(filename):
    if not filename.endswith(".css"): 
        abort(404)
    else:
        return send_from_directory("templates", filename)

def get_db():
    if 'db' not in g:
        db = sqlite3.connect(app.config["DATABASE"])        
        try:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys = ON')
        except Exception:
            db.close()
            raise
        g.db = db
    return g.db

@app.teardown_appcontext
def close_db(error=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()

@app.get('/records')
def show_records():
    db = get_db()
    rows = db.execute('''
        SELECT
            p.id,
            s.name AS student_name,
            c.title AS course_title,
            p.value
        FROM points AS p
        LEFT JOIN student AS s ON s.id = p.id_student
        LEFT JOIN course AS c ON c.id = p.id_course
        ORDER BY p.id DESC
    ''').fetchall()
    return render_template('records.html', rows=rows)

@app.get("/records/students")
def students_menu():
    db = get_db()
    students = db.execute(
        "SELECT id, name FROM student ORDER BY name"
    ).fetchall()
    return render_template("students.html", students=students)
@app.get("/records/students/<int:student_id>")
def student_points(student_id):
    db = get_db()
    student = db.execute(
        "SELECT id, name FROM student WHERE id = ?",
        (student_id,)
    ).fetchone()
    if student is None:
        abort(404)
    grades = db.execute(
        """
        SELECT
            c.title AS course_title,
            c.semester,
            p.value
        FROM points AS p
        JOIN course AS c ON c.id = p.id_course
        WHERE p.id_student = ?
        ORDER BY c.semester, c.title
        """,
        (student_id,)
    ).fetchall()
    return render_template("student_grades.html", student=student, grades=grades)

@app.get("/records/subjects")
def subjects_menu():
    db = get_db()
    subjects = db.execute(
        "SELECT id, title FROM course ORDER BY title"
    ).fetchall()
    return render_template("subjects.html", subjects=subjects)

@app.get("/records/subjects/<int:course_id>/rating")
def subject_rating(course_id):
    db = get_db()
    subject = db.execute(
        "SELECT id, title, semester FROM course WHERE id = ?",
        (course_id,)
    ).fetchone()
    if subject is None:
        abort(404)
    rating = db.execute(
        """
        SELECT
            s.id AS student_id,
            s.name AS student_name,
            p.value
        FROM points AS p
        JOIN student AS s ON s.id = p.id_student
        WHERE p.id_course = ?
        ORDER BY
            p.value IS NULL ASC,
            p.value DESC,
            s.name ASC
        """,
        (course_id,)
    ).fetchall()
    return render_template("subjects_rating.html", subject=subject, rating=rating)

@app.route("/records/add", methods=["GET", "POST"])
@login_required
def add_points():
    db = get_db()
    if request.method == "POST":
        raw_student_id = request.form.get("student_id", "").strip()
        raw_course_id = request.form.get("course_id", "").strip()
        raw_value = request.form.get("value", "").strip()
        try:
            student_id = int(raw_student_id)
            course_id = int(raw_course_id)
            value = float(raw_value) if raw_value != "" else None
        except ValueError:
            flash("Некоректні дані: перевірте вибір студента, курсу та значення оцінки.")
            return redirect(url_for("add_points"))
        if value is not None and value < 0:
            flash("Оцінка не може бути від'ємною.")
            return redirect(url_for("add_points"))
        student_exists = db.execute(
            "SELECT 1 FROM student WHERE id = ?", (student_id,)
        ).fetchone()
        course_exists = db.execute(
            "SELECT 1 FROM course WHERE id = ?", (course_id,)
        ).fetchone()
        if student_exists is None or course_exists is None:
            flash("Обраного студента або дисципліну не знайдено в базі.")
            return redirect(url_for("add_points"))
        existing = db.execute(
            "SELECT id FROM points WHERE id_student = ? AND id_course = ?",
            (student_id, course_id),
        ).fetchone()
        if existing:
            db.execute(
                "UPDATE points SET value = ? WHERE id = ?",
                (value, existing["id"]),
            )
        else:
            db.execute(
                "INSERT INTO points (id_student, id_course, value) VALUES (?, ?, ?)",
                (student_id, course_id, value),
            )
        db.commit()
        flash("Оцінку успішно збережено.")
        return redirect(url_for("subject_rating", course_id=course_id))
    students = db.execute(
        "SELECT id, name FROM student ORDER BY name"
    ).fetchall()
    courses = db.execute(
        "SELECT id, title, semester FROM course ORDER BY semester, title"
    ).fetchall()
    return render_template("add_points.html", students=students, courses=courses)

@app.get("/records/subjects/average")
def subjects_average():
    db = get_db()
    averages = db.execute(
        """
        SELECT
            c.id AS course_id,
            c.title AS course_title,
            c.semester,
            ROUND(AVG(p.value), 2) AS avg_value,
            COUNT(p.value) AS graded_count
        FROM course AS c
        LEFT JOIN points AS p ON p.id_course = c.id
        GROUP BY c.id, c.title, c.semester
        ORDER BY c.semester, c.title
        """
    ).fetchall()
    return render_template("subjects_average.html", averages=averages)

@app.get("/records/subjects/ects")
def subjects_ects():
    db = get_db()
    rows = db.execute(
        """
        SELECT
            c.id AS course_id,
            c.title AS course_title,
            c.semester,
            SUM(CASE WHEN p.value >= 90 THEN 1 ELSE 0 END) AS ects_a,
            SUM(CASE WHEN p.value >= 82 AND p.value < 90 THEN 1 ELSE 0 END) AS ects_b,
            SUM(CASE WHEN p.value >= 75 AND p.value < 82 THEN 1 ELSE 0 END) AS ects_c,
            SUM(CASE WHEN p.value >= 64 AND p.value < 75 THEN 1 ELSE 0 END) AS ects_d,
            SUM(CASE WHEN p.value >= 60 AND p.value < 64 THEN 1 ELSE 0 END) AS ects_e,
            SUM(CASE WHEN p.value >= 35 AND p.value < 60 THEN 1 ELSE 0 END) AS ects_fx,
            SUM(CASE WHEN p.value IS NOT NULL AND p.value < 35 THEN 1 ELSE 0 END) AS ects_f,
            COUNT(p.value) AS graded_count
        FROM course AS c
        LEFT JOIN points AS p ON p.id_course = c.id
        GROUP BY c.id, c.title, c.semester
        ORDER BY c.semester, c.title
        """
    ).fetchall()
    return render_template("subjects_ects.html", rows=rows)

@app.get("/records/students/ects-by-semester")
def students_ects_by_semester():
    db = get_db()
    rows = db.execute(
        """
        SELECT
            s.id AS student_id,
            s.name AS student_name,
            c.semester,
            SUM(CASE WHEN p.value >= 90 THEN 1 ELSE 0 END) AS ects_a,
            SUM(CASE WHEN p.value >= 82 AND p.value < 90 THEN 1 ELSE 0 END) AS ects_b,
            SUM(CASE WHEN p.value >= 75 AND p.value < 82 THEN 1 ELSE 0 END) AS ects_c,
            SUM(CASE WHEN p.value >= 64 AND p.value < 75 THEN 1 ELSE 0 END) AS ects_d,
            SUM(CASE WHEN p.value >= 60 AND p.value < 64 THEN 1 ELSE 0 END) AS ects_e,
            SUM(CASE WHEN p.value >= 35 AND p.value < 60 THEN 1 ELSE 0 END) AS ects_fx,
            SUM(CASE WHEN p.value IS NOT NULL AND p.value < 35 THEN 1 ELSE 0 END) AS ects_f,
            COUNT(p.value) AS graded_count
        FROM points AS p
        JOIN student AS s ON s.id = p.id_student
        JOIN course AS c ON c.id = p.id_course
        GROUP BY s.id, s.name, c.semester
        ORDER BY s.name ASC, c.semester ASC
        """
    ).fetchall()
    return render_template("students_ects_semester.html", rows=rows)

@app.route("/records/edit", methods=["GET", "POST"])
@login_required
def records_edit():
    db = get_db()
    students = db.execute(
        "SELECT id, name FROM student ORDER BY name ASC"
    ).fetchall()
    courses = db.execute(
        "SELECT id, title, semester FROM course ORDER BY semester ASC, title ASC"
    ).fetchall()
    raw_student_id = (
        request.form.get("student_id")
        if request.method == "POST"
        else request.args.get("student_id")
    )
    student_id = None
    if raw_student_id and raw_student_id.strip().isdigit():
        student_id = int(raw_student_id.strip())
    elif students:
        student_id = students[0]["id"]
    student = None
    if student_id is not None:
        student = db.execute(
            "SELECT id, name FROM student WHERE id = ?",
            (student_id,),
        ).fetchone()
    if student is None and students:
        student = students[0]
        student_id = student["id"]
    if request.method == "POST":
        action = request.form.get("action", "").strip()
        if action == "delete_point":
            raw_point_id = request.form.get("point_id", "").strip()
            try:
                point_id = int(raw_point_id)
            except ValueError:
                flash("Некоректний ID оцінки для видалення.")
                return redirect(url_for("records_edit", student_id=student_id))
            point = db.execute(
                "SELECT id FROM points WHERE id = ? AND id_student = ?",
                (point_id, student_id),
            ).fetchone()
            if point is None:
                flash("Оцінку не знайдено.")
                return redirect(url_for("records_edit", student_id=student_id))
            db.execute(
                "DELETE FROM points WHERE id = ? AND id_student = ?",
                (point_id, student_id),
            )
            db.commit()
            flash("Оцінку видалено.")
            return redirect(url_for("records_edit", student_id=student_id), code=303)
        if action == "update_point":
            raw_point_id = request.form.get("point_id", "").strip()
            raw_course_id = request.form.get("course_id", "").strip()
            raw_value = request.form.get("value", "").strip()
            try:
                point_id = int(raw_point_id)
                course_id = int(raw_course_id)
                value = float(raw_value) if raw_value != "" else None
            except ValueError:
                flash("Некоректні дані: перевірте дисципліну та значення оцінки.")
                return redirect(url_for("records_edit", student_id=student_id))
            if value is not None and value < 0:
                flash("Оцінка не може бути від'ємною.")
                return redirect(url_for("records_edit", student_id=student_id))
            point = db.execute(
                "SELECT id FROM points WHERE id = ? AND id_student = ?",
                (point_id, student_id),
            ).fetchone()
            course = db.execute(
                "SELECT id FROM course WHERE id = ?",
                (course_id,),
            ).fetchone()
            if point is None or course is None:
                flash("Запис оцінки або дисципліну не знайдено.")
                return redirect(url_for("records_edit", student_id=student_id))
            duplicate = db.execute(
                """
                SELECT id FROM points
                WHERE id_student = ? AND id_course = ? AND id != ?
                """,
                (student_id, course_id, point_id),
            ).fetchone()
            if duplicate is not None:
                flash("У цього студента вже є оцінка з обраної дисципліни.")
                return redirect(url_for("records_edit", student_id=student_id))
            db.execute(
                """
                UPDATE points
                SET id_course = ?, value = ?
                WHERE id = ? AND id_student = ?
                """,
                (course_id, value, point_id, student_id),
            )
            db.commit()
            flash("Оцінку успішно оновлено.")
            return redirect(url_for("records_edit", student_id=student_id),code=303)
    points_rows = []
    if student is not None:
        points_rows = db.execute(
            """
            SELECT
                p.id AS point_id,
                p.id_course,
                p.value,
                c.title AS course_title,
                c.semester
            FROM points AS p
            JOIN course AS c ON c.id = p.id_course
            WHERE p.id_student = ?
            ORDER BY c.semester ASC, c.title ASC
            """,
            (student["id"],),
        ).fetchall()
    return render_template(
        "records_edit.html",
        students=students,
        courses=courses,
        student=student,
        points_rows=points_rows,
    )

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    if not 1 <= port <= 65535:
        raise ValueError("PORT має належати діапазону 1–65535")
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)