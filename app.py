
from datetime import datetime
from flask import Flask, render_template, request, redirect, Response
import sqlite3
import csv
import io
import ipaddress
import subprocess
import platform
from apscheduler.schedulers.background import BackgroundScheduler

app = Flask(__name__)

STAFF_MEMBERS = [
    "Admin",
    "IT Support 1",
    "IT Support 2",
    "Network Team"
]


# DATABASE CONNECTION
def get_db_connection():
    return sqlite3.connect("infrawatch.db")


# ADD TICKET RESOLUTION COLUMN SAFELY
def add_ticket_resolution_column():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("PRAGMA table_info(tickets)")
    columns = [column[1] for column in cursor.fetchall()]

    if "closed_time" not in columns:
        cursor.execute("""
            ALTER TABLE tickets
            ADD COLUMN closed_time TEXT
        """)

    conn.commit()
    conn.close()


add_ticket_resolution_column()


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
          AND date(created_time, 'localtime') =
              date('now', 'localtime')
    """)
    tickets_created_today = cursor.fetchone()[0]

    # TICKETS CREATED THIS MONTH
    cursor.execute("""
        SELECT COUNT(*)
        FROM tickets
        WHERE created_time IS NOT NULL
          AND strftime('%Y-%m', created_time, 'localtime')
              = strftime('%Y-%m', 'now', 'localtime')
    """)
    tickets_created_month = cursor.fetchone()[0]

    # TICKETS CLOSED TODAY
    cursor.execute("""
        SELECT COUNT(*)
        FROM tickets
        WHERE LOWER(status) = 'closed'
          AND closed_time IS NOT NULL
          AND date(closed_time, 'localtime') =
              date('now', 'localtime')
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
        FROM devices WHERE id = ?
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
        WHERE device_name = ?
    """, (device[1],))

    statistics = cursor.fetchone()
    total_checks = statistics[0] or 0
    online_checks = statistics[1] or 0
    offline_checks = statistics[2] or 0

    cursor.execute("""
        SELECT status, check_time
        FROM monitoring_history
        WHERE device_name = ?
        ORDER BY check_time DESC, id DESC
        LIMIT 10
    """, (device[1],))
    history = cursor.fetchall()

    cursor.execute("""
        SELECT status
        FROM monitoring_history
        WHERE device_name = ?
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
        FROM devices WHERE id = ?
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
            WHERE (name = ? OR ip_address = ?) AND id != ?
        """, (device_name, ip_address, device_id))

        if cursor.fetchone():
            conn.close()
            return "Error: Another device already uses this name or IP address."

        cursor.execute("""
            UPDATE devices
            SET name = ?, ip_address = ?
            WHERE id = ?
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
        FROM devices WHERE id = ?
    """, (device_id,))

    device = cursor.fetchone()

    if device is None:
        conn.close()
        return "Device not found", 404

    if request.method == "POST":
        cursor.execute("DELETE FROM devices WHERE id = ?", (device_id,))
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
            WHERE name = ? OR ip_address = ?
        """, (device_name, ip_address))

        if cursor.fetchone():
            conn.close()
            return "Error: Device name or IP address already exists."

        cursor.execute("""
            INSERT INTO devices (name, ip_address)
            VALUES (?, ?)
        """, (device_name, ip_address))

        conn.commit()
        conn.close()
        return redirect("/devices")

    return render_template("add_device.html")


# AUTOMATIC MONITORING TASK
def automatic_monitoring():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT name, ip_address FROM devices")
    devices_list = cursor.fetchall()

    for device_name, ip_address in devices_list:
        status = check_device(ip_address)

        cursor.execute("""
            INSERT INTO monitoring_history
            (device_name, ip_address, status, check_time)
            VALUES (?, ?, ?, datetime('now'))
        """, (device_name, ip_address, status))

        cursor.execute("""
            SELECT id FROM alerts
            WHERE device_name = ? AND status = 'Active'
        """, (device_name,))

        existing_alert = cursor.fetchone()

        if status == "Offline" and existing_alert is None:
            cursor.execute("""
                INSERT INTO alerts
                (device_name, ip_address, message, alert_time, status)
                VALUES (?, ?, ?, datetime('now'), 'Active')
            """, (device_name, ip_address, "Device is offline"))

        elif status == "Online":
            cursor.execute("""
                UPDATE alerts SET status = 'Resolved'
                WHERE device_name = ? AND status = 'Active'
            """, (device_name,))

    conn.commit()
    conn.close()


# RUN MANUAL MONITORING CHECK
@app.route("/run-monitoring", methods=["POST"])
def run_monitoring():
    automatic_monitoring()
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
            AND (device_name LIKE ? OR ip_address LIKE ?)
        """
        parameters.extend([
            "%" + search_query + "%",
            "%" + search_query + "%"
        ])

    if status_filter != "All":
        history_query += " AND status = ?"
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

    conn.close()

    return render_template(
        "monitoring.html",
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
            AND (device_name LIKE ? OR ip_address LIKE ?)
        """
        parameters.extend([
            "%" + search_query + "%",
            "%" + search_query + "%"
        ])

    if status_filter != "All":
        query += " AND status = ?"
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


# VIEW ALERTS WITH FILTERING
@app.route("/alerts")
def alerts():
    status_filter = request.args.get("status", "All")

    if status_filter not in ["All", "Active", "Resolved"]:
        status_filter = "All"

    conn = get_db_connection()
    cursor = conn.cursor()

    if status_filter == "All":
        cursor.execute("""
            SELECT device_name, ip_address, message,
                   alert_time, status, id
            FROM alerts ORDER BY id DESC
        """)
    else:
        cursor.execute("""
            SELECT device_name, ip_address, message,
                   alert_time, status, id
            FROM alerts WHERE status = ? ORDER BY id DESC
        """, (status_filter,))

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

    query = """
        SELECT device_name, ip_address, message, alert_time, status
        FROM alerts WHERE 1 = 1
    """
    parameters = []

    if status_filter != "All":
        query += " AND status = ?"
        parameters.append(status_filter)

    query += " ORDER BY id DESC"
    cursor.execute(query, parameters)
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
        UPDATE alerts SET status = 'Resolved'
        WHERE id = ? AND status = 'Active'
    """, (alert_id,))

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
            (julianday(closed_time) - julianday(created_time)) * 86400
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
            strftime('%Y-%m', created_time) AS ticket_month,
            COUNT(*) AS ticket_count
        FROM tickets
        WHERE created_time IS NOT NULL
          AND created_time >= date('now', '-5 months', 'start of month')
        GROUP BY strftime('%Y-%m', created_time)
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
            WHERE assigned_to = ?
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
            AND (user_name LIKE ? OR problem LIKE ?)
        """
        parameters.extend([
            "%" + search_query + "%",
            "%" + search_query + "%"
        ])

    if priority_filter != "All":
        query += " AND priority = ?"
        parameters.append(priority_filter)

    if status_filter != "All":
        query += " AND status = ?"
        parameters.append(status_filter)

    if assigned_to_filter == "Unassigned":
        query += """
            AND (assigned_to = 'Unassigned'
                 OR assigned_to IS NULL)
        """
    elif assigned_to_filter != "All":
        query += " AND assigned_to = ?"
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
                THEN MAX(
                    0,
                    CAST(
                        (julianday(closed_time) -
                         julianday(created_time)) * 86400
                        AS INTEGER
                    )
                )
                ELSE NULL
            END AS resolution_seconds
    """ + query + """
        ORDER BY """ + order_by + """
        LIMIT ? OFFSET ?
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
                    (julianday(closed_time) -
                     julianday(created_time)) * 86400
                    AS INTEGER
                )
                ELSE NULL
            END AS resolution_seconds
        FROM tickets
        WHERE id = ?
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
                   THEN MAX(
                       0,
                       CAST(
                           (julianday(closed_time) -
                            julianday(created_time)) * 86400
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
        query += " AND (user_name LIKE ? OR problem LIKE ?)"
        parameters.extend([
            "%" + search_query + "%",
            "%" + search_query + "%"
        ])

    if priority_filter != "All":
        query += " AND priority = ?"
        parameters.append(priority_filter)

    if status_filter != "All":
        query += " AND status = ?"
        parameters.append(status_filter)

    if assigned_to_filter == "Unassigned":
        query += " AND (assigned_to = 'Unassigned' OR assigned_to IS NULL)"
    elif assigned_to_filter != "All":
        query += " AND assigned_to = ?"
        parameters.append(assigned_to_filter)

    if ticket_id.isdigit():
        query += " AND id = ?"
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
             created_time, assigned_to, closed_time)
            VALUES (?, ?, ?, 'Open', datetime('now'), ?, NULL)
        """, (user_name, problem, priority, assigned_to))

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
        UPDATE tickets SET assigned_to = ?
        WHERE id = ?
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
            SET status = ?,
                closed_time = COALESCE(closed_time, datetime('now'))
            WHERE id = ?
        """, (new_status, ticket_id))
    else:
        cursor.execute("""
            UPDATE tickets
            SET status = ?,
                closed_time = NULL
            WHERE id = ?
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
        UPDATE tickets SET priority = ? WHERE id = ?
    """, (new_priority, ticket_id))

    conn.commit()
    conn.close()
    return redirect("/helpdesk")


# DELETE SUPPORT TICKET
@app.route("/delete_ticket/<int:ticket_id>", methods=["POST"])
def delete_ticket(ticket_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))

    conn.commit()
    conn.close()
    return redirect("/helpdesk")


# START AUTOMATIC MONITORING SCHEDULER
scheduler = BackgroundScheduler()

scheduler.add_job(
    automatic_monitoring,
    trigger="interval",
    seconds=60,
    id="device_monitoring",
    replace_existing=True,
    max_instances=1
)


# START FLASK SERVER
if __name__ == "__main__":
    scheduler.start()

    try:
        app.run(
            host="127.0.0.1",
            port=8000,
            debug=False,
            use_reloader=False
        )
    finally:
        scheduler.shutdown(wait=False)
