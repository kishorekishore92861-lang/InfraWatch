
import sqlite3

connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

devices = [
    ("My Computer", "127.0.0.1"),
    ("Google DNS", "8.8.8.8"),
    ("Cloudflare DNS", "1.1.1.1")
]

for device in devices:

    cursor.execute(
        "INSERT INTO devices (name, ip_address) VALUES (?, ?)",
        device
    )

connection.commit()
connection.close()

print("Devices registered successfully!")
