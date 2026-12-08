
import subprocess
import time
from datetime import datetime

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

with open("monitoring_history.txt", "a") as file:

    for round_number in range(1, 4):

        print("\nMonitoring Round:", round_number)

        for device in devices:

            status = check_device(device["ip"])
            current_time = datetime.now()

            record = (
                f"{current_time} | "
                f"{device['name']} | "
                f"{device['ip']} | "
                f"{status}\n"
            )

            print(record.strip())
            file.write(record)

        if round_number < 3:
            time.sleep(5)

print("\nMonitoring history saved successfully!")
