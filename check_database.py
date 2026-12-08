
import sqlite3

conn = sqlite3.connect("infrawatch.db")
cursor = conn.cursor()

cursor.execute("""
    SELECT name FROM sqlite_master
    WHERE type='table'
""")

tables = cursor.fetchall()

for table in tables:
    table_name = table[0]

    print("\nTable:", table_name)

    cursor.execute(f"PRAGMA table_info({table_name})")
    columns = cursor.fetchall()

    print("Columns:", [column[1] for column in columns])

    cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
    count = cursor.fetchone()[0]

    print("Total records:", count)

conn.close()
