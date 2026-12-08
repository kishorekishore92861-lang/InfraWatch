
# InfraWatch - System Information

import platform
import socket
from datetime import datetime

print("===== InfraWatch System Information =====")

# Computer name
computer_name = socket.gethostname()

# Operating system
os_name = platform.system()

# OS version
os_version = platform.version()

# Current date and time
current_time = datetime.now()

print("Computer Name:", computer_name)
print("Operating System:", os_name)
print("OS Version:", os_version)
print("Current Time:", current_time)
print("=========================================")
print("Computer Architecture:", platform.machine())

print("Python Version:", platform.python_version())

