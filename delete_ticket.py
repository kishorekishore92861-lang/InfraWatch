
import sqlite3

connection = sqlite3.connect("infrawatch.db")
cursor = connection.cursor()

print("===== Delete Helpdesk Ticket =====")

ticket_id = int(input("Enter Ticket ID to delete: "))

confirm = input("Are you sure? (yes/no): ")

if confirm.lower() == "yes":

    cursor.execute(
        "DELETE FROM tickets WHERE id = ?",
        (ticket_id,)
    )

    if cursor.rowcount > 0:
        connection.commit()
        print("Ticket deleted successfully!")
    else:
        print("Ticket ID not found.")

else:
    print("Ticket deletion cancelled.")

connection.close()
