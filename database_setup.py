
import sqlite3

# Connect to database
connection = sqlite3.connect("infrawatch.db")

# Create database cursor
cursor = connection.cursor()

# Create devices table
cursor.execute("""
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    ip_address TEXT
)
""")

# Create monitoring history table
cursor.execute("""
CREATE TABLE IF NOT EXISTS monitoring_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_name TEXT,
    ip_address TEXT,
    status TEXT,
    check_time TEXT
)
""")

# Save changes
connection.commit()

# Close database
connection.close()

print("InfraWatch database created successfully!")
