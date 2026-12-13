import os
import sqlite3
from functools import wraps
from flask import (
    Flask, render_template, request, jsonify,
    session, redirect, url_for
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")

DB = os.path.join(os.path.dirname(__file__), "demon.db")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

FIELDS = [
    "general", "red_dot", "two_x", "four_x",
    "sniper", "free_look", "dpi", "fire"
]


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db():
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS phones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand TEXT NOT NULL,
                ram INTEGER NOT NULL,
                model TEXT NOT NULL,
                current_index INTEGER DEFAULT 0,
                UNIQUE(brand, ram, model)
            );

            CREATE TABLE IF NOT EXISTS profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone_id INTEGER NOT NULL,
                profile_name TEXT NOT NULL,
                general INTEGER NOT NULL,
                red_dot INTEGER NOT NULL,
                two_x INTEGER NOT NULL,
                four_x INTEGER NOT NULL,
                sniper INTEGER NOT NULL,
                free_look INTEGER NOT NULL,
                dpi INTEGER NOT NULL,
                fire INTEGER NOT NULL,
                FOREIGN KEY(phone_id) REFERENCES phones(id)
                    ON DELETE CASCADE
            );
        """)


init_db()


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return jsonify({"error": "Admin login required"}), 401
        return fn(*args, **kwargs)
    return wrapper


@app.route("/")
def home():
    return render_template("index.html", admin_mode=False)


@app.route("/admin")
def admin():
    return render_template(
        "index.html",
        admin_mode=True,
        logged_in=session.get("admin", False)
    )


# ---------------- USER API ----------------

@app.route("/api/models")
def get_models():
    brand = request.args.get("brand", "").strip()
    ram = request.args.get("ram", "").strip()

    if not brand or not ram or not ram.isdigit():
        return jsonify([])

    with connect() as db:
        rows = db.execute("""
            SELECT id, model
            FROM phones
            WHERE LOWER(brand) = LOWER(?)
            AND ram = ?
            ORDER BY model
        """, (brand, int(ram))).fetchall()

    return jsonify([dict(row) for row in rows])


@app.route("/api/generate/<int:phone_id>", methods=["POST"])
def generate(phone_id):
    with connect() as db:
        phone = db.execute(
            "SELECT * FROM phones WHERE id = ?", (phone_id,)
        ).fetchone()

        if not phone:
            return jsonify({"error": "Phone not found"}), 404

        profiles = db.execute("""
            SELECT * FROM profiles
            WHERE phone_id = ?
            ORDER BY id
        """, (phone_id,)).fetchall()

        if not profiles:
            return jsonify({
                "error": "Is phone ke liye abhi koi profile add nahi hui."
            }), 404

        index = phone["current_index"] % len(profiles)
        selected = profiles[index]

        db.execute("""
            UPDATE phones
            SET current_index = ?
            WHERE id = ?
        """, ((index + 1) % len(profiles), phone_id))

        result = {
            "profile_name": selected["profile_name"],
            "general": selected["general"],
            "red_dot": selected["red_dot"],
            "two_x": selected["two_x"],
            "four_x": selected["four_x"],
            "sniper": selected["sniper"],
            "free_look": selected["free_look"],
            "dpi": selected["dpi"],
            "fire": selected["fire"]
        }

    return jsonify(result)


# ---------------- ADMIN LOGIN ----------------

@app.route("/admin/login", methods=["POST"])
def admin_login():
    if not ADMIN_PASSWORD:
        return jsonify({
            "error": "ADMIN_PASSWORD environment variable set nahi hai."
        }), 500

    password = request.json.get("password", "")

    if password == ADMIN_PASSWORD:
        session["admin"] = True
        return jsonify({"success": True})

    return jsonify({"error": "Incorrect password"}), 401


@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    session.clear()
    return jsonify({"success": True})


# ---------------- ADMIN API ----------------

@app.route("/admin/api/phones")
@admin_required
def admin_phones():
    with connect() as db:
        rows = db.execute("""
            SELECT p.*,
            (SELECT COUNT(*) FROM profiles
             WHERE phone_id = p.id) AS profile_count
            FROM phones p
            ORDER BY brand, ram, model
        """).fetchall()

    return jsonify([dict(row) for row in rows])


@app.route("/admin/api/phone", methods=["POST"])
@admin_required
def add_phone():
    data = request.json or {}

    brand = str(data.get("brand", "")).strip()
    model = str(data.get("model", "")).strip()
    ram = data.get("ram")

    if not brand or not model or not str(ram).isdigit():
        return jsonify({"error": "All fields are required"}), 400

    try:
        with connect() as db:
            db.execute("""
                INSERT INTO phones (brand, ram, model)
                VALUES (?, ?, ?)
            """, (brand, int(ram), model))

        return jsonify({"success": True})

    except sqlite3.IntegrityError:
        return jsonify({"error": "This phone already exists"}), 409


@app.route("/admin/api/phone/<int:phone_id>", methods=["PUT", "DELETE"])
@admin_required
def manage_phone(phone_id):
    data = request.json or {}

    with connect() as db:
        phone = db.execute(
            "SELECT * FROM phones WHERE id = ?", (phone_id,)
        ).fetchone()

        if not phone:
            return jsonify({"error": "Phone not found"}), 404

        if request.method == "DELETE":
            db.execute("DELETE FROM phones WHERE id = ?", (phone_id,))
            return jsonify({"success": True})

        brand = str(data.get("brand", "")).strip()
        model = str(data.get("model", "")).strip()
        ram = data.get("ram")

        if not brand or not model or not str(ram).isdigit():
            return jsonify({"error": "Invalid phone details"}), 400

        try:
            db.execute("""
                UPDATE phones
                SET brand = ?, ram = ?, model = ?
                WHERE id = ?
            """, (brand, int(ram), model, phone_id))

            return jsonify({"success": True})

        except sqlite3.IntegrityError:
            return jsonify({"error": "Phone already exists"}), 409


@app.route("/admin/api/profiles/<int:phone_id>")
@admin_required
def get_profiles(phone_id):
    with connect() as db:
        rows = db.execute("""
            SELECT * FROM profiles
            WHERE phone_id = ?
            ORDER BY id
        """, (phone_id,)).fetchall()

    return jsonify([dict(row) for row in rows])


@app.route("/admin/api/profile/<int:phone_id>", methods=["POST"])
@admin_required
def add_profile(phone_id):
    data = request.json or {}

    name = str(data.get("profile_name", "")).strip()

    if not name:
        return jsonify({"error": "Profile name required"}), 400

    values = {}

    for field in FIELDS:
        try:
            values[field] = int(data[field])
        except (KeyError, TypeError, ValueError):
            return jsonify({"error": f"Invalid {field}"}), 400

    for field in FIELDS[:6]:
        if not 0 <= values[field] <= 200:
            return jsonify({"error": f"{field} must be 0-200"}), 400

    if not 350 <= values["dpi"] <= 800:
        return jsonify({"error": "DPI must be 350-800"}), 400

    if not 1 <= values["fire"] <= 100:
        return jsonify({"error": "Fire size must be 1-100"}), 400

    with connect() as db:
        phone = db.execute(
            "SELECT id FROM phones WHERE id = ?", (phone_id,)
        ).fetchone()

        if not phone:
            return jsonify({"error": "Phone not found"}), 404

        db.execute("""
            INSERT INTO profiles (
                phone_id, profile_name, general, red_dot,
                two_x, four_x, sniper, free_look, dpi, fire
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            phone_id, name,
            values["general"], values["red_dot"],
            values["two_x"], values["four_x"],
            values["sniper"], values["free_look"],
            values["dpi"], values["fire"]
        ))

    return jsonify({"success": True})


@app.route("/admin/api/profile/<int:profile_id>", methods=["PUT", "DELETE"])
@admin_required
def manage_profile(profile_id):
    with connect() as db:
        profile = db.execute(
            "SELECT * FROM profiles WHERE id = ?", (profile_id,)
        ).fetchone()

        if not profile:
            return jsonify({"error": "Profile not found"}), 404

        if request.method == "DELETE":
            db.execute(
                "DELETE FROM profiles WHERE id = ?", (profile_id,)
            )
            return jsonify({"success": True})

        data = request.json or {}
        name = str(data.get("profile_name", "")).strip()

        if not name:
            return jsonify({"error": "Profile name required"}), 400

        values = {}

        for field in FIELDS:
            try:
                values[field] = int(data[field])
            except (KeyError, TypeError, ValueError):
                return jsonify({"error": f"Invalid {field}"}), 400

        for field in FIELDS[:6]:
            if not 0 <= values[field] <= 200:
                return jsonify({"error": f"{field} must be 0-200"}), 400

        if not 350 <= values["dpi"] <= 800:
            return jsonify({"error": "DPI must be 350-800"}), 400

        if not 1 <= values["fire"] <= 100:
            return jsonify({"error": "Fire size must be 1-100"}), 400

        db.execute("""
            UPDATE profiles SET
                profile_name = ?, general = ?, red_dot = ?,
                two_x = ?, four_x = ?, sniper = ?,
                free_look = ?, dpi = ?, fire = ?
            WHERE id = ?
        """, (
            name, values["general"], values["red_dot"],
            values["two_x"], values["four_x"],
            values["sniper"], values["free_look"],
            values["dpi"], values["fire"], profile_id
        ))

    return jsonify({"success": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
