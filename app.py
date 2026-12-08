from flask import Flask, flash, send_from_directory, render_template, abort, g, redirect, request, url_for
from jinja2 import select_autoescape
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import sqlite3

app = Flask(__name__)
app.secret_key = "web-test"
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024

LABELS = {
'name': 'Ім’я',
'email': 'Електронна адреса',
'quantity': 'Кількість учасників',
'topic': 'Тема участі',
}
LIMITS = {'name': 80, 'email': 254, 'quantity': 3, 'topic': 200}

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

SUBMISSIONS = Path(app.instance_path) / 'submissions'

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

@app.route("/")
def index():
    return "<h1>Привіт із Flask!</h1>"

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


app.config['DATABASE'] = Path(app.root_path) / 'points.db'

def get_db():
    if 'db' not in g:
        path = Path(app.config['DATABASE']).resolve()
        options = {'isolation_level': 'DEFERRED'}
        if hasattr(sqlite3, 'LEGACY_TRANSACTION_CONTROL'):
            options['autocommit'] = sqlite3.LEGACY_TRANSACTION_CONTROL
        db = sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, **options)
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

@app.route("/records/points/add", methods=["GET", "POST"])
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
            return redirect(url_for("records_edit", student_id=student_id))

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
            return redirect(url_for("records_edit", student_id=student_id))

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


@app.route("/edit", methods=["GET", "POST"])
def edit_points():
    db = get_db()

    raw_point_id = (
        request.form.get("point_id")
        if request.method == "POST"
        else request.args.get("point_id")
    )

    try:
        point_id = int((raw_point_id or "").strip())
    except ValueError:
        flash("Не вказано або некоректно вказано ID оцінки.")
        return redirect(url_for("records_edit"))

    point = db.execute(
        """
        SELECT id, id_student, id_course, value
        FROM points
        WHERE id = ?
        """,
        (point_id,),
    ).fetchone()

    if point is None:
        abort(404)

    if request.method == "POST":
        action = request.form.get("action", "update").strip()

        if action == "delete":
            db.execute("DELETE FROM points WHERE id = ?", (point_id,))
            db.commit()
            flash("Оцінку видалено.")
            return redirect(url_for("records_edit", student_id=point["id_student"]))

        raw_student_id = request.form.get("student_id", "").strip()
        raw_course_id = request.form.get("course_id", "").strip()
        raw_value = request.form.get("value", "").strip()

        try:
            student_id = int(raw_student_id)
            course_id = int(raw_course_id)
            value = float(raw_value) if raw_value != "" else None
        except ValueError:
            flash("Некоректні дані: перевірте студента, дисципліну та значення оцінки.")
            return redirect(url_for("edit_points", point_id=point_id))

        if value is not None and value < 0:
            flash("Оцінка не може бути від'ємною.")
            return redirect(url_for("edit_points", point_id=point_id))

        student_exists = db.execute(
            "SELECT 1 FROM student WHERE id = ?", (student_id,)
        ).fetchone()
        course_exists = db.execute(
            "SELECT 1 FROM course WHERE id = ?", (course_id,)
        ).fetchone()

        if student_exists is None or course_exists is None:
            flash("Обраного студента або дисципліну не знайдено.")
            return redirect(url_for("edit_points", point_id=point_id))

        duplicate = db.execute(
            """
            SELECT id FROM points
            WHERE id_student = ? AND id_course = ? AND id != ?
            """,
            (student_id, course_id, point_id),
        ).fetchone()

        if duplicate is not None:
            flash("Запис для цього студента та цієї дисципліни вже існує.")
            return redirect(url_for("edit_points", point_id=point_id))

        db.execute(
            """
            UPDATE points
            SET id_student = ?, id_course = ?, value = ?
            WHERE id = ?
            """,
            (student_id, course_id, value, point_id),
        )
        db.commit()

        flash("Оцінку успішно оновлено.")
        return redirect(url_for("records_edit", student_id=student_id))

    students = db.execute(
        "SELECT id, name FROM student ORDER BY name ASC"
    ).fetchall()
    courses = db.execute(
        "SELECT id, title, semester FROM course ORDER BY semester ASC, title ASC"
    ).fetchall()

    return render_template(
        "edit_points.html",
        point=point,
        students=students,
        courses=courses,
    )

if __name__ == "__main__":
    app.run(host='0.0.0.0', debug=True)