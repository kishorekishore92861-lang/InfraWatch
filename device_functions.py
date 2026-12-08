
# InfraWatch - Device Monitoring Functions

def check_device(device_name, device_status):

    print("Checking:", device_name)

    if device_status == "Online":
        print("Status: Device is working")

    elif device_status == "Offline":
        print("Status: Device is not working")

    else:
        print("Status: Unknown")


# Check multiple devices

check_device("Computer-01", "Online")
check_device("Computer-02", "Offline")
check_device("Computer-03", "Online")
