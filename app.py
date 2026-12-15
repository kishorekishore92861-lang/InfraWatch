
from datetime import datetime
import os
import secrets
import hashlib
import math
import tempfile
from flask import Flask, render_template, request, redirect, Response, session, url_for, has_request_context, jsonify
from functools import wraps
from authlib.integrations.flask_client import OAuth
import sqlite3  # Used only by the one-time SQLite import route
import psycopg2
from psycopg2.extras import execute_values
import csv
import io
import ipaddress
import subprocess
import platform
from apscheduler.schedulers.background import BackgroundScheduler

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY")
app.config.update(
    MAX_CONTENT_LENGTH=50 * 1024 * 1024,
    SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)

oauth = OAuth(app)
oauth.register(
    name="google",
    client_id=os.environ.get("GOOGLE_CLIENT_ID"),
    client_secret=os.environ.get("GOOGLE_CLIENT_SECRET"),
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)

@app.before_request
def require_google_login():
    allowed_endpoints = {"login", "auth_callback", "static", "agent_report"}
    if request.endpoint in allowed_endpoints or request.endpoint is None:
        return None
    if not session.get("user_id"):
        return redirect(url_for("login", next=request.url))
    return None

@app.route("/login")
def login():
    if not app.secret_key:
        return "Server configuration error: FLASK_SECRET_KEY is missing.", 500
    if not os.environ.get("GOOGLE_CLIENT_ID") or not os.environ.get("GOOGLE_CLIENT_SECRET"):
        return "Server configuration error: Google OAuth credentials are missing.", 500
    redirect_uri = os.environ.get("GOOGLE_REDIRECT_URI") or url_for("auth_callback", _external=True)
    return oauth.google.authorize_redirect(redirect_uri)

@app.route("/auth/callback")
def auth_callback():
    try:
        token = oauth.google.authorize_access_token()
        userinfo = token.get("userinfo")
        if not userinfo:
            userinfo = oauth.google.userinfo()
        google_sub = userinfo.get("sub")
        email = userinfo.get("email")
        if not google_sub or not email or not userinfo.get("email_verified", False):
            return "Google account information could not be verified.", 401

        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO users (google_sub, email, name, picture)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (google_sub) DO UPDATE SET
                    email = EXCLUDED.email,
                    name = EXCLUDED.name,
                    picture = EXCLUDED.picture
                RETURNING id, email, name, picture
            """, (google_sub, email, userinfo.get("name", ""),
                  userinfo.get("picture", "")))
            user = cursor.fetchone()
            conn.commit()
        finally:
            conn.close()

        session.clear()
        session["user_id"] = user[0]
        session["user_email"] = user[1]
        session["user_name"] = user[2]
        session["user_picture"] = user[3]
        return redirect(url_for("home"))
    except Exception:
        app.logger.exception("Google sign-in failed")
        return "Google sign-in failed. Please try again.", 400

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def _sha256_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@app.route("/agent-setup")
def agent_setup():
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, name, ip_address FROM devices ORDER BY name")
        devices = cur.fetchall()
    finally:
        conn.close()
    return render_template("agent_setup.html", devices=devices)


@app.route("/api/agent/enroll", methods=["POST"])
def agent_enroll():
    """Create a one-time agent token for a device owned by the signed-in user."""
    payload = request.get_json(silent=True) or {}
    device_id = payload.get("device_id")
    if not isinstance(device_id, int) or device_id < 1:
        return jsonify(error="device_id must be a positive integer"), 400
    token = secrets.token_urlsafe(32)
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM devices WHERE id = %s AND user_id = %s",
                    (device_id, session["user_id"]))
        if not cur.fetchone():
            return jsonify(error="Device not found"), 404
        cur.execute("""INSERT INTO device_agents (device_id, user_id, token_hash)
                       VALUES (%s, %s, %s)""",
                    (device_id, session["user_id"], _sha256_token(token)))
        conn.commit()
        return jsonify(message="Agent enrolled. Copy this token now; it is shown only once.",
                       token=token, device_id=device_id), 201
    except Exception:
        conn.rollback()
        app.logger.exception("Agent enrollment failed")
        return jsonify(error="Agent enrollment failed"), 500
    finally:
        conn.close()


@app.route("/api/agent/revoke", methods=["POST"])
def agent_revoke():
    payload = request.get_json(silent=True) or {}
    device_id = payload.get("device_id")
    if not isinstance(device_id, int) or device_id < 1:
        return jsonify(error="Invalid device_id"), 400
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            UPDATE device_agents
            SET revoked_at = CURRENT_TIMESTAMP
            WHERE device_id = %s AND user_id = %s AND revoked_at IS NULL
        """, (device_id, session["user_id"]))
        count = cur.rowcount
        conn.commit()
        return jsonify(message="Agent tokens revoked", revoked=count), 200
    except Exception:
        conn.rollback()
        app.logger.exception("Agent revocation failed")
        return jsonify(error="Revocation failed"), 500
    finally:
        conn.close()


@app.route("/api/agent/report", methods=["POST"])
def agent_report():
    """Accept signed-in-device metrics using a high-entropy bearer token."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return jsonify(error="Missing bearer token"), 401
    token = auth[7:].strip()
    if len(token) < 32:
        return jsonify(error="Invalid token"), 401
    payload = request.get_json(silent=True) or {}
    try:
        cpu = float(payload["cpu_percent"])
        memory = float(payload["memory_percent"])
        disk = float(payload["disk_percent"])
        uptime = int(payload["uptime_seconds"])
        if (not all(math.isfinite(v) and 0 <= v <= 100 for v in (cpu, memory, disk)) or uptime < 0):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return jsonify(error="Invalid metrics payload"), 400

    conn = get_admin_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT id, device_id, user_id FROM device_agents
                       WHERE token_hash = %s AND revoked_at IS NULL""", (_sha256_token(token),))
        agent = cur.fetchone()
        if not agent:
            return jsonify(error="Invalid agent token"), 401
        agent_id, device_id, owner_id = agent
        cur.execute("SELECT set_config('app.current_user_id', %s, false)", (str(owner_id),))
        cur.execute("""INSERT INTO device_metrics
            (device_id, user_id, cpu_percent, memory_percent, disk_percent, uptime_seconds)
            VALUES (%s, %s, %s, %s, %s, %s)""",
            (device_id, owner_id, cpu, memory, disk, uptime))
        cur.execute("UPDATE device_agents SET last_seen_at = CURRENT_TIMESTAMP WHERE id = %s",
                    (agent_id,))
        cur.execute("SELECT name, ip_address FROM devices WHERE id = %s AND user_id = %s",
                    (device_id, owner_id))
        device = cur.fetchone()
        if not device:
            conn.rollback()
            return jsonify(error="Enrolled device no longer exists"), 404

        # Record successful agent heartbeat as Online
        cur.execute("""
            INSERT INTO monitoring_history
            (device_name, ip_address, status, check_time, user_id)
            VALUES (%s, %s, 'Online', CURRENT_TIMESTAMP::text, %s)
        """, (device[0], device[1], owner_id))

        warnings = []
        if cpu >= 90: warnings.append("CPU usage is high")
        if memory >= 90: warnings.append("Memory usage is high")
        if disk >= 90: warnings.append("Disk usage is high")
        for warning in warnings:
            cur.execute("""SELECT id FROM alerts WHERE user_id = %s AND device_name = %s
                           AND status = 'Active' AND message = %s LIMIT 1""",
                        (owner_id, device[0], warning))
            if not cur.fetchone():
                cur.execute("""INSERT INTO alerts
                    (device_name, ip_address, message, alert_time, status, user_id)
                    VALUES (%s, %s, %s, CURRENT_TIMESTAMP::text, 'Active', %s)""",
                    (device[0], device[1], warning, owner_id))
                cur.execute("""INSERT INTO tickets
                    (user_name, problem, priority, status, created_time, assigned_to, user_id)
                    VALUES (%s, %s, 'High', 'Open', CURRENT_TIMESTAMP::text, 'Unassigned', %s)""",
                    ("InfraWatch Agent", f"{device[0]}: {warning} (CPU {cpu:.1f}%, RAM {memory:.1f}%, Disk {disk:.1f}%).", owner_id))
        conn.commit()
        return jsonify(status="accepted", device_id=device_id, alerts_created=len(warnings)), 200
    except Exception:
        conn.rollback()
        app.logger.exception("Agent report failed")
        return jsonify(error="Agent report failed"), 500
    finally:
        conn.close()

STAFF_MEMBERS = [
    "Admin",
    "IT Support 1",
    "IT Support 2",
    "Network Team"
]


# DATABASE CONNECTION (NEON POSTGRESQL)
def get_admin_db_connection():
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is missing.")
    return psycopg2.connect(database_url, sslmode="require")


def get_db_connection():
    database_url = os.environ.get("APP_DATABASE_URL")
    if not database_url:
        raise RuntimeError("APP_DATABASE_URL is missing.")
    conn = psycopg2.connect(database_url, sslmode="require")
    if has_request_context() and session.get("user_id"):
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('app.current_user_id', %s, false)",
                (str(session["user_id"]),)
            )
    return conn


# CREATE TABLES SAFELY ON FIRST START
def initialize_database():
    conn = get_admin_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS devices (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                name TEXT,
                ip_address TEXT
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS monitoring_history (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                device_name TEXT,
                ip_address TEXT,
                status TEXT,
                check_time TEXT
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                device_name TEXT,
                ip_address TEXT,
                message TEXT,
                alert_time TEXT,
                status TEXT NOT NULL DEFAULT 'Active'
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tickets (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                user_name TEXT,
                problem TEXT,
                priority TEXT,
                status TEXT,
                created_time TEXT,
                assigned_to TEXT NOT NULL DEFAULT 'Unassigned',
                closed_time TEXT
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                google_sub TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL,
                name TEXT,
                picture TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS device_agents (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                device_id BIGINT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_seen_at TIMESTAMPTZ
            )
        """)
        cursor.execute("ALTER TABLE device_agents ADD COLUMN IF NOT EXISTS revoked_at TIMESTAMPTZ")
        cursor.execute("ALTER TABLE device_agents ENABLE ROW LEVEL SECURITY")
        cursor.execute("ALTER TABLE device_agents FORCE ROW LEVEL SECURITY")
        cursor.execute("DROP POLICY IF EXISTS device_agents_user_isolation ON device_agents")
        cursor.execute("""
            CREATE POLICY device_agents_user_isolation ON device_agents
            USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::bigint)
            WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::bigint)
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS device_metrics (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                device_id BIGINT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                cpu_percent DOUBLE PRECISION NOT NULL,
                memory_percent DOUBLE PRECISION NOT NULL,
                disk_percent DOUBLE PRECISION NOT NULL,
                uptime_seconds BIGINT NOT NULL,
                reported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("ALTER TABLE device_metrics ENABLE ROW LEVEL SECURITY")
        cursor.execute("ALTER TABLE device_metrics FORCE ROW LEVEL SECURITY")
        cursor.execute("DROP POLICY IF EXISTS device_metrics_user_isolation ON device_metrics")
        cursor.execute("""
            CREATE POLICY device_metrics_user_isolation ON device_metrics
            USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::bigint)
            WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::bigint)
        """)
        # Nullable ownership preserves all pre-existing rows without assigning them
        # to any Google account. New application records always include user_id.
        for table in ("devices", "monitoring_history", "alerts", "tickets"):
            cursor.execute(
                f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS "
                "user_id BIGINT REFERENCES users(id)"
            )
            # Policies are deliberately permissive for NULL only on INSERT so
            # the one-time legacy importer can preserve old rows as unowned.
            cursor.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            cursor.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            cursor.execute(f"DROP POLICY IF EXISTS {table}_user_isolation ON {table}")
            cursor.execute(f"""
                CREATE POLICY {table}_user_isolation ON {table}
                USING (
                    user_id = NULLIF(current_setting('app.current_user_id', true), '')::bigint
                )
                WITH CHECK (
                    user_id IS NULL OR
                    user_id = NULLIF(current_setting('app.current_user_id', true), '')::bigint
                )
            """)
        conn.commit()
    finally:
        conn.close()


# Initialize only when Render's DATABASE_URL is configured.
if os.environ.get("DATABASE_URL"):
    initialize_database()


# ONE-TIME, TOKEN-PROTECTED SQLITE DATA IMPORT
@app.route("/admin/import-sqlite", methods=["POST"])
def import_sqlite_database():
    expected_token = os.environ.get("MIGRATION_TOKEN", "")
    supplied_token = request.headers.get("X-Migration-Token", "")
    if not expected_token or not secrets.compare_digest(
        supplied_token, expected_token
    ):
        return "Not authorized", 401

    uploaded_file = request.files.get("database")
    if uploaded_file is None or not uploaded_file.filename:
        return "Upload the SQLite file using the form field named 'database'.", 400

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as temp_file:
            temp_path = temp_file.name
            uploaded_file.save(temp_path)

        source = sqlite3.connect(temp_path)
        source.row_factory = sqlite3.Row
        target = get_admin_db_connection()
        try:
            src = source.cursor()
            dst = target.cursor()

            # Import in parent-to-child order. Existing IDs are not overwritten;
            # retries are safe because duplicate IDs are skipped.
            tables = [
                ("devices", ["id", "name", "ip_address"]),
                ("monitoring_history", [
                    "id", "device_name", "ip_address", "status", "check_time"
                ]),
                ("alerts", [
                    "id", "device_name", "ip_address", "message", "alert_time", "status"
                ]),
                ("tickets", [
                    "id", "user_name", "problem", "priority", "status",
                    "created_time", "assigned_to", "closed_time"
                ]),
            ]
            imported = {}
            for table, columns in tables:
                src.execute(f"SELECT * FROM {table}")
                source_columns = set(src.description[i][0] for i in range(len(src.description)))
                rows = src.fetchall()
                imported[table] = 0

                # Prepare rows locally, then send them in batches to Neon.
                # One network round-trip per row can exceed Render's request timeout.
                batch_values = []
                for row in rows:
                    values = []
                    for column in columns:
                        if column in source_columns:
                            value = row[column]
                        elif column == "status" and table == "alerts":
                            value = "Active"
                        elif column == "assigned_to":
                            value = "Unassigned"
                        else:
                            value = None
                        values.append(value)
                    batch_values.append(tuple(values))

                if batch_values:
                    column_sql = ", ".join(columns)
                    template = "(" + ", ".join(["%s"] * len(columns)) + ")"
                    insert_sql = (
                        f"INSERT INTO {table} ({column_sql}) VALUES %s "
                        "ON CONFLICT (id) DO NOTHING"
                    )
                    execute_values(dst, insert_sql, batch_values,
                                   template=template, page_size=500)
                    imported[table] = dst.rowcount

                # Keep generated IDs above the imported maximum.
                dst.execute(
                    "SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                    "GREATEST(COALESCE((SELECT MAX(id) FROM " + table + "), 1), 1), "
                    "(SELECT MAX(id) FROM " + table + ") IS NOT NULL)",
                    (table,)
                )

            target.commit()
            return {
                "message": "SQLite import completed. Existing PostgreSQL rows were preserved.",
                "imported_rows": imported
            }, 200
        except Exception:
            target.rollback()
            raise
        finally:
            source.close()
            target.close()
    except Exception as exc:
        app.logger.exception("SQLite import failed")
        return f"Import failed: {type(exc).__name__}. Check Render logs.", 500
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


# CHECK DEVICE CONNECTION
def check_device(ip_address):
    try:
        if platform.system().lower() == "windows":
            result = subprocess.run(
                ["ping", "-n", "1", "-w", "2000", ip_address],
                capture_output=True,
                text=True,
                timeout=4
            )
        else:
            result = subprocess.run(
                ["ping", "-c", "1", "-W", "2", ip_address],
                capture_output=True,
                text=True,
                timeout=4
            )

        return "Online" if result.returncode == 0 else "Offline"

    except (subprocess.TimeoutExpired, OSError):
        return "Offline"


# DASHBOARD DATA
def get_dashboard_data():
    conn = get_db_connection()
    cursor = conn.cursor()

    # DEVICE STATISTICS
    cursor.execute("SELECT COUNT(*) FROM devices")
    total_devices = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*)
        FROM devices d
        WHERE (
            SELECT h.status
            FROM monitoring_history h
            WHERE h.device_name = d.name
            ORDER BY h.check_time DESC, h.id DESC
            LIMIT 1
        ) = 'Online'
    """)
    online_devices = cursor.fetchone()[0]

    # ALERT STATISTICS
    cursor.execute("SELECT COUNT(*) FROM alerts")
    total_alerts = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM alerts WHERE status = 'Active'
    """)
    active_alerts = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM alerts WHERE status = 'Resolved'
    """)
    resolved_alerts = cursor.fetchone()[0]

    # HELPDESK STATISTICS
    cursor.execute("SELECT COUNT(*) FROM tickets")
    total_tickets = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(status) = 'open'
    """)
    open_tickets = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(status) = 'in progress'
    """)
    in_progress_tickets = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(status) = 'closed'
    """)
    closed_tickets = cursor.fetchone()[0]

    # TICKET RESOLUTION RATE
    ticket_resolution_rate = (
        round((closed_tickets / total_tickets) * 100, 2)
        if total_tickets > 0 else 0
    )

    conn.close()

    return (
        total_devices,
        online_devices,
        total_alerts,
        active_alerts,
        resolved_alerts,
        total_tickets,
        open_tickets,
        in_progress_tickets,
        closed_tickets,
        ticket_resolution_rate
    )


# TICKET ACTIVITY STATISTICS
def get_ticket_activity_data():
    conn = get_db_connection()
    cursor = conn.cursor()

    # TICKETS CREATED TODAY
    cursor.execute("""
        SELECT COUNT(*)
        FROM tickets
        WHERE created_time IS NOT NULL
          AND created_time::timestamp::date = CURRENT_DATE
    """)
    tickets_created_today = cursor.fetchone()[0]

    # TICKETS CREATED THIS MONTH
    cursor.execute("""
        SELECT COUNT(*)
        FROM tickets
        WHERE created_time IS NOT NULL
          AND TO_CHAR(created_time::timestamp, 'YYYY-MM') =
              TO_CHAR(CURRENT_TIMESTAMP, 'YYYY-MM')
    """)
    tickets_created_month = cursor.fetchone()[0]

    # TICKETS CLOSED TODAY
    cursor.execute("""
        SELECT COUNT(*)
        FROM tickets
        WHERE LOWER(status) = 'closed'
          AND closed_time IS NOT NULL
          AND closed_time::timestamp::date = CURRENT_DATE
    """)
    tickets_closed_today = cursor.fetchone()[0]

    # PENDING TICKETS
    cursor.execute("""
        SELECT COUNT(*)
        FROM tickets
        WHERE LOWER(status) IN ('open', 'in progress')
    """)
    pending_tickets = cursor.fetchone()[0]

    conn.close()

    return (
        tickets_created_today,
        tickets_created_month,
        tickets_closed_today,
        pending_tickets
    )


# MAIN DASHBOARD - ONLY ONE HOME ROUTE
@app.route("/")
def home():
    (
        total_devices,
        online_devices,
        total_alerts,
        active_alerts,
        resolved_alerts,
        total_tickets,
        open_tickets,
        in_progress_tickets,
        closed_tickets,
        ticket_resolution_rate
    ) = get_dashboard_data()

    # GET TICKET ACTIVITY STATISTICS
    (
        tickets_created_today,
        tickets_created_month,
        tickets_closed_today,
        pending_tickets
    ) = get_ticket_activity_data()

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT user_name, problem, priority, status
        FROM tickets
        ORDER BY id DESC
        LIMIT 5
    """)

    recent_tickets = cursor.fetchall()
    conn.close()

    return render_template(
        "index.html",
        total_devices=total_devices,
        online_devices=online_devices,
        total_alerts=total_alerts,
        active_alerts=active_alerts,
        resolved_alerts=resolved_alerts,
        total_tickets=total_tickets,
        open_tickets=open_tickets,
        in_progress_tickets=in_progress_tickets,
        closed_tickets=closed_tickets,
        ticket_resolution_rate=ticket_resolution_rate,
        recent_tickets=recent_tickets,

        # TICKET ACTIVITY SUMMARY
        tickets_created_today=tickets_created_today,
        tickets_created_month=tickets_created_month,
        tickets_closed_today=tickets_closed_today,
        pending_tickets=pending_tickets
    )


# VIEW REGISTERED DEVICES WITH SEARCH AND FILTERING
@app.route("/devices")
def devices():
    search_query = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "All")

    if status_filter not in ["All", "Online", "Offline"]:
        status_filter = "All"

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            d.id,
            d.name,
            d.ip_address,
            (
                SELECT h.status
                FROM monitoring_history h
                WHERE h.device_name = d.name
                ORDER BY h.check_time DESC, h.id DESC
                LIMIT 1
            ) AS status
        FROM devices d
        ORDER BY d.id
    """)

    all_devices = cursor.fetchall()

    total_devices = len(all_devices)
    online_devices = sum(1 for d in all_devices if d[3] == "Online")
    offline_devices = sum(1 for d in all_devices if d[3] == "Offline")

    filtered_devices = [
        d for d in all_devices
        if search_query.lower() in d[1].lower()
        or search_query.lower() in d[2].lower()
    ]

    if status_filter != "All":
        filtered_devices = [
            d for d in filtered_devices if d[3] == status_filter
        ]

    conn.close()

    return render_template(
        "devices.html",
        devices=filtered_devices,
        total_devices=total_devices,
        online_devices=online_devices,
        offline_devices=offline_devices,
        search_query=search_query,
        status_filter=status_filter
    )


# VIEW INDIVIDUAL DEVICE DETAILS
@app.route("/device/<int:device_id>")
def device_details(device_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, name, ip_address
        FROM devices WHERE id = %s
    """, (device_id,))

    device = cursor.fetchone()

    if device is None:
        conn.close()
        return "Device not found", 404

    cursor.execute("""
        SELECT
            COUNT(*),
            SUM(CASE WHEN status = 'Online' THEN 1 ELSE 0 END),
            SUM(CASE WHEN status = 'Offline' THEN 1 ELSE 0 END)
        FROM monitoring_history
        WHERE device_name = %s
    """, (device[1],))

    statistics = cursor.fetchone()
    total_checks = statistics[0] or 0
    online_checks = statistics[1] or 0
    offline_checks = statistics[2] or 0

    cursor.execute("""
        SELECT status, check_time
        FROM monitoring_history
        WHERE device_name = %s
        ORDER BY check_time DESC, id DESC
        LIMIT 10
    """, (device[1],))
    history = cursor.fetchall()

    cursor.execute("""
        SELECT status
        FROM monitoring_history
        WHERE device_name = %s
        ORDER BY check_time DESC, id DESC
        LIMIT 1
    """, (device[1],))

    latest_status = cursor.fetchone()
    current_status = latest_status[0] if latest_status else "Not Checked"

    conn.close()

    return render_template(
        "device_details.html",
        device=device,
        current_status=current_status,
        total_checks=total_checks,
        online_checks=online_checks,
        offline_checks=offline_checks,
        history=history
    )


# EDIT REGISTERED DEVICE
@app.route("/edit-device/<int:device_id>", methods=["GET", "POST"])
def edit_device(device_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, name, ip_address
        FROM devices WHERE id = %s
    """, (device_id,))

    device = cursor.fetchone()

    if device is None:
        conn.close()
        return "Device not found", 404

    if request.method == "POST":
        device_name = request.form.get("device_name", "").strip()
        ip_address = request.form.get("ip_address", "").strip()

        if len(device_name) < 2 or len(device_name) > 50:
            conn.close()
            return "Error: Device name must be between 2 and 50 characters."

        try:
            ipaddress.ip_address(ip_address)
        except ValueError:
            conn.close()
            return "Error: Please enter a valid IP address."

        cursor.execute("""
            SELECT id FROM devices
            WHERE (name = %s OR ip_address = %s) AND id != %s
        """, (device_name, ip_address, device_id))

        if cursor.fetchone():
            conn.close()
            return "Error: Another device already uses this name or IP address."

        cursor.execute("""
            UPDATE devices
            SET name = %s, ip_address = %s
            WHERE id = %s
        """, (device_name, ip_address, device_id))

        conn.commit()
        conn.close()
        return redirect("/devices")

    conn.close()
    return render_template("edit_device.html", device=device)


# DELETE REGISTERED DEVICE
@app.route("/delete-device/<int:device_id>", methods=["GET", "POST"])
def delete_device(device_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, name, ip_address
        FROM devices WHERE id = %s
    """, (device_id,))

    device = cursor.fetchone()

    if device is None:
        conn.close()
        return "Device not found", 404

    if request.method == "POST":
        cursor.execute("DELETE FROM devices WHERE id = %s", (device_id,))
        conn.commit()
        conn.close()
        return redirect("/devices")

    conn.close()
    return render_template("delete_device.html", device=device)


# ADD NEW DEVICE WITH VALIDATION
@app.route("/add-device", methods=["GET", "POST"])
def add_device():
    if request.method == "POST":
        device_name = request.form.get("device_name", "").strip()
        ip_address = request.form.get("ip_address", "").strip()

        if len(device_name) < 2 or len(device_name) > 50:
            return "Error: Device name must be between 2 and 50 characters."

        try:
            ipaddress.ip_address(ip_address)
        except ValueError:
            return "Error: Please enter a valid IP address."

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id FROM devices
            WHERE name = %s OR ip_address = %s
        """, (device_name, ip_address))

        if cursor.fetchone():
            conn.close()
            return "Error: Device name or IP address already exists."

        cursor.execute("""
            INSERT INTO devices (name, ip_address, user_id)
            VALUES (%s, %s, %s)
        """, (device_name, ip_address, session["user_id"]))

        conn.commit()
        conn.close()
        return redirect("/devices")

    return render_template("add_device.html")


# AUTOMATIC MONITORING TASK
def automatic_monitoring(only_user_id=None):
    """
    Scheduled runs process each account separately. Manual runs pass the
    currently authenticated user ID. Every generated history/alert row keeps
    the same owner as its device.
    """
    conn = get_admin_db_connection()
    try:
        cursor = conn.cursor()
        if only_user_id is None:
            cursor.execute("SELECT id FROM users ORDER BY id")
            owner_ids = [row[0] for row in cursor.fetchall()]
        else:
            owner_ids = [only_user_id]

        for owner_id in owner_ids:
            cursor.execute(
                "SELECT set_config('app.current_user_id', %s, false)",
                (str(owner_id),)
            )
            cursor.execute(
                "SELECT id, name, ip_address FROM devices WHERE user_id = %s",
                (owner_id,)
            )
            devices_list = cursor.fetchall()

            for device_id, device_name, ip_address in devices_list:
                # Trust a recent authenticated agent heartbeat over ping.
                cursor.execute("""
                    SELECT EXISTS (
                        SELECT 1 FROM device_agents
                        WHERE device_id = %s
                          AND user_id = %s
                          AND revoked_at IS NULL
                          AND last_seen_at >= CURRENT_TIMESTAMP - INTERVAL '180 seconds'
                    )
                """, (device_id, owner_id))
                agent_is_online = cursor.fetchone()[0]

                status = "Online" if agent_is_online else check_device(ip_address)
                cursor.execute("""
                    INSERT INTO monitoring_history
                    (device_name, ip_address, status, check_time, user_id)
                    VALUES (%s, %s, %s, CURRENT_TIMESTAMP::text, %s)
                """, (device_name, ip_address, status, owner_id))

                cursor.execute("""
                    SELECT id FROM alerts
                    WHERE device_name = %s AND status = 'Active'
                      AND user_id = %s
                    LIMIT 1
                """, (device_name, owner_id))
                existing_alert = cursor.fetchone()

                if status == "Offline" and existing_alert is None:
                    cursor.execute("""
                        INSERT INTO alerts
                        (device_name, ip_address, message, alert_time, status, user_id)
                        VALUES (%s, %s, %s, CURRENT_TIMESTAMP::text, 'Active', %s)
                    """, (device_name, ip_address, "Device is offline", owner_id))
                    cursor.execute("""
                        INSERT INTO tickets
                        (user_name, problem, priority, status, created_time, assigned_to, user_id)
                        VALUES (%s, %s, 'High', 'Open', CURRENT_TIMESTAMP::text, 'Unassigned', %s)
                    """, ("InfraWatch Monitoring", f"{device_name} ({ip_address}) is offline.", owner_id))
                elif status == "Online":
                    cursor.execute("""
                        UPDATE alerts SET status = 'Resolved'
                        WHERE device_name = %s AND status = 'Active'
                          AND user_id = %s
                    """, (device_name, owner_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# RUN MANUAL MONITORING CHECK
@app.route("/run-monitoring", methods=["POST"])
def run_monitoring():
    automatic_monitoring(session["user_id"])
    return redirect("/monitoring")


# MONITORING DASHBOARD
@app.route("/monitoring")
def monitoring():
    search_query = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "All")

    if status_filter not in ["All", "Online", "Offline"]:
        status_filter = "All"

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM monitoring_history")
    total_checks = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM monitoring_history WHERE status = 'Online'
    """)
    online_checks = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM monitoring_history WHERE status = 'Offline'
    """)
    offline_checks = cursor.fetchone()[0]

    success_percentage = (
        round((online_checks / total_checks) * 100, 2)
        if total_checks > 0 else 0
    )

    cursor.execute("SELECT MAX(check_time) FROM monitoring_history")
    last_check_time = cursor.fetchone()[0]

    cursor.execute("""
        SELECT
            d.name,
            d.ip_address,
            (
                SELECT h.status FROM monitoring_history h
                WHERE h.device_name = d.name
                ORDER BY h.check_time DESC, h.id DESC LIMIT 1
            ) AS status,
            (
                SELECT h.check_time FROM monitoring_history h
                WHERE h.device_name = d.name
                ORDER BY h.check_time DESC, h.id DESC LIMIT 1
            ) AS last_check,
            COALESCE((
                SELECT ROUND(
                    100.0 * SUM(
                        CASE WHEN h.status = 'Online' THEN 1 ELSE 0 END
                    ) / COUNT(*), 2
                )
                FROM monitoring_history h
                WHERE h.device_name = d.name
            ), 0) AS availability
        FROM devices d
        ORDER BY d.id
    """)

    device_status = cursor.fetchall()

    history_query = """
        SELECT device_name, ip_address, status, check_time
        FROM monitoring_history
        WHERE 1 = 1
    """
    parameters = []

    if search_query:
        history_query += """
            AND (device_name ILIKE %s OR ip_address ILIKE %s)
        """
        parameters.extend([
            "%" + search_query + "%",
            "%" + search_query + "%"
        ])

    if status_filter != "All":
        history_query += " AND status = %s"
        parameters.append(status_filter)

    cursor.execute(history_query, parameters)
    history = cursor.fetchall()

    chart_status_labels = ["Online", "Offline"]
    chart_status_values = [online_checks, offline_checks]

    device_chart_labels = [d[0] for d in device_status]
    device_chart_values = [
        1 if d[2] == "Online" else 0 for d in device_status
    ]

    cursor.execute("""
        SELECT status, check_time
        FROM monitoring_history
        ORDER BY check_time DESC, id DESC
        LIMIT 20
    """)

    recent_performance = cursor.fetchall()
    recent_performance.reverse()

    performance_labels = [r[1] for r in recent_performance]
    performance_values = [
        1 if r[0] == "Online" else 0 for r in recent_performance
    ]

    cursor.execute("""
        SELECT DISTINCT ON (d.id)
            d.name,
            d.ip_address,
            m.cpu_percent,
            m.memory_percent,
            m.disk_percent,
            m.uptime_seconds,
            m.reported_at
        FROM devices d
        JOIN device_metrics m ON m.device_id = d.id
        ORDER BY d.id, m.reported_at DESC
    """)
    agent_metrics = cursor.fetchall()

    conn.close()

    return render_template(
        "monitoring.html",
        agent_metrics=agent_metrics,
        history=history,
        total_checks=total_checks,
        online_checks=online_checks,
        offline_checks=offline_checks,
        success_percentage=success_percentage,
        last_check_time=last_check_time,
        device_status=device_status,
        search_query=search_query,
        status_filter=status_filter,
        chart_status_labels=chart_status_labels,
        chart_status_values=chart_status_values,
        device_chart_labels=device_chart_labels,
        device_chart_values=device_chart_values,
        performance_labels=performance_labels,
        performance_values=performance_values
    )


# EXPORT MONITORING HISTORY TO CSV
@app.route("/export-monitoring-csv")
def export_monitoring_csv():
    search_query = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "All")

    if status_filter not in ["All", "Online", "Offline"]:
        status_filter = "All"

    conn = get_db_connection()
    cursor = conn.cursor()

    query = """
        SELECT device_name, ip_address, status, check_time
        FROM monitoring_history
        WHERE 1 = 1
    """
    parameters = []

    if search_query:
        query += """
            AND (device_name ILIKE %s OR ip_address ILIKE %s)
        """
        parameters.extend([
            "%" + search_query + "%",
            "%" + search_query + "%"
        ])

    if status_filter != "All":
        query += " AND status = %s"
        parameters.append(status_filter)

    query += " ORDER BY id DESC"
    cursor.execute(query, parameters)
    records = cursor.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Device Name", "IP Address", "Status", "Check Time"])
    writer.writerows(records)

    csv_data = output.getvalue().encode("utf-8-sig")
    output.close()

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=InfraWatch_Monitoring_History.csv"
        }
    )


# CREATE A TEST ALERT
@app.route("/create-test-alert", methods=["POST"])
def create_test_alert():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO alerts
        (device_name, ip_address, message, alert_time, status, user_id)
        VALUES (%s, %s, %s, CURRENT_TIMESTAMP::text, 'Active', %s)
    """, (
        "InfraWatch Test",
        "127.0.0.1",
        "Test alert: Active alert demonstration",
        session["user_id"]
    ))

    conn.commit()
    conn.close()

    return redirect("/alerts?status=Active")

# VIEW ALERTS WITH FILTERING
@app.route("/alerts")
def alerts():
    status_filter = request.args.get("status", "All")

    if status_filter not in ["All", "Active", "Resolved"]:
        status_filter = "All"

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT device_name, ip_address, message,
               alert_time, status, id
        FROM alerts
        WHERE user_id = %s
          AND (%s = 'All' OR status = %s)
        ORDER BY id DESC
    """, (session["user_id"], status_filter, status_filter))

    alert_list = cursor.fetchall()
    conn.close()

    return render_template(
        "alerts.html",
        alerts=alert_list,
        status_filter=status_filter
    )


# EXPORT SYSTEM ALERTS TO CSV
@app.route("/export-alerts-csv")
def export_alerts_csv():
    status_filter = request.args.get("status", "All")

    if status_filter not in ["All", "Active", "Resolved"]:
        status_filter = "All"

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT device_name, ip_address, message, alert_time, status
        FROM alerts
        WHERE user_id = %s
          AND (%s = 'All' OR status = %s)
        ORDER BY id DESC
    """, (session["user_id"], status_filter, status_filter))

    records = cursor.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Device Name", "IP Address", "Alert Message",
        "Alert Time", "Status"
    ])
    writer.writerows(records)

    csv_data = output.getvalue().encode("utf-8-sig")
    output.close()

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=InfraWatch_System_Alerts.csv"
        }
    )


# MANUALLY RESOLVE AN ALERT
@app.route("/resolve-alert/<int:alert_id>", methods=["POST"])
def resolve_alert(alert_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE alerts
        SET status = 'Resolved'
        WHERE id = %s
          AND user_id = %s
          AND status = 'Active'
    """, (alert_id, session["user_id"]))

    conn.commit()
    conn.close()

    return redirect("/alerts")

# HELPDESK WITH STAFF WORKLOAD, PERFORMANCE,
# RESOLUTION TIME AND MONTHLY TICKET TRENDS
@app.route("/helpdesk")
def helpdesk():
    search_query = request.args.get("search", "").strip()
    priority_filter = request.args.get("priority", "All")
    status_filter = request.args.get("status", "All")
    assigned_to_filter = request.args.get("assigned_to", "All")
    sort_order = request.args.get("sort", "newest")

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 10, type=int)

    if page < 1:
        page = 1

    if per_page not in [5, 10, 20]:
        per_page = 10

    if priority_filter not in ["All", "Low", "Medium", "High"]:
        priority_filter = "All"

    if status_filter not in ["All", "Open", "In Progress", "Closed"]:
        status_filter = "All"

    if assigned_to_filter not in STAFF_MEMBERS + ["All", "Unassigned"]:
        assigned_to_filter = "All"

    sort_options = {
        "newest": "id DESC",
        "oldest": "id ASC",
        "ascending": "id ASC",
        "descending": "id DESC"
    }

    if sort_order not in sort_options:
        sort_order = "newest"

    order_by = sort_options[sort_order]

    conn = get_db_connection()
    cursor = conn.cursor()

    # OVERALL TICKET STATISTICS
    cursor.execute("SELECT COUNT(*) FROM tickets")
    total_tickets = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(status) = 'open'
    """)
    open_tickets = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(status) = 'in progress'
    """)
    in_progress_tickets = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(status) = 'closed'
    """)
    closed_tickets = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(priority) = 'low'
    """)
    low_priority_tickets = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(priority) = 'medium'
    """)
    medium_priority_tickets = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(priority) = 'high'
    """)
    high_priority_tickets = cursor.fetchone()[0]

    # AVERAGE TICKET RESOLUTION TIME
    cursor.execute("""
        SELECT AVG(
            EXTRACT(EPOCH FROM (closed_time::timestamp - created_time::timestamp))
        )
        FROM tickets
        WHERE closed_time IS NOT NULL
          AND created_time IS NOT NULL
    """)

    average_resolution_result = cursor.fetchone()[0]

    average_resolution_seconds = (
        round(average_resolution_result)
        if average_resolution_result is not None
        else 0
    )

    # MONTHLY TICKET CREATION TRENDS - LAST SIX MONTHS
    current_month = datetime.now().replace(day=1)

    monthly_keys = []
    monthly_chart_labels = []

    for i in range(5, -1, -1):
        month_number = current_month.month - i
        year_number = current_month.year

        while month_number <= 0:
            month_number += 12
            year_number -= 1

        month_date = datetime(year_number, month_number, 1)

        monthly_keys.append(month_date.strftime("%Y-%m"))
        monthly_chart_labels.append(month_date.strftime("%b %Y"))

    cursor.execute("""
        SELECT
            TO_CHAR(created_time::timestamp, 'YYYY-MM') AS ticket_month,
            COUNT(*) AS ticket_count
        FROM tickets
        WHERE created_time IS NOT NULL
          AND created_time::timestamp >= date_trunc('month', CURRENT_DATE) - INTERVAL '5 months'
        GROUP BY TO_CHAR(created_time::timestamp, 'YYYY-MM')
        ORDER BY ticket_month ASC
    """)

    monthly_results = cursor.fetchall()

    monthly_data = {
        row[0]: row[1]
        for row in monthly_results
        if row[0] is not None
    }

    monthly_chart_values = [
        monthly_data.get(month, 0)
        for month in monthly_keys
    ]

    # STAFF WORKLOAD AND PERFORMANCE
    staff_workload = []
    staff_performance = []

    for staff in STAFF_MEMBERS:
        cursor.execute("""
            SELECT
                COUNT(*),
                SUM(CASE WHEN LOWER(status) = 'open'
                    THEN 1 ELSE 0 END),
                SUM(CASE WHEN LOWER(status) = 'in progress'
                    THEN 1 ELSE 0 END),
                SUM(CASE WHEN LOWER(status) = 'closed'
                    THEN 1 ELSE 0 END)
            FROM tickets
            WHERE assigned_to = %s
        """, (staff,))

        workload = cursor.fetchone()

        total = workload[0] or 0
        open_count = workload[1] or 0
        in_progress_count = workload[2] or 0
        closed_count = workload[3] or 0

        pending_count = open_count + in_progress_count

        resolution_rate = (
            round((closed_count / total) * 100, 2)
            if total > 0 else 0
        )

        staff_workload.append({
            "name": staff,
            "total": total,
            "open": open_count,
            "in_progress": in_progress_count,
            "closed": closed_count
        })

        staff_performance.append({
            "name": staff,
            "total": total,
            "closed": closed_count,
            "pending": pending_count,
            "resolution_rate": resolution_rate
        })

    # UNASSIGNED TICKETS
    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE assigned_to = 'Unassigned'
           OR assigned_to IS NULL
    """)

    unassigned_tickets = cursor.fetchone()[0]

    # STAFF PERFORMANCE CHART
    performance_chart_labels = [
        staff["name"] for staff in staff_performance
    ]

    performance_chart_values = [
        staff["resolution_rate"] for staff in staff_performance
    ]

    # TICKET SEARCH AND FILTERS
    query = " FROM tickets WHERE 1 = 1"
    parameters = []

    if search_query:
        query += """
            AND (user_name ILIKE %s OR problem ILIKE %s)
        """
        parameters.extend([
            "%" + search_query + "%",
            "%" + search_query + "%"
        ])

    if priority_filter != "All":
        query += " AND priority = %s"
        parameters.append(priority_filter)

    if status_filter != "All":
        query += " AND status = %s"
        parameters.append(status_filter)

    if assigned_to_filter == "Unassigned":
        query += """
            AND (assigned_to = 'Unassigned'
                 OR assigned_to IS NULL)
        """
    elif assigned_to_filter != "All":
        query += " AND assigned_to = %s"
        parameters.append(assigned_to_filter)

    # PAGINATION
    cursor.execute(
        "SELECT COUNT(*) " + query,
        parameters
    )

    total_filtered = cursor.fetchone()[0]

    total_pages = max(
        1,
        (total_filtered + per_page - 1) // per_page
    )

    if page > total_pages:
        page = total_pages

    offset = (page - 1) * per_page

    # TICKET LIST WITH RESOLUTION TIME
    ticket_query = """
        SELECT
            id,
            user_name,
            problem,
            priority,
            status,
            created_time,
            assigned_to,
            closed_time,
            CASE
                WHEN closed_time IS NOT NULL
                     AND created_time IS NOT NULL
                THEN GREATEST(
                    0,
                    CAST(
                        EXTRACT(EPOCH FROM (closed_time::timestamp -
                                              created_time::timestamp))
                        AS INTEGER
                    )
                )
                ELSE NULL
            END AS resolution_seconds
    """ + query + """
        ORDER BY """ + order_by + """
        LIMIT %s OFFSET %s
    """

    cursor.execute(
        ticket_query,
        parameters + [per_page, offset]
    )

    ticket_list = cursor.fetchall()

    # PRIORITY CHART
    priority_chart_labels = ["Low", "Medium", "High"]
    priority_chart_values = [
        low_priority_tickets,
        medium_priority_tickets,
        high_priority_tickets
    ]

    # STATUS CHART
    status_chart_labels = ["Open", "In Progress", "Closed"]
    status_chart_values = [
        open_tickets,
        in_progress_tickets,
        closed_tickets
    ]

    # STAFF WORKLOAD CHART
    staff_chart_labels = [
        staff["name"] for staff in staff_workload
    ]

    staff_chart_values = [
        staff["total"] for staff in staff_workload
    ]

    conn.close()

    # PAGINATION DISPLAY VALUES
    start_ticket = offset + 1 if total_filtered > 0 else 0
    end_ticket = min(offset + len(ticket_list), total_filtered)

    return render_template(
        "helpdesk.html",
        tickets=ticket_list,
        search_query=search_query,
        priority_filter=priority_filter,
        status_filter=status_filter,
        assigned_to_filter=assigned_to_filter,
        sort_order=sort_order,
        page=page,
        per_page=per_page,
        total_pages=total_pages,
        total_filtered=total_filtered,
        start_ticket=start_ticket,
        end_ticket=end_ticket,
        total_tickets=total_tickets,
        open_tickets=open_tickets,
        in_progress_tickets=in_progress_tickets,
        closed_tickets=closed_tickets,
        low_priority_tickets=low_priority_tickets,
        medium_priority_tickets=medium_priority_tickets,
        high_priority_tickets=high_priority_tickets,
        priority_chart_labels=priority_chart_labels,
        priority_chart_values=priority_chart_values,
        status_chart_labels=status_chart_labels,
        status_chart_values=status_chart_values,
        staff_members=STAFF_MEMBERS,
        staff_workload=staff_workload,
        unassigned_tickets=unassigned_tickets,
        staff_chart_labels=staff_chart_labels,
        staff_chart_values=staff_chart_values,
        staff_performance=staff_performance,
        performance_chart_labels=performance_chart_labels,
        performance_chart_values=performance_chart_values,
        average_resolution_seconds=average_resolution_seconds,
        monthly_chart_labels=monthly_chart_labels,
        monthly_chart_values=monthly_chart_values
    )


# VIEW TICKET DETAILS
@app.route("/ticket/<int:ticket_id>")
def ticket_details(ticket_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            id,
            user_name,
            problem,
            priority,
            status,
            created_time,
            assigned_to,
            closed_time,
            CASE
                WHEN closed_time IS NOT NULL
                     AND created_time IS NOT NULL
                THEN CAST(
                    EXTRACT(EPOCH FROM (closed_time::timestamp - created_time::timestamp))
                    AS INTEGER
                )
                ELSE NULL
            END AS resolution_seconds
        FROM tickets
        WHERE id = %s
    """, (ticket_id,))

    ticket = cursor.fetchone()
    conn.close()

    if ticket is None:
        return "Ticket not found", 404

    return render_template(
        "ticket_details.html",
        ticket=ticket
    )


# EXPORT FILTERED HELPDESK TICKETS TO CSV
@app.route("/export-tickets-csv")
def export_tickets_csv():
    search_query = request.args.get("search", "").strip()
    priority_filter = request.args.get("priority", "All")
    status_filter = request.args.get("status", "All")
    assigned_to_filter = request.args.get("assigned_to", "All")
    ticket_id = request.args.get("ticket_id", "").strip()
    sort_order = request.args.get("sort", "newest")

    if priority_filter not in ["All", "Low", "Medium", "High"]:
        priority_filter = "All"

    if status_filter not in ["All", "Open", "In Progress", "Closed"]:
        status_filter = "All"

    if assigned_to_filter not in STAFF_MEMBERS + ["All", "Unassigned"]:
        assigned_to_filter = "All"

    sort_options = {
        "newest": "id DESC",
        "oldest": "id ASC",
        "ascending": "id ASC",
        "descending": "id DESC"
    }

    if sort_order not in sort_options:
        sort_order = "newest"

    query = """
        SELECT id, user_name, problem, priority, status,
               created_time, assigned_to, closed_time,
               CASE
                   WHEN closed_time IS NOT NULL
                        AND created_time IS NOT NULL
                   THEN GREATEST(
                       0,
                       CAST(
                           EXTRACT(EPOCH FROM (closed_time::timestamp - created_time::timestamp))
                           AS INTEGER
                       )
                   )
                   ELSE NULL
               END AS resolution_seconds
        FROM tickets
        WHERE 1 = 1
    """

    parameters = []

    if search_query:
        query += " AND (user_name ILIKE %s OR problem ILIKE %s)"
        parameters.extend([
            "%" + search_query + "%",
            "%" + search_query + "%"
        ])

    if priority_filter != "All":
        query += " AND priority = %s"
        parameters.append(priority_filter)

    if status_filter != "All":
        query += " AND status = %s"
        parameters.append(status_filter)

    if assigned_to_filter == "Unassigned":
        query += " AND (assigned_to = 'Unassigned' OR assigned_to IS NULL)"
    elif assigned_to_filter != "All":
        query += " AND assigned_to = %s"
        parameters.append(assigned_to_filter)

    if ticket_id.isdigit():
        query += " AND id = %s"
        parameters.append(int(ticket_id))

    query += " ORDER BY " + sort_options[sort_order]

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(query, parameters)
    records = cursor.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Ticket ID",
        "User Name",
        "Problem",
        "Priority",
        "Status",
        "Created Time",
        "Assigned To",
        "Closed Time",
        "Resolution Time (Seconds)"
    ])

    writer.writerows(records)

    csv_data = output.getvalue().encode("utf-8-sig")
    output.close()

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=InfraWatch_Filtered_Tickets.csv"
        }
    )


# CREATE TICKET WITH VALIDATION AND ASSIGNMENT
@app.route("/add-ticket", methods=["GET", "POST"])
def add_ticket():
    if request.method == "POST":
        user_name = request.form.get("user_name", "").strip()
        problem = request.form.get("problem", "").strip()
        priority = request.form.get("priority", "").strip()
        assigned_to = request.form.get(
            "assigned_to", "Unassigned"
        ).strip()

        if len(user_name) < 2 or len(user_name) > 50:
            return "Error: User name must be between 2 and 50 characters."

        if len(problem) < 5 or len(problem) > 500:
            return "Error: Problem must be between 5 and 500 characters."

        if priority not in ["Low", "Medium", "High"]:
            return "Error: Please select a valid priority."

        if assigned_to not in STAFF_MEMBERS + ["Unassigned"]:
            return "Error: Please select a valid IT staff member."

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO tickets
            (user_name, problem, priority, status,
             created_time, assigned_to, closed_time, user_id)
            VALUES (%s, %s, %s, 'Open', CURRENT_TIMESTAMP::text, %s, NULL, %s)
        """, (user_name, problem, priority, assigned_to, session["user_id"]))

        conn.commit()
        conn.close()
        return redirect("/helpdesk")

    return render_template(
        "add_ticket.html",
        staff_members=STAFF_MEMBERS
    )


# UPDATE TICKET ASSIGNMENT
@app.route("/assign_ticket/<int:ticket_id>", methods=["POST"])
def assign_ticket(ticket_id):
    assigned_to = request.form.get("assigned_to", "").strip()

    if assigned_to not in STAFF_MEMBERS + ["Unassigned"]:
        return "Error: Invalid IT staff member."

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE tickets SET assigned_to = %s
        WHERE id = %s
    """, (assigned_to, ticket_id))

    conn.commit()
    ticket_exists = cursor.rowcount > 0
    conn.close()

    if not ticket_exists:
        return "Ticket not found", 404

    return redirect("/helpdesk")


# UPDATE TICKET STATUS AND RECORD CLOSING TIME
@app.route("/update_ticket/<int:ticket_id>", methods=["POST"])
def update_ticket(ticket_id):
    new_status = request.form.get("status")

    if new_status not in ["Open", "In Progress", "Closed"]:
        return "Error: Invalid ticket status."

    conn = get_db_connection()
    cursor = conn.cursor()

    if new_status == "Closed":
        cursor.execute("""
            UPDATE tickets
            SET status = %s,
                closed_time = COALESCE(closed_time, CURRENT_TIMESTAMP::text)
            WHERE id = %s
        """, (new_status, ticket_id))
    else:
        cursor.execute("""
            UPDATE tickets
            SET status = %s,
                closed_time = NULL
            WHERE id = %s
        """, (new_status, ticket_id))

    conn.commit()
    ticket_exists = cursor.rowcount > 0
    conn.close()

    if not ticket_exists:
        return "Ticket not found", 404

    return redirect("/helpdesk")


# UPDATE TICKET PRIORITY
@app.route("/update_ticket_priority/<int:ticket_id>", methods=["POST"])
def update_ticket_priority(ticket_id):
    new_priority = request.form.get("priority")

    if new_priority not in ["Low", "Medium", "High"]:
        return "Error: Invalid ticket priority."

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE tickets SET priority = %s WHERE id = %s
    """, (new_priority, ticket_id))

    conn.commit()
    conn.close()
    return redirect("/helpdesk")


# DELETE SUPPORT TICKET
@app.route("/delete_ticket/<int:ticket_id>", methods=["POST"])
def delete_ticket(ticket_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("DELETE FROM tickets WHERE id = %s", (ticket_id,))

    conn.commit()
    conn.close()
    return redirect("/helpdesk")


# AUTOMATIC MONITORING SCHEDULER
# Enable only if the monitored devices are reachable from Render.
scheduler = BackgroundScheduler()
scheduler.add_job(
    automatic_monitoring,
    trigger="interval",
    seconds=60,
    id="device_monitoring",
    replace_existing=True,
    max_instances=1
)

if os.environ.get("ENABLE_MONITORING_SCHEDULER", "false").lower() == "true":
    scheduler.start()


# START LOCAL FLASK SERVER
if __name__ == "__main__":
    if os.environ.get("ENABLE_MONITORING_SCHEDULER", "false").lower() == "true" and not scheduler.running:
        scheduler.start()
    try:
        app.run(
            host="0.0.0.0",
            port=int(os.environ.get("PORT", 8000)),
            debug=False,
            use_reloader=False
        )
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)
