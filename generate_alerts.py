
import sqlite3
import subprocess
from datetime import datetime

connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_name TEXT,
    ip_address TEXT,
    message TEXT,
    alert_time TEXT
)
""")

devices = cursor.execute(
    "SELECT name, ip_address FROM devices"
).fetchall()

for device in devices:

    name = device[0]
    ip = device[1]

    result = subprocess.run(
        ["ping", "-n", "1", "-w", "1000", ip],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:

        message = "WARNING: Device is not responding"
        alert_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("""
        INSERT INTO alerts
        (device_name, ip_address, message, alert_time)
        VALUES (?, ?, ?, ?)
        """, (name, ip, message, alert_time))

        print("ALERT:", name, "-", message)

    else:
        print(name, "- Online")

connection.commit()
connection.close()

print("\nAlert checking completed!")
