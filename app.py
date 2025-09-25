from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3
from functools import wraps
from datetime import datetime
import os
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = 'supersecretkey_change_this'  # Change this in production

DB_PATH = 'hospital.db'

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def column_exists(conn, table_name, column_name):
    cur = conn.execute(f"PRAGMA table_info({table_name})")
    cols = [row["name"] for row in cur.fetchall()]
    return column_name in cols

def ensure_tables_and_migrations():
    """
    Create tables if missing and perform lightweight migrations:
    - Ensure hospitals table exists with 'location' column.
    - Ensure admins table exists.
    - Ensure default admin (rohit21) exists with hashed password.
    - Insert sample hospitals only if none exist.
    """
    conn = get_db_connection()
    c = conn.cursor()

    # Create hospitals table if not exists (without assuming location)
    c.execute('''
        CREATE TABLE IF NOT EXISTS hospitals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            city TEXT NOT NULL,
            beds INTEGER DEFAULT 0,
            oxygen INTEGER DEFAULT 0,
            ventilators INTEGER DEFAULT 0,
            last_updated TEXT
        )
    ''')

    # If location column missing, add it
    if not column_exists(conn, 'hospitals', 'location'):
        try:
            c.execute("ALTER TABLE hospitals ADD COLUMN location TEXT")
        except sqlite3.OperationalError:
            # In some rare cases ALTER might fail; ignore if it does
            pass

    # Create admins table if not exists
    c.execute('''
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE,
            password TEXT
        )
    ''')

    # Ensure default admin exists (hashed password)
    default_username = 'rohit21'
    default_password_plain = 'password1234'
    # Hash the password
    pw_hash = generate_password_hash(default_password_plain)

    # Check if username exists
    cur = c.execute("SELECT id, password FROM admins WHERE username=?", (default_username,))
    row = cur.fetchone()
    if row:
        # If exists but password isn't the same hash (we'll update to our hash).
        # Note: we always update to ensure known credentials for you.
        c.execute("UPDATE admins SET password=? WHERE username=?", (pw_hash, default_username))
    else:
        c.execute("INSERT INTO admins (username, password) VALUES (?, ?)", (default_username, pw_hash))

    # Insert sample hospitals if none exist
    cur = c.execute("SELECT COUNT(*) as cnt FROM hospitals")
    count = cur.fetchone()['cnt']
    if count == 0:
        now = datetime.now().isoformat()
        sample = [
            ("City General Hospital", "Lucknow", 12, 8, 3, now, "Sector A"),
            ("Sunrise Care", "Kanpur", 3, 2, 0, now, "Sector B"),
            ("Green Valley Clinic", "Lucknow", 20, 15, 5, now, "Sector C")
        ]
        # Ensure we have location column (we ensured above)
        c.executemany(
            "INSERT INTO hospitals (name, city, beds, oxygen, ventilators, last_updated, location) VALUES (?, ?, ?, ?, ?, ?, ?)",
            sample
        )

    conn.commit()
    conn.close()

# Run migrations / ensure DB ready
ensure_tables_and_migrations()

def login_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not session.get('logged_in'):
            flash("Please login to access that page.", "warning")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return wrapped

@app.route('/')
def index():
    q = request.args.get('q', '').strip()
    conn = get_db_connection()
    if q:
        cur = conn.execute(
            "SELECT * FROM hospitals WHERE city LIKE ? OR name LIKE ? OR location LIKE ? ORDER BY city, name",
            (f'%{q}%', f'%{q}%', f'%{q}%')
        )
    else:
        cur = conn.execute("SELECT * FROM hospitals ORDER BY city, name")
    hospitals = cur.fetchall()
    conn.close()
    return render_template('index.html', hospitals=hospitals, query=q)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password'].strip()
        conn = get_db_connection()
        cur = conn.execute("SELECT * FROM admins WHERE username=?", (username,))
        user = cur.fetchone()
        conn.close()
        if user and check_password_hash(user['password'], password):
            session['logged_in'] = True
            session['username'] = username
            flash('Login successful!', 'success')
            return redirect(url_for('admin'))
        else:
            flash('Invalid username or password', 'danger')
    return render_template('login.html')

@app.route('/search', methods=['GET'])
def search():
    query = request.args.get('q', '').strip()
    conn = get_db_connection()
    if query:
        hospitals = conn.execute(
            "SELECT * FROM hospitals WHERE name LIKE ? OR city LIKE ? OR location LIKE ?",
            (f'%{query}%', f'%{query}%', f'%{query}%')
        ).fetchall()
    else:
        hospitals = conn.execute("SELECT * FROM hospitals").fetchall()
    conn.close()
    return render_template('search.html', hospitals=hospitals, query=query)

@app.route('/logout')
@login_required
def logout():
    session.clear()
    flash('Logged out successfully.', 'info')
    return render_template('logout.html')

@app.route('/admin')
@login_required
def admin():
    conn = get_db_connection()
    cur = conn.execute("SELECT * FROM hospitals ORDER BY city, name")
    hospitals = cur.fetchall()
    conn.close()
    return render_template('admin.html', hospitals=hospitals)

@app.route('/admin/add', methods=['GET', 'POST'])
@login_required
def add_hospital():
    if request.method == 'POST':
        name = request.form['name'].strip()
        city = request.form['city'].strip()
        location = request.form.get('location', '').strip()
        try:
            beds = int(request.form.get('beds', 0))
        except ValueError:
            beds = 0
        try:
            oxygen = int(request.form.get('oxygen', 0))
        except ValueError:
            oxygen = 0
        try:
            ventilators = int(request.form.get('ventilators', 0))
        except ValueError:
            ventilators = 0
        now = datetime.now().isoformat()
        conn = get_db_connection()
        conn.execute(
            "INSERT INTO hospitals (name, city, location, beds, oxygen, ventilators, last_updated) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (name, city, location, beds, oxygen, ventilators, now)
        )
        conn.commit()
        conn.close()
        flash('Hospital added.', 'success')
        return redirect(url_for('admin'))
    return render_template('add.html')

@app.route('/admin/edit/<int:hosp_id>', methods=['GET', 'POST'])
@login_required
def edit_hospital(hosp_id):
    conn = get_db_connection()
    cur = conn.execute("SELECT * FROM hospitals WHERE id=?", (hosp_id,))
    hospital = cur.fetchone()
    if not hospital:
        conn.close()
        flash('Hospital not found.', 'danger')
        return redirect(url_for('admin'))

    if request.method == 'POST':
        name = request.form['name'].strip()
        city = request.form['city'].strip()
        location = request.form.get('location', '').strip()
        try:
            beds = int(request.form.get('beds', 0))
        except ValueError:
            beds = 0
        try:
            oxygen = int(request.form.get('oxygen', 0))
        except ValueError:
            oxygen = 0
        try:
            ventilators = int(request.form.get('ventilators', 0))
        except ValueError:
            ventilators = 0
        now = datetime.now().isoformat()
        conn.execute(
            "UPDATE hospitals SET name=?, city=?, location=?, beds=?, oxygen=?, ventilators=?, last_updated=? WHERE id=?",
            (name, city, location, beds, oxygen, ventilators, now, hosp_id)
        )
        conn.commit()
        conn.close()
        flash('Hospital updated.', 'success')
        return redirect(url_for('admin'))

    conn.close()
    return render_template('edit.html', hospital=hospital)

@app.route('/admin/delete/<int:hosp_id>', methods=['POST'])
@login_required
def delete_hospital(hosp_id):
    conn = get_db_connection()
    conn.execute("DELETE FROM hospitals WHERE id=?", (hosp_id,))
    conn.commit()
    conn.close()
    flash('Hospital deleted.', 'info')
    return redirect(url_for('admin'))

if __name__ == '__main__':
    # app.run(debug=True)  # Use this for development
    app.run(host='0.0.0.0', port=5000, debug=True)
