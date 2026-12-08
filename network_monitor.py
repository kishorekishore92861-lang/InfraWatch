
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
        return "No ping response"


ip = "127.0.0.1"

status = check_device(ip)

print("===== InfraWatch Network Monitor =====")
print("IP Address:", ip)
print("Device Status:", status)
print("======================================")
