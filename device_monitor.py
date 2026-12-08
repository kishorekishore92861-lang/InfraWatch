
# InfraWatch - Multiple Device Monitoring

devices = ["Computer-01", "Computer-02", "Computer-03", "Computer-04", "Computer-05"]

print("===== InfraWatch Monitoring =====")

for device in devices:

    if device == "Computer-03" or device == "Computer-05":
        print(device, "- OFFLINE")

    else:
        print(device, "- ONLINE")

print("===== Monitoring Completed =====")
