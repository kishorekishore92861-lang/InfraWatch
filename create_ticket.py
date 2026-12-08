
import sqlite3
from datetime import datetime

connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_name TEXT,
    problem TEXT,
    priority TEXT,
    status TEXT,
    created_time TEXT
)
""")

print("===== InfraWatch Helpdesk =====")

user_name = input("Enter your name: ")
problem = input("Describe your IT problem: ")
priority = input("Enter priority (Low/Medium/High): ")

status = "Open"
created_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

cursor.execute("""
INSERT INTO tickets
(user_name, problem, priority, status, created_time)
VALUES (?, ?, ?, ?, ?)
""", (user_name, problem, priority, status, created_time))

connection.commit()
connection.close()

print("\nTicket created successfully!")
print("Ticket Status:", status)
