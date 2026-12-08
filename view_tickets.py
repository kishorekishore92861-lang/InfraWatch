
import sqlite3

connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

cursor.execute("""
    SELECT * FROM tickets
    ORDER BY id DESC
""")

tickets = cursor.fetchall()

print("===== InfraWatch Helpdesk Tickets =====")

if len(tickets) == 0:

    print("No tickets found.")

else:

    for ticket in tickets:

        print("Ticket ID:", ticket[0])
        print("User:", ticket[1])
        print("Problem:", ticket[2])
        print("Priority:", ticket[3])
        print("Status:", ticket[4])
        print("Created:", ticket[5])
        print("----------------------------")
