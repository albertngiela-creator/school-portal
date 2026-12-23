from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
import csv
import io
import os
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")

def get_db_connection():
    conn = sqlite3.connect('school.db')
    conn.row_factory = sqlite3.Row 
    return conn

# --- KCSE GRADING FUNCTION ---
def get_kcse_grade(score):
    if score >= 90: return "A", 12
    elif score >= 75: return "A-", 11
    elif score >= 70: return "B+", 10
    elif score >= 65: return "B", 9
    elif score >= 60: return "B-", 8
    elif score >= 55: return "C+", 7
    elif score >= 50: return "C", 6
    elif score >= 45: return "C-", 5
    elif score >= 40: return "D+", 4
    elif score >= 35: return "D", 3
    elif score >= 30: return "D-", 2
    elif score >= 00: return "E", 1
    else: return "Error",

def init_db():
    conn = get_db_connection()
    c = conn.cursor()
    
    c.execute('''CREATE TABLE IF NOT EXISTS users 
                 (id INTEGER PRIMARY KEY, username TEXT UNIQUE, password TEXT, role TEXT, class_id INTEGER)''')
    c.execute('''CREATE TABLE IF NOT EXISTS classes 
                 (id INTEGER PRIMARY KEY, class_name TEXT UNIQUE)''')
    # New table for full KCSE result sheets
    c.execute('''CREATE TABLE IF NOT EXISTS result_sheets 
                 (id INTEGER PRIMARY KEY, student_username TEXT, class_id INTEGER, 
                 english INTEGER, kiswahili INTEGER, maths INTEGER, cre INTEGER, sst INTEGER, biology INTEGER,
                 total_score INTEGER, mean_score REAL, grade TEXT, points INTEGER, status TEXT DEFAULT 'draft')''')
    
    try:
        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", ('admin', generate_password_hash('superadmin'), 'admin'))
        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", ('teacher', generate_password_hash('admin123'), 'teacher'))
        c.execute("INSERT INTO classes (class_name) VALUES ('Form 4')")
    except sqlite3.IntegrityError:
        pass 
    conn.commit()
    conn.close()

init_db()

@app.route('/')
def index():
    if 'user_id' in session: return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = get_db_connection()
        user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        conn.close()
 
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            if user['role'] == 'admin': return redirect(url_for('admin_dashboard'))
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid Credentials')
    return render_template('login.html')

@app.route('/admin', methods=['GET', 'POST'])
def admin_dashboard():
    if session.get('role') != 'admin': return "Access Denied", 403
    conn = get_db_connection()
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'add_class':
            conn.execute("INSERT INTO classes (class_name) VALUES (?)", (request.form['class_name'],))
            conn.commit()
        elif action == 'add_student':
            conn.execute("INSERT INTO users (username, password, role, class_id) VALUES (?, ?, 'student', ?)", 
                         (request.form['username'], generate_password_hash(request.form['password']), request.form['class_id']))
            conn.commit()
    classes = conn.execute("SELECT * FROM classes").fetchall()
    users = conn.execute("SELECT username, role FROM users").fetchall()
    conn.close()
    return render_template('admin.html', classes=classes, users=users)

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session: return redirect(url_for('login'))
    conn = get_db_connection()
    
    if session['role'] == 'student':
        # Fetch the student's published result sheet
        result = conn.execute("SELECT * FROM result_sheets WHERE student_username = ? AND status = 'published'", (session['username'],)).fetchone()
        conn.close()
        return render_template('dashboard.html', role='student', result=result, name=session['username'])
    
    elif session['role'] == 'teacher':
        classes = conn.execute("SELECT * FROM classes").fetchall()
        students = conn.execute("SELECT username, class_id FROM users WHERE role = 'student'").fetchall()
        # Fetch all results for this teacher to view/edit
        results = conn.execute("SELECT * FROM result_sheets").fetchall()
        conn.close()
        return render_template('dashboard.html', role='teacher', classes=classes, students=students, results=results)

@app.route('/save_kcse_result', methods=['POST'])
def save_kcse_result():
    if session.get('role') != 'teacher': return "Unauthorized", 403
    
    student = request.form['student']
    class_id = request.form['class_id']
    
    # Get scores from form, default to 0 if empty
    eng = int(request.form.get('english') or 0)
    kis = int(request.form.get('kiswahili') or 0)
    mat = int(request.form.get('maths') or 0)
    cre = int(request.form.get('cre') or 0)
    sst = int(request.form.get('sst') or 0)
    bio = int(request.form.get('biology') or 0)
    
    # Calculate Total and Mean
    scores = [eng, kis, mat, cre, sst, bio]
    total = sum(scores)
    mean = round(total / 6, 2)
    
    # Calculate Grade and Points based on Mean Score (KCSE standard)
    grade, points = get_kcse_grade(mean)
    
    conn = get_db_connection()
    # Check if result already exists for this student
    existing = conn.execute("SELECT id FROM result_sheets WHERE student_username = ?", (student,)).fetchone()
    
    if existing:
        conn.execute('''UPDATE result_sheets SET english=?, kiswahili=?, maths=?, cre=?, sst=?, biology=?, total_score=?, mean_score=?, grade=?, points=?, status='draft' 
                        WHERE id=?''', (eng, kis, mat, cre, sst, bio, total, mean, grade, points, existing['id']))
    else:
        conn.execute('''INSERT INTO result_sheets (student_username, class_id, english, kiswahili, maths, cre, sst, biology, total_score, mean_score, grade, points, status) 
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft')''', 
                     (student, class_id, eng, kis, mat, cre, sst, bio, total, mean, grade, points))
    
    conn.commit()
    conn.close()
    flash(f"Marks saved for {student}. Mean: {mean} ({grade})")
    return redirect(url_for('dashboard'))

@app.route('/publish_class', methods=['POST'])
def publish_class():
    if session.get('role') != 'teacher': return "Unauthorized", 403
    class_id = request.form['class_id']
    conn = get_db_connection()
    conn.execute("UPDATE result_sheets SET status = 'published' WHERE class_id = ?", (class_id,))
    conn.commit()
    conn.close()
    flash("All results for this class have been published!")
    return redirect(url_for('dashboard'))

@app.route('/download_class_results/<int:class_id>')
def download_class_results(class_id):
    if session.get('role') != 'teacher': return "Unauthorized", 403
    conn = get_db_connection()
    results = conn.execute("SELECT * FROM result_sheets WHERE class_id = ? ORDER BY total_score DESC", (class_id,)).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Rank', 'Student', 'Eng', 'Kis', 'Mat', 'CRE', 'SST', 'Bio', 'Total', 'Mean', 'Grade', 'Points'])
    
    rank = 1
    for row in results:
        writer.writerow([rank, row['student_username'], row['english'], row['kiswahili'], row['maths'], row['cre'], row['sst'], row['biology'], row['total_score'], row['mean_score'], row['grade'], row['points']])
        rank += 1
        
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode('utf-8')),
                     mimetype='text/csv',
                     as_attachment=True,
                     download_name=f'class_{class_id}_KCSE_results.csv')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000)) 
    app.run(host='0.0.0.0', port=port)