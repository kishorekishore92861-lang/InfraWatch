
import sqlite3

connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

print("===== InfraWatch Ticket Search =====")

search = input("Enter Ticket ID or problem: ")

if search.isdigit():

    cursor.execute(
        "SELECT * FROM tickets WHERE id = ?",
        (int(search),)
    )

else:

    cursor.execute(
        "SELECT * FROM tickets WHERE problem LIKE ?",
        ("%" + search + "%",)
    )

tickets = cursor.fetchall()

if len(tickets) == 0:

    print("No matching tickets found.")

else:

    for ticket in tickets:

        print("\nTicket ID:", ticket[0])
        print("User:", ticket[1])
        print("Problem:", ticket[2])
        print("Priority:", ticket[3])
        print("Status:", ticket[4])
        print("Created:", ticket[5])

connection.close()
