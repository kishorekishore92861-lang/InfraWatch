
import subprocess
import time

def check_device(ip_address):

    result = subprocess.run(
        ["ping", "-n", "1", "-w", "1000", ip_address],
        capture_output=True,
        text=True
    )

    if result.returncode == 0:
        return "Online"
    else:
        return "Offline / No response"


devices = [
    {"name": "My Computer", "ip": "127.0.0.1"},
    {"name": "Google DNS", "ip": "8.8.8.8"}
]

print("===== InfraWatch Automatic Monitor =====")

for check_number in range(1, 4):

    print("\nMonitoring Round:", check_number)

    for device in devices:

        status = check_device(device["ip"])

        print(device["name"], "-", status)

    if check_number < 3:
        print("Next check in 5 seconds...")
        time.sleep(5)

print("\nMonitoring completed!")
