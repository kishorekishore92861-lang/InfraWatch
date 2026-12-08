
import sqlite3
import subprocess
from datetime import datetime

def check_device(ip_address):

    result = subprocess.run(
        ["ping", "-n", "1", "-w", "1000", ip_address],
        capture_output=True,
        text=True
    )

    if result.returncode == 0:
        return "Online"
    else:
        return "No response"


connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

cursor.execute("SELECT name, ip_address FROM devices")
devices = cursor.fetchall()

for device in devices:

    name = device[0]
    ip = device[1]

    status = check_device(ip)
    check_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    cursor.execute("""
        INSERT INTO monitoring_history
        (device_name, ip_address, status, check_time)
        VALUES (?, ?, ?, ?)
    """, (name, ip, status, check_time))

    print(name, "-", status)

connection.commit()
connection.close()

print("\nMonitoring results saved to database!")
