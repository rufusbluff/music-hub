# Music Hub

A touchscreen radio, Spotify player and alarm clock built on a Raspberry Pi. I designed it as a finished product for someone else to use every day, with no phone or computer needed once it's set up, and I wrote a user manual to go with it.

![Night screen](night-screen.jpg)

## What it does

- **Live radio** from a row of station logos, showing the song that's playing when the station sends it.
- **Save a song you hear:** tap **+** and the hub finds the track on Spotify and adds it to a playlist of your choice.
- **Spotify:** playlists, albums, search with an on-screen keyboard, queueing, shuffle and repeat.
- **Up to five alarms**, waking you with a soft tone, a radio station or a Spotify playlist. The screen glows like a sunrise and the volume rises over about 20 seconds.
- **Day and night screens:** a spinning vinyl record by day; a night sky with tonight's moon phase, the weather and a large clock by night. The screen dims itself from 22:00 to 07:00.
- **Wi-Fi and Bluetooth set-up** entirely from the touchscreen, including pairing speakers and headphones.

![Radio screen](radio-screen.jpg)

## Designed to keep working when things go wrong

An alarm clock that fails silently isn't much use, so I designed for failure:

- If a Spotify alarm hasn't started playing within 15 seconds, a backup sound plays instead.
- The clock and alarms keep working without Wi-Fi.
- If the interface crashes back to the Raspberry Pi desktop, the hub restarts itself.
- Buttons fade after 20 seconds of inactivity, and the first tap only brings them back, so nothing gets pressed by accident.
- Power off and closing the hub are menu options with a confirmation step, so they can't happen by accident.

## Hardware and software

- Raspberry Pi 5 with the Raspberry Pi Touch Display 2 (1280×720)
- Raspberry Pi OS, with the app written in Python using Kivy
- Spotify playback through a local Spotify Connect service; Spotify Web API for playlists and search
- Live weather from Open-Meteo; BBC "now playing" information for BBC stations
- Wi-Fi and Bluetooth controlled from the app through `nmcli` and `bluetoothctl`

## How I built it

I wrote the code together with an AI coding assistant. I decided what it should do, worked through the code with the assistant, and tested every version on the real hardware, finding faults and checking the fixes until it worked reliably.

## Files

| File | Purpose |
| --- | --- |
| `hub.py` | The whole app: screens, radio, Spotify, alarms and settings |
| `start_hub.sh` | Starts the hub when the desktop loads and restarts it if it crashes |
| `musichub.desktop` | Autostart entry that runs `start_hub.sh` |
| `setup_dimming.sh` | One-off set-up so the app can dim the screen at night |
| `make_all_tones.py` | Generates the alarm tones as WAV files |
| `test_stations.py` | Checks that each radio stream is reachable |
| `settings.example.json` | Example settings: stations, alarm, volume and dimming times |

Fonts, station logos and the Spotify connection service aren't included, because they belong to other people.
- Bluetooth or wired speaker
