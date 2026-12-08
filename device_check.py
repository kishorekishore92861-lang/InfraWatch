
# InfraWatch - Device Status Checker

device_name = "Computer-01"
device_status = "Online"

print("===== InfraWatch =====")
print("Device:", device_name)

if device_status == "Online":
    print("Status: Device is working")

elif device_status == "Offline":
    print("Status: Device is not working")

else:
    print("Status: Unknown device condition")
