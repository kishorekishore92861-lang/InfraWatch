import sqlite3

conn = sqlite3.connect("infrawatch.db")
cursor = conn.cursor()

cursor.execute("PRAGMA table_info(tickets)")
columns = [column[1] for column in cursor.fetchall()]

if "assigned_to" not in columns:
    cursor.execute("""
        ALTER TABLE tickets
        ADD COLUMN assigned_to TEXT NOT NULL DEFAULT 'Unassigned'
    """)
    print("Assigned To column added successfully.")
else:
    print("Assigned To column already exists.")

conn.commit()
conn.close()

print("Database update completed.")
