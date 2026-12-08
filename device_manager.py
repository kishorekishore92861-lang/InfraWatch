
# InfraWatch - Device Manager

devices = []

while True:

    name = input("Enter device name: ")

    if name == "exit":
        break

    ip = input("Enter IP address: ")

    device = {
        "name": name,
        "ip": ip
    }

    devices.append(device)

    print("Device added successfully!")

print("\n===== Registered Devices =====")

for device in devices:
    print("Name:", device["name"])
    print("IP:", device["ip"])
    print("----------------------")
