
import subprocess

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

print("===== InfraWatch Device Monitor =====")

for device in devices:

    status = check_device(device["ip"])

    print("Device:", device["name"])
    print("IP Address:", device["ip"])
    print("Status:", status)
    print("------------------------------")

print("Monitoring completed!")
