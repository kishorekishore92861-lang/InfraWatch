
import sqlite3

connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

cursor.execute("SELECT * FROM devices")

devices = cursor.fetchall()

print("===== InfraWatch Device Inventory =====")

for device in devices:

    print("ID:", device[0])
    print("Name:", device[1])
    print("IP Address:", device[2])
    print("--------------------------")

connection.close()
