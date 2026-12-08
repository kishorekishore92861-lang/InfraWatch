
import sqlite3

connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

cursor.execute("""
    SELECT * FROM alerts
    ORDER BY id DESC
""")

alerts = cursor.fetchall()

print("===== InfraWatch Alert Dashboard =====")

if len(alerts) == 0:

    print("No alerts found. All checked devices responded.")

else:

    for alert in alerts:

        print("Alert ID:", alert[0])
        print("Device:", alert[1])
        print("IP Address:", alert[2])
        print("Message:", alert[3])
        print("Alert Time:", alert[4])
        print("----------------------------")

connection.close()
