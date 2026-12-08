
import sqlite3

connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

print("===== Update Helpdesk Ticket =====")

ticket_id = int(input("Enter Ticket ID: "))

print("1. Open")
print("2. In Progress")
print("3. Resolved")

choice = input("Select new status: ")

if choice == "1":
    status = "Open"
elif choice == "2":
    status = "In Progress"
elif choice == "3":
    status = "Resolved"
else:
    print("Invalid choice!")
    connection.close()
    exit()

cursor.execute("""
UPDATE tickets
SET status = ?
WHERE id = ?
""", (status, ticket_id))

if cursor.rowcount == 0:
    print("Ticket ID not found.")
else:
    connection.commit()
    print("Ticket status updated successfully!")
    print("New Status:", status)

connection.close()
