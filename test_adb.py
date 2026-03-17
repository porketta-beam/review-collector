import subprocess
import os

ADB = os.path.join("C:", os.sep, "platform-tools", "adb.exe")
print(f"ADB path: {ADB}")
print(f"ADB exists: {os.path.exists(ADB)}")

r = subprocess.run([ADB, "devices"], capture_output=True, text=True)
print(f"devices: {r.stdout}")

r = subprocess.run([ADB, "shell", "uiautomator", "dump", "/sdcard/ui.xml"], capture_output=True, text=True)
print(f"dump stdout: {r.stdout}")
print(f"dump stderr: {r.stderr}")

r = subprocess.run([ADB, "pull", "/sdcard/ui.xml", "ui_test.xml"], capture_output=True, text=True)
print(f"pull stdout: {r.stdout}")
print(f"pull stderr: {r.stderr}")
