#!/bin/bash
# Lets the music hub turn the screen brightness down at night.
# Run once with:  sudo bash ~/music_console/setup_dimming.sh

RULE='SUBSYSTEM=="backlight", ACTION=="add", RUN+="/bin/chmod 0666 /sys/class/backlight/%k/brightness"'
echo "$RULE" > /etc/udev/rules.d/99-music-hub-backlight.rules     # keeps working after restarts

found=0
for b in /sys/class/backlight/*; do
    [ -e "$b/brightness" ] || continue
    chmod 0666 "$b/brightness"                                     # works straight away too
    echo "Found the screen brightness control: $(basename "$b") (max $(cat "$b/max_brightness"))"
    found=1
done
if [ "$found" = 0 ]; then
    echo "No brightness control found - the hub will darken the picture instead."
fi
echo "DIMMING SET UP"
