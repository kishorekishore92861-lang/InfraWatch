
import sqlite3

connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

cursor.execute("""
    SELECT * FROM monitoring_history
    ORDER BY id DESC
""")

records = cursor.fetchall()

print("===== InfraWatch Monitoring History =====")

if len(records) == 0:
    print("No monitoring records found.")

else:
    for record in records:

        print("Record ID:", record[0])
        print("Device:", record[1])
        print("IP Address:", record[2])
        print("Status:", record[3])
        print("Check Time:", record[4])
        print("--------------------------------")

connection.close()
