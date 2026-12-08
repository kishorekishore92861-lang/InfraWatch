
from flask import Flask, render_template, request, redirect, Response
import sqlite3
import csv
import io
import ipaddress
import subprocess
import platform
from apscheduler.schedulers.background import BackgroundScheduler

app = Flask(__name__)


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

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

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

    cursor.execute("SELECT COUNT(*) FROM alerts")
    total_alerts = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM alerts
        WHERE status = 'Active'
    """)
    active_alerts = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM alerts
        WHERE status = 'Resolved'
    """)
    resolved_alerts = cursor.fetchone()[0]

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

    conn.close()

    return (
        total_devices,
        online_devices,
        total_alerts,
        active_alerts,
        resolved_alerts,
        open_tickets,
        in_progress_tickets,
        closed_tickets
    )


# DASHBOARD
@app.route("/")
def home():

    (
        total_devices,
        online_devices,
        total_alerts,
        active_alerts,
        resolved_alerts,
        open_tickets,
        in_progress_tickets,
        closed_tickets
    ) = get_dashboard_data()

    conn = sqlite3.connect("infrawatch.db")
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
        resolved_alerts=resolved_alerts,
        active_alerts=active_alerts,
        open_tickets=open_tickets,
        in_progress_tickets=in_progress_tickets,
        closed_tickets=closed_tickets,
        recent_tickets=recent_tickets
    )


# VIEW REGISTERED DEVICES WITH SEARCH AND FILTERING
@app.route("/devices")
def devices():

    search_query = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "All")

    if status_filter not in ["All", "Online", "Offline"]:
        status_filter = "All"

    conn = sqlite3.connect("infrawatch.db")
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

    online_devices = sum(
        1 for device in all_devices
        if device[3] == "Online"
    )

    offline_devices = sum(
        1 for device in all_devices
        if device[3] == "Offline"
    )

    filtered_devices = [
        device for device in all_devices
        if search_query.lower() in device[1].lower()
        or search_query.lower() in device[2].lower()
    ]

    if status_filter != "All":
        filtered_devices = [
            device for device in filtered_devices
            if device[3] == status_filter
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

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, name, ip_address
        FROM devices
        WHERE id = ?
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

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, name, ip_address
        FROM devices
        WHERE id = ?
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
            WHERE (name = ? OR ip_address = ?)
            AND id != ?
        """, (device_name, ip_address, device_id))

        existing_device = cursor.fetchone()

        if existing_device:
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

    return render_template(
        "edit_device.html",
        device=device
    )


# DELETE REGISTERED DEVICE
@app.route("/delete-device/<int:device_id>", methods=["GET", "POST"])
def delete_device(device_id):

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, name, ip_address
        FROM devices
        WHERE id = ?
    """, (device_id,))

    device = cursor.fetchone()

    if device is None:
        conn.close()
        return "Device not found", 404

    if request.method == "POST":

        cursor.execute("""
            DELETE FROM devices
            WHERE id = ?
        """, (device_id,))

        conn.commit()
        conn.close()

        return redirect("/devices")

    conn.close()

    return render_template(
        "delete_device.html",
        device=device
    )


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

        conn = sqlite3.connect("infrawatch.db")
        cursor = conn.cursor()

        cursor.execute(
            "SELECT id FROM devices WHERE name = ? OR ip_address = ?",
            (device_name, ip_address)
        )

        existing_device = cursor.fetchone()

        if existing_device:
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

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    cursor.execute("SELECT name, ip_address FROM devices")
    devices_list = cursor.fetchall()

    for device in devices_list:

        device_name = device[0]
        ip_address = device[1]

        status = check_device(ip_address)

        cursor.execute("""
            INSERT INTO monitoring_history
            (device_name, ip_address, status, check_time)
            VALUES (?, ?, ?, datetime('now'))
        """, (device_name, ip_address, status))

        cursor.execute("""
            SELECT id FROM alerts
            WHERE device_name = ?
            AND status = 'Active'
        """, (device_name,))

        existing_alert = cursor.fetchone()

        if status == "Offline":

            if existing_alert is None:

                cursor.execute("""
                    INSERT INTO alerts
                    (device_name, ip_address, message, alert_time, status)
                    VALUES (?, ?, ?, datetime('now'), 'Active')
                """, (
                    device_name,
                    ip_address,
                    "Device is offline"
                ))

        else:

            cursor.execute("""
                UPDATE alerts
                SET status = 'Resolved'
                WHERE device_name = ?
                AND status = 'Active'
            """, (device_name,))

    conn.commit()
    conn.close()


# RUN MANUAL MONITORING CHECK
@app.route("/run-monitoring", methods=["POST"])
def run_monitoring():

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    cursor.execute("SELECT name, ip_address FROM devices")
    devices_list = cursor.fetchall()

    for device in devices_list:

        device_name = device[0]
        ip_address = device[1]

        status = check_device(ip_address)

        cursor.execute("""
            INSERT INTO monitoring_history
            (device_name, ip_address, status, check_time)
            VALUES (?, ?, ?, datetime('now'))
        """, (device_name, ip_address, status))

        cursor.execute("""
            SELECT id FROM alerts
            WHERE device_name = ?
            AND status = 'Active'
        """, (device_name,))

        existing_alert = cursor.fetchone()

        if status == "Offline":

            if existing_alert is None:

                cursor.execute("""
                    INSERT INTO alerts
                    (device_name, ip_address, message, alert_time, status)
                    VALUES (?, ?, ?, datetime('now'), 'Active')
                """, (
                    device_name,
                    ip_address,
                    "Device is offline"
                ))

        else:

            cursor.execute("""
                UPDATE alerts
                SET status = 'Resolved'
                WHERE device_name = ?
                AND status = 'Active'
            """, (device_name,))

    conn.commit()
    conn.close()

    return redirect("/monitoring")


# MONITORING DASHBOARD WITH SEARCH, FILTERING, STATISTICS AND CHARTS
@app.route("/monitoring")
def monitoring():

    search_query = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "All")

    if status_filter not in ["All", "Online", "Offline"]:
        status_filter = "All"

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT COUNT(*) FROM monitoring_history
    """)
    total_checks = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*)
        FROM monitoring_history
        WHERE status = 'Online'
    """)
    online_checks = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*)
        FROM monitoring_history
        WHERE status = 'Offline'
    """)
    offline_checks = cursor.fetchone()[0]

    success_percentage = (
        round((online_checks / total_checks) * 100, 2)
        if total_checks > 0 else 0
    )

    cursor.execute("""
        SELECT MAX(check_time)
        FROM monitoring_history
    """)
    last_check_time = cursor.fetchone()[0]

    cursor.execute("""
        SELECT
            d.name,
            d.ip_address,

            (
                SELECT h.status
                FROM monitoring_history h
                WHERE h.device_name = d.name
                ORDER BY h.check_time DESC, h.id DESC
                LIMIT 1
            ) AS status,

            (
                SELECT h.check_time
                FROM monitoring_history h
                WHERE h.device_name = d.name
                ORDER BY h.check_time DESC, h.id DESC
                LIMIT 1
            ) AS last_check,

            COALESCE(
                (
                    SELECT ROUND(
                        100.0 * SUM(
                            CASE WHEN h.status = 'Online'
                            THEN 1 ELSE 0 END
                        ) / COUNT(*), 2
                    )
                    FROM monitoring_history h
                    WHERE h.device_name = d.name
                ),
                0
            ) AS availability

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
            AND (
                device_name LIKE ?
                OR ip_address LIKE ?
            )
        """

        parameters.extend([
            "%" + search_query + "%",
            "%" + search_query + "%"
        ])

    if status_filter != "All":

        history_query += " AND status = ?"
        parameters.append(status_filter)

    history_query += " ORDER BY id DESC"

    cursor.execute(history_query, parameters)
    history = cursor.fetchall()

    chart_status_labels = ["Online", "Offline"]
    chart_status_values = [online_checks, offline_checks]

    device_chart_labels = [
        device[0] for device in device_status
    ]

    device_chart_values = [
        1 if device[2] == "Online" else 0
        for device in device_status
    ]

    cursor.execute("""
        SELECT status, check_time
        FROM monitoring_history
        ORDER BY check_time DESC, id DESC
        LIMIT 20
    """)

    recent_performance = cursor.fetchall()
    recent_performance.reverse()

    performance_labels = [
        record[1] for record in recent_performance
    ]

    performance_values = [
        1 if record[0] == "Online" else 0
        for record in recent_performance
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

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    query = """
        SELECT device_name, ip_address, status, check_time
        FROM monitoring_history
        WHERE 1 = 1
    """

    parameters = []

    if search_query:

        query += """
            AND (
                device_name LIKE ?
                OR ip_address LIKE ?
            )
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

    writer.writerow([
        "Device Name",
        "IP Address",
        "Status",
        "Check Time"
    ])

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

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    if status_filter == "All":

        cursor.execute("""
            SELECT device_name, ip_address, message,
                   alert_time, status, id
            FROM alerts
            ORDER BY id DESC
        """)

    else:

        cursor.execute("""
            SELECT device_name, ip_address, message,
                   alert_time, status, id
            FROM alerts
            WHERE status = ?
            ORDER BY id DESC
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

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    query = """
        SELECT device_name, ip_address, message,
               alert_time, status
        FROM alerts
        WHERE 1 = 1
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
        "Device Name",
        "IP Address",
        "Alert Message",
        "Alert Time",
        "Status"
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

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE alerts
        SET status = 'Resolved'
        WHERE id = ?
        AND status = 'Active'
    """, (alert_id,))

    conn.commit()
    conn.close()

    return redirect("/alerts")


# VIEW HELPDESK TICKETS WITH SEARCH, FILTERING, STATISTICS AND CHART DATA
@app.route("/helpdesk")
def helpdesk():

    search_query = request.args.get("search", "").strip()
    priority_filter = request.args.get("priority", "All")
    status_filter = request.args.get("status", "All")

    if priority_filter not in ["All", "Low", "Medium", "High"]:
        priority_filter = "All"

    if status_filter not in ["All", "Open", "In Progress", "Closed"]:
        status_filter = "All"

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    # TOTAL TICKETS
    cursor.execute("SELECT COUNT(*) FROM tickets")
    total_tickets = cursor.fetchone()[0]

    # OPEN TICKETS
    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(status) = 'open'
    """)
    open_tickets = cursor.fetchone()[0]

    # IN PROGRESS TICKETS
    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(status) = 'in progress'
    """)
    in_progress_tickets = cursor.fetchone()[0]

    # CLOSED TICKETS
    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(status) = 'closed'
    """)
    closed_tickets = cursor.fetchone()[0]

    # LOW PRIORITY TICKETS
    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(priority) = 'low'
    """)
    low_priority_tickets = cursor.fetchone()[0]

    # MEDIUM PRIORITY TICKETS
    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(priority) = 'medium'
    """)
    medium_priority_tickets = cursor.fetchone()[0]

    # HIGH PRIORITY TICKETS
    cursor.execute("""
        SELECT COUNT(*) FROM tickets
        WHERE LOWER(priority) = 'high'
    """)
    high_priority_tickets = cursor.fetchone()[0]

    # SEARCH AND FILTER TICKETS
    query = """
        SELECT id, user_name, problem, priority, status, created_time
        FROM tickets
        WHERE 1 = 1
    """

    parameters = []

    if search_query:

        query += """
            AND (
                user_name LIKE ?
                OR problem LIKE ?
            )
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

    query += " ORDER BY id DESC"

    cursor.execute(query, parameters)
    ticket_list = cursor.fetchall()

    # CHART DATA: PRIORITY DISTRIBUTION
    priority_chart_labels = ["Low", "Medium", "High"]

    priority_chart_values = [
        low_priority_tickets,
        medium_priority_tickets,
        high_priority_tickets
    ]

    # CHART DATA: STATUS DISTRIBUTION
    status_chart_labels = ["Open", "In Progress", "Closed"]

    status_chart_values = [
        open_tickets,
        in_progress_tickets,
        closed_tickets
    ]

    conn.close()

    return render_template(
        "helpdesk.html",
        tickets=ticket_list,
        search_query=search_query,
        priority_filter=priority_filter,
        status_filter=status_filter,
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
        status_chart_values=status_chart_values
    )


# EXPORT HELPDESK TICKETS TO CSV
@app.route("/export-tickets-csv")
def export_tickets_csv():

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, user_name, problem, priority, status, created_time
        FROM tickets
        ORDER BY id DESC
    """)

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
        "Created Time"
    ])

    writer.writerows(records)

    csv_data = output.getvalue().encode("utf-8-sig")
    output.close()

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=InfraWatch_Helpdesk_Tickets.csv"
        }
    )


# CREATE TICKET WITH VALIDATION
@app.route("/add-ticket", methods=["GET", "POST"])
def add_ticket():

    if request.method == "POST":

        user_name = request.form.get("user_name", "").strip()
        problem = request.form.get("problem", "").strip()
        priority = request.form.get("priority", "").strip()

        if len(user_name) < 2 or len(user_name) > 50:
            return "Error: User name must be between 2 and 50 characters."

        if len(problem) < 5 or len(problem) > 500:
            return "Error: Problem must be between 5 and 500 characters."

        if priority not in ["Low", "Medium", "High"]:
            return "Error: Please select a valid priority."

        conn = sqlite3.connect("infrawatch.db")
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO tickets
            (user_name, problem, priority, status, created_time)
            VALUES (?, ?, ?, 'Open', datetime('now'))
        """, (user_name, problem, priority))

        conn.commit()
        conn.close()

        return redirect("/helpdesk")

    return render_template("add_ticket.html")


# UPDATE TICKET STATUS
@app.route("/update_ticket/<int:ticket_id>", methods=["POST"])
def update_ticket(ticket_id):

    new_status = request.form.get("status")

    if new_status not in ["Open", "In Progress", "Closed"]:
        return "Error: Invalid ticket status."

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    cursor.execute(
        "UPDATE tickets SET status = ? WHERE id = ?",
        (new_status, ticket_id)
    )

    conn.commit()
    conn.close()

    return redirect("/helpdesk")


# DELETE SUPPORT TICKET
@app.route("/delete_ticket/<int:ticket_id>", methods=["POST"])
def delete_ticket(ticket_id):

    conn = sqlite3.connect("infrawatch.db")
    cursor = conn.cursor()

    cursor.execute(
        "DELETE FROM tickets WHERE id = ?",
        (ticket_id,)
    )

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
