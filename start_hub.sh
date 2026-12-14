#!/bin/bash
# Starts the music hub when the desktop loads, and restarts it if it crashes.
# "Close hub" and Esc close it properly, so it stays closed.

cd /home/rufus/music_console || exit 1

# Keep the log file small (last 500 lines only)
if [ -f hub.log ]; then
    tail -n 500 hub.log > hub.log.tmp && mv hub.log.tmp hub.log
fi

sleep 5    # give the desktop, sound and Bluetooth a moment to start

echo "$(date) starting hub" >> hub.log
until python3 hub.py >> hub.log 2>&1; do
    echo "$(date) hub stopped unexpectedly - restarting in 3 seconds" >> hub.log
    sleep 3
done
echo "$(date) hub closed" >> hub.log
