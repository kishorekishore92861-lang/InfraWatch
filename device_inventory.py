
# InfraWatch - Device Inventory

devices = [
    {
        "name": "Computer-01",
        "ip": "192.168.1.10",
        "status": "Online"
    },
    {
        "name": "Computer-02",
        "ip": "192.168.1.11",
        "status": "Offline"
    },
    {
        "name": "Computer-03",
        "ip": "192.168.1.12",
        "status": "Online"
    }
]

print("===== InfraWatch Device Inventory =====")

for device in devices:

    print("Device:", device["name"])
    print("IP Address:", device["ip"])

    if device["status"] == "Online":
        print("Status: ONLINE")

    else:
        print("Status: OFFLINE")

    print("--------------------------")
