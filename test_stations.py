import json
import os
import subprocess

folder = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(folder, "settings.json")) as file:
    stations = json.load(file)["stations"]

print("Testing", len(stations), "stations (about 5-20 seconds each)...\n")

for name, url in stations.items():
    try:
        # Play 3 seconds silently; exit code 0 means the stream worked
        result = subprocess.run(
            ["mpv", "--no-video", "--ao=null", "--length=3", "--really-quiet", url],
            timeout=25)
        status = "OK" if result.returncode == 0 else "FAILED"
    except subprocess.TimeoutExpired:
        status = "FAILED (timed out)"
    print(f"{status:20} {name}")

print("\nDone.")
