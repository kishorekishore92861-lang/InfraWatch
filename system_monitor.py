
# InfraWatch - System Monitor

import psutil
import platform

print("===== InfraWatch System Monitor =====")

# CPU monitoring
cpu = psutil.cpu_percent(interval=1)

# RAM monitoring
ram = psutil.virtual_memory()

# Disk monitoring
disk = psutil.disk_usage("C:\\")

print("Computer:", platform.node())

print("CPU Usage:", cpu, "%")

print("RAM Usage:", ram.percent, "%")

print("Total RAM:", round(ram.total / (1024**3), 2), "GB")

print("Disk Usage:", disk.percent, "%")
if cpu >= 80:
    print("WARNING: High CPU Usage")

if ram.percent >= 80:
    print("WARNING: High RAM Usage")

if disk.percent >= 90:
    print("WARNING: Low Disk Space")

print("======================================")

