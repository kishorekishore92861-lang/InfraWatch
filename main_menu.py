
import subprocess
import sys

def run_module(filename):

    print("\nOpening", filename)

    subprocess.run([sys.executable, filename])


while True:

    print("\n===== InfraWatch Main Menu =====")
    print("1. View Registered Devices")
    print("2. Run Network Monitoring")
    print("3. View Monitoring History")
    print("4. Generate Network Alerts")
    print("5. View Alerts")
    print("6. Create Helpdesk Ticket")
    print("7. View Helpdesk Tickets")
    print("8. Update Ticket")
    print("9. Search Ticket")
    print("10. Delete Ticket")
    print("0. Exit")

    choice = input("\nEnter your choice: ")

    if choice == "1":
        run_module("view_devices.py")

    elif choice == "2":
        run_module("save_monitoring.py")

    elif choice == "3":
        run_module("view_history.py")

    elif choice == "4":
        run_module("generate_alerts.py")

    elif choice == "5":
        run_module("view_alerts.py")

    elif choice == "6":
        run_module("create_ticket.py")

    elif choice == "7":
        run_module("view_tickets.py")

    elif choice == "8":
        run_module("update_ticket.py")

    elif choice == "9":
        run_module("search_ticket.py")

    elif choice == "10":
        run_module("delete_ticket.py")

    elif choice == "0":
        print("Thank you for using InfraWatch!")
        break

    else:
        print("Invalid choice! Try again.")
