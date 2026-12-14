# ============================================================
#  MUSIC HUB - Vinyl by day, Night sky by night
#  Raspberry Pi 5 + Touch Display 2, Kivy
# ============================================================

# --- Kivy settings: must come before the other Kivy imports ---
from kivy.config import Config
Config.remove_option("input", "%(name)s")                 # stop double touch readings
Config.set("input", "mouse", "mouse,disable_multitouch")
Config.set("graphics", "fullscreen", "auto")              # fill the whole screen

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics.texture import Texture
from kivy.core.image import Image as CoreImage
from kivy.core.text import LabelBase
from kivy.graphics import StencilPop, StencilPush, StencilUnUse, StencilUse
from kivy.graphics import (Color, Ellipse, Line, Mesh, PopMatrix, PushMatrix, Rectangle,
                           Rotate, RoundedRectangle, Translate, Triangle, InstructionGroup)
from kivy.properties import (BooleanProperty, ListProperty, NumericProperty, ObjectProperty,
                             StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.utils import escape_markup
from kivy.uix.scrollview import ScrollView
from kivy.uix.recycleview import RecycleView
from kivy.uix.recycleboxlayout import RecycleBoxLayout
from kivy.uix.screenmanager import FadeTransition, Screen, ScreenManager
from kivy.uix.slider import Slider
from kivy.uix.stencilview import StencilView
from kivy.uix.widget import Widget
from datetime import datetime, timedelta, timezone
import base64
import glob
import hashlib
import http.server
import secrets
import shutil
import tempfile
import urllib.error
import urllib.parse
import json
import colorsys
import math
import re
import os
import random
import socket
import threading
import urllib.request
import subprocess
from time import monotonic
import time as time_module

try:
    import ephem                    # exact moon phase (sudo apt install python3-ephem)
except ImportError:
    ephem = None

# --- Files ---
FOLDER = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(FOLDER, "settings.json")
TONE_FOLDER = os.path.join(FOLDER, "tones")
BACKUP_SOUND = "/usr/share/sounds/alsa/Front_Center.wav"

# --- Behaviour ---
SNOOZE_MINUTES = 9
FADE_IN_SECONDS = 60                # alarm gets louder over this long
START_VOLUME = 5                    # alarm starts at this volume (%)
SLEEP_CHOICES = [0, 15, 30, 60]     # sleep timer options in minutes (0 = off)
SPIN_SPEED = 120                    # record speed in degrees per second
SCENE_FADE = 0.6                    # seconds for the fade between screens

TONES = [("harp.wav", "Harp"), ("guitar.wav", "Guitar"), ("singing_bowl.wav", "Singing bowl"),
         ("ocean.wav", "Ocean"), ("chime.wav", "Chime"), ("marimba.wav", "Marimba"),
         ("rise.wav", "Rise"), ("classic.wav", "Classic beeps"),
         ("bridge_alert.wav", "Bridge alert"), ("teleporter.wav", "Teleporter"),
         ("computer.wav", "Computer")]

DEFAULT_SETTINGS = {
    "alarm_time": "07:30",
    "alarm_on": True,
    "alarm_tone": "harp.wav",
    "volume": 60,
    "alarm_volume": 75,              # how loud the alarm fades up to (its own level)
    "brightness": 100,               # normal screen brightness, % (night dimming is separate)
    "night_starts": "18:00",
    "day_starts": "07:00",
    "dim_starts": "22:00",
    "dim_ends": "07:00",
    "last_station": "BBC Radio 2",
    "stations": {
        "BBC Radio 1": "https://lsn.lv/bbcradio.m3u8?station=bbc_radio_one&bitrate=320000",
        "BBC Radio 2": "https://lsn.lv/bbcradio.m3u8?station=bbc_radio_two&bitrate=320000",
        "Radio X": "http://ice-the.musicradio.com/RadioXUKMP3",
        "Rinse FM": "https://admin.stream.rinse.fm/proxy/rinse_uk/stream",
        "Classic FM": "http://ice-the.musicradio.com/ClassicFMMP3",
        "Heart": "http://ice-the.musicradio.com/HeartLondonMP3",
        "Radio Paradise": "https://stream.radioparadise.com/mp3-192",
    },
}


def rgb(hex_colour, alpha=1.0):
    h = hex_colour.lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)] + [alpha]


# Each station's record label: initials and colour
STATION_STYLE = {
    "BBC Radio 1": ("R1", "#378add"), "BBC Radio 2": ("R2", "#d4537e"),
    "Radio X": ("X", "#7f77dd"), "Rinse FM": ("RF", "#1d9e75"),
    "Classic FM": ("CF", "#ba7517"), "Heart": ("H", "#e24b4a"),
    "Radio Paradise": ("RP", "#639922"),
}
SPARE_COLOURS = ["#d85a30", "#5dcaa5", "#ed93b1", "#85b7eb", "#97c459"]

# --- Colours ---
VINYL_BG = rgb("#18181b")
PANEL = rgb("#26262b")
TEXT = rgb("#f1efe8")
TEXT_DIM = rgb("#8a8a90")
GREEN = rgb("#1d9e75")
NIGHT_PANEL = rgb("#121c42")
NIGHT_TEXT = rgb("#e6ecff")
NIGHT_DIM = rgb("#8fa0d8")
STOP_RED = rgb("#d85a30")
SNOOZE_BLUE = rgb("#378add")


def station_style(name, index):
    if name in STATION_STYLE:
        initials, colour = STATION_STYLE[name]
    else:
        initials = "".join(word[0] for word in name.split()[:2]).upper()
        colour = SPARE_COLOURS[index % len(SPARE_COLOURS)]
    return initials, rgb(colour)


# --- Station logos (your own files in the "logos" folder) ---
LOGO_FOLDER = os.path.join(FOLDER, "logos")
LOGO_TYPES = (".png", ".jpg", ".jpeg")
_logo_cache = {}


def _simple(text):
    return "".join(ch for ch in text.lower() if ch.isalnum())


def find_logo_file(station):
    """Finds the logo for a station, e.g. 'Classic FM.png' or 'classic_fm_logo.png'."""
    try:
        files = sorted(os.listdir(LOGO_FOLDER))
    except OSError:
        return None
    want = _simple(station)
    short = want.replace("bbc", "")
    close = None
    for file in files:
        base, ext = os.path.splitext(file)
        if ext.lower() not in LOGO_TYPES:
            continue
        name = _simple(base)
        path = os.path.join(LOGO_FOLDER, file)
        if name == want:
            return path
        if close is None and (want in name or (len(short) >= 5 and short in name)):
            close = path
    return close


def logo_look(texture):
    """Works out whether a logo has its own solid background, and which label
    colour (light or dark) will keep it readable."""
    data = texture.pixels
    count = len(data) // 4
    step = max(1, count // 5000)
    seen = solid = counted = 0
    total = 0.0
    for i in range(0, count, step):
        o = i * 4
        seen += 1
        if data[o + 3] >= 250:
            solid += 1
        if data[o + 3] >= 128:
            total += (0.299 * data[o] + 0.587 * data[o + 1] + 0.114 * data[o + 2]) / 255
            counted += 1
    if solid / max(1, seen) > 0.97:                       # e.g. a JPG with a white square
        return {"solid": True, "background": [data[0] / 255, data[1] / 255, data[2] / 255, 1]}
    bright = counted and total / counted > 0.7
    return {"solid": False, "background": rgb("#1c1c20") if bright else rgb("#f1efe8")}


def load_logo(station):
    if station in _logo_cache:
        return _logo_cache[station]
    info = None
    path = find_logo_file(station)
    if path:
        try:
            texture = CoreImage(path).texture
            info = {"texture": texture}
            info.update(logo_look(texture))
            print("Logo for {}: {}".format(station, os.path.basename(path)))
        except Exception as error:                        # a damaged or unusual file
            print("Couldn't use logo {}: {}".format(path, error))
    _logo_cache[station] = info
    return info


def add_logo(group, logo, cx, cy, diameter):
    """Draws a logo on a round record label, trimmed to the circle."""
    tw, th = logo["texture"].size
    aspect = tw / th
    across = diameter * (0.96 if logo["solid"] else 0.9)  # corner to corner, so it fits the circle
    h = across / math.sqrt(aspect * aspect + 1)
    w = aspect * h
    circle = dict(pos=(cx - diameter / 2, cy - diameter / 2), size=(diameter, diameter))
    group.add(Color(*logo["background"]))
    group.add(Ellipse(**circle))
    group.add(StencilPush())
    group.add(Ellipse(**circle))
    group.add(StencilUse())
    group.add(Color(1, 1, 1, 1))
    group.add(Rectangle(texture=logo["texture"], pos=(cx - w / 2, cy - h / 2), size=(w, h)))
    group.add(StencilUnUse())
    group.add(Ellipse(**circle))
    group.add(StencilPop())


def load_settings():
    try:
        with open(SETTINGS_FILE, "r") as file:
            settings = json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        settings = {}
    for key, value in DEFAULT_SETTINGS.items():
        settings.setdefault(key, value)
    if settings["last_station"] not in settings["stations"]:
        settings["last_station"] = next(iter(settings["stations"]))
    return settings


def save_settings(settings):
    with open(SETTINGS_FILE, "w") as file:
        json.dump(settings, file, indent=2)


def set_system_volume(percent):
    """Sets the speaker volume through the Pi's sound system."""
    try:
        subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@",
                        "{:.2f}".format(max(0, min(100, percent)) / 100)],
                       timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


def moon_phase(now_utc):
    """0 = new moon, 0.25 = first quarter, 0.5 = full, 0.75 = last quarter."""
    if ephem is not None:
        date = ephem.Date(now_utc)
        previous_new = ephem.previous_new_moon(date)
        next_new = ephem.next_new_moon(date)
        return (date - previous_new) / (next_new - previous_new)
    days = (now_utc - datetime(2000, 1, 6, 18, 14)).total_seconds() / 86400
    return (days / 29.530589) % 1


def phase_name(p):
    if p < 0.03 or p > 0.97:
        return "New moon"
    if p < 0.22:
        return "Waxing crescent"
    if p < 0.28:
        return "First quarter"
    if p < 0.47:
        return "Waxing gibbous"
    if p < 0.53:
        return "Full moon"
    if p < 0.72:
        return "Waning gibbous"
    if p < 0.78:
        return "Last quarter"
    return "Waning crescent"


# ============================================================
#  Sky maths: the sun, planets, and the detailed moon picture
# ============================================================
HOME_LAT = 51.5072          # London
HOME_LON = -0.1276
DIM_LEVEL = 0.2             # backlight at night (fraction of full brightness)
BRIGHT_SECONDS = 30         # how long a tap brightens the dimmed screen


def sun_altitude(now_utc):
    """Height of the sun above the horizon in degrees (negative = below)."""
    if ephem is not None:
        home = ephem.Observer()
        home.lat, home.lon = str(HOME_LAT), str(HOME_LON)
        home.date = ephem.Date(now_utc)
        home.pressure = 0                         # no refraction, simpler twilight maths
        return math.degrees(float(ephem.Sun(home).alt))
    # Fallback: a good approximation without PyEphem
    n = now_utc.timetuple().tm_yday
    decl = math.radians(-23.44 * math.cos(2 * math.pi / 365 * (n + 10)))
    b = 2 * math.pi * (n - 81) / 364
    eot = 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)   # minutes
    minutes = now_utc.hour * 60 + now_utc.minute + now_utc.second / 60
    hour_angle = math.radians((minutes + 4 * HOME_LON + eot) / 4 - 180)
    lat = math.radians(HOME_LAT)
    return math.degrees(math.asin(math.sin(lat) * math.sin(decl) +
                                  math.cos(lat) * math.cos(decl) * math.cos(hour_angle)))


def mix_colour(a, b, t):
    t = max(0.0, min(1.0, t))
    return [a[i] + (b[i] - a[i]) * t for i in range(3)] + [1.0]


def sky_from_sun(alt):
    """Sky colour through sunset, the three twilights and full night."""
    if alt > 0:
        return rgb("#3a5a9a")
    if alt > -6:                                   # civil twilight
        return mix_colour(rgb("#3a4a86"), rgb("#2a2f5e"), -alt / 6)
    if alt > -12:                                  # nautical twilight
        return mix_colour(rgb("#2a2f5e"), rgb("#161d4a"), (-alt - 6) / 6)
    if alt > -18:                                  # astronomical twilight
        return mix_colour(rgb("#161d4a"), rgb("#0a1230"), (-alt - 12) / 6)
    return rgb("#0a1230")


def star_level(alt):
    """How visible the stars are: faint in twilight, full once it's dark."""
    return 0.25 + 0.75 * max(0.0, min(1.0, (-alt - 6) / 6))


PLANETS = [("Venus", "#fffbe8", 3.2), ("Jupiter", "#fff3d6", 2.8),
           ("Mars", "#ffb08a", 2.3), ("Saturn", "#f3e2b0", 2.3)]


def visible_planets(now_utc):
    """Planets really above the horizon, as (name, colour, size, x, y) screen fractions.
    The screen is treated as a window facing south: east on the left, west on the right."""
    if ephem is None:
        return []
    home = ephem.Observer()
    home.lat, home.lon = str(HOME_LAT), str(HOME_LON)
    home.date = ephem.Date(now_utc)
    found = []
    for name, colour, size in PLANETS:
        body = getattr(ephem, name)(home)
        alt = math.degrees(float(body.alt))
        az = math.degrees(float(body.az))
        if alt < 5 or not 90 <= az <= 270:
            continue
        x = 0.03 + 0.94 * (az - 90) / 180
        y = 0.32 + 0.62 * min(alt, 70) / 70
        if x < 0.46 and y > 0.38:                 # behind the clock, date and weather: leave it out
            continue
        if x > 0.76 and y > 0.62:                 # behind the moon
            continue
        found.append((name, colour, size, x, y))
    return found


# --- The detailed moon ---
# Seas (maria): latitude, longitude, radius in degrees, as seen from Earth
MARIA = [(20, -55, 22), (0, -50, 17), (36, -45, 14), (-5, -38, 10), (33, -16, 19),
         (28, 17, 11), (8.5, 31, 14), (17, 59, 9), (-8, 51, 13), (-15, 35, 6.5),
         (-21, -17, 12), (-24, -39, 7), (56, -30, 6), (57, -5, 6.5), (56, 20, 6),
         (58, 40, 5), (13, 4, 5), (-10, -23, 6.5), (7, -31, 6), (-2, 15, 4)]
DARK_CRATERS = [(51.6, -9.3, 1.8), (-5, -68, 3.2)]                 # Plato, Grimaldi
BRIGHT_CRATERS = [(-43, -11, 1.5, 1.5), (9.6, -20, 1.6, 1.3),      # Tycho, Copernicus
                  (8, -38, 1.0, 1.25), (24, -47, 0.9, 1.6),        # Kepler, Aristarchus
                  (16, 47, 0.7, 1.3)]                              # Proclus
MOON_PIXELS = 128


def _unit(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    return (math.cos(la) * math.sin(lo), math.sin(la), math.cos(la) * math.cos(lo))


def _hash(a, b):
    return (math.sin(a * 12.9898 + b * 78.233) * 43758.5453) % 1.0


def _smooth_noise(x, y):
    xi, yi = math.floor(x), math.floor(y)
    xf, yf = x - xi, y - yi
    sx, sy = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf)
    a, b = _hash(xi, yi), _hash(xi + 1, yi)
    c, d = _hash(xi, yi + 1), _hash(xi + 1, yi + 1)
    return a + (b - a) * sx + (c - a) * sy + (a - b - c + d) * sx * sy


MOON_GLOW_REACH = 4.2      # the glow picture spans this many moon-radii each way
_MOON_GLOW = None


def moon_glow_texture(size=160):
    """Soft moonlight fading smoothly outwards, plus a very faint thin halo ring
    (like the ring you see round the moon on frosty nights). Made once."""
    global _MOON_GLOW
    if _MOON_GLOW is not None:
        return _MOON_GLOW
    warm, cool = (245, 242, 222), (220, 228, 255)
    data = bytearray(size * size * 4)
    half = size / 2.0
    for j in range(size):
        for i in range(size):
            d = math.hypot(i + 0.5 - half, j + 0.5 - half) / half * MOON_GLOW_REACH
            glow = 0.2 * math.exp(-max(0.0, d - 1.0) * 1.35) if d < MOON_GLOW_REACH else 0.0
            ring = 0.06 * math.exp(-((d - 3.3) / 0.17) ** 2)
            a = min(1.0, glow + ring)
            mix = ring / a if a > 0 else 0
            o = (j * size + i) * 4
            for c in range(3):
                data[o + c] = int(warm[c] * (1 - mix) + cool[c] * mix)
            data[o + 3] = int(a * 255)
    texture = Texture.create(size=(size, size), colorfmt="rgba")
    texture.blit_buffer(bytes(data), colorfmt="rgba", bufferfmt="ubyte")
    _MOON_GLOW = texture
    return texture


def moon_surface(n=MOON_PIXELS):
    """Works out how light or dark each point of the moon's surface is (done once).
    Returns a list of (x, y, z, brightness) for every pixel inside the disc, or None outside."""
    maria = [(_unit(la, lo), la, lo, r, math.cos(math.radians(r * 1.15))) for la, lo, r in MARIA]
    tycho = _unit(-43, -11)
    cos70 = math.cos(math.radians(70))
    pixels = []
    for j in range(n):
        y = (j + 0.5) / n * 2 - 1                  # Kivy textures start at the bottom row
        for i in range(n):
            x = (i + 0.5) / n * 2 - 1
            r2 = x * x + y * y
            if r2 > 1:
                pixels.append(None)
                continue
            z = math.sqrt(1 - r2)
            lat = math.degrees(math.asin(y))
            lon = math.degrees(math.atan2(x, z))
            albedo, sea = 1.0, 0.0
            for (cx, cy, cz), mla, mlo, mr, cos_limit in maria:
                dot = x * cx + y * cy + z * cz
                if dot > cos_limit:                # inside (or near) this sea
                    d = math.degrees(math.acos(min(1.0, dot)))
                    bearing = math.atan2(lat - mla, (lon - mlo) * math.cos(math.radians(mla)))
                    edge = mr * (1 + 0.07 * math.sin(3 * bearing + mla) + 0.05 * math.sin(5 * bearing + mlo))
                    sea = max(sea, min(1.0, (edge * 1.15 - d) / (edge * 0.45)))
            albedo -= 0.34 * max(0.0, sea)
            for dla, dlo, dr in DARK_CRATERS:
                ux, uy, uz = _unit(dla, dlo)
                if x * ux + y * uy + z * uz > math.cos(math.radians(dr)):
                    albedo = min(albedo, 0.5)
            dot = x * tycho[0] + y * tycho[1] + z * tycho[2]
            if dot > cos70:                        # Tycho's bright rays
                d = math.degrees(math.acos(min(1.0, dot)))
                if d > 1.5:
                    bearing = math.atan2(lat + 43, (lon + 11) * math.cos(math.radians(43)))
                    ray = 0.0
                    for q in range(14):
                        angle = q * 0.449 + ((q * 37) % 7) * 0.05
                        gap = abs(((bearing - angle + math.pi * 3) % (math.pi * 2)) - math.pi)
                        ray = max(ray, 1 - gap / 0.05)
                    albedo += max(0.0, ray) * 0.09 * (1 - d / 70) ** 2
            for bla, blo, br, bv in BRIGHT_CRATERS:
                ux, uy, uz = _unit(bla, blo)
                dot = x * ux + y * uy + z * uz
                limit = math.cos(math.radians(br * 1.6))
                if dot > limit:
                    d = math.degrees(math.acos(min(1.0, dot)))
                    albedo = max(albedo, 1 + (bv - 1) * max(0.0, 1 - d / (br * 1.6)))
            texture = (_smooth_noise(lon * 0.35 + 50, lat * 0.35 + 50) * 0.5 +
                       _smooth_noise(lon * 1.1 + 9, lat * 1.1 + 9) * 0.3 +
                       _smooth_noise(lon * 3 + 3, lat * 3 + 3) * 0.2)
            albedo *= 0.86 + 0.2 * texture
            pixels.append((x, y, z, albedo))
    return pixels


def moon_picture(surface, phase):
    """Lights the moon's surface for a phase. Returns RGBA bytes for a Kivy texture.
    0 = new, 0.25 = first quarter (lit on the right from the UK), 0.5 = full."""
    e = 2 * math.pi * phase
    sx, sz = math.sin(e), -math.cos(e)
    earth_strength = 1.0 if abs(phase - 0.5) > 0.12 else 0.3
    out = bytearray(len(surface) * 4)
    for k, px in enumerate(surface):
        if px is None:
            continue
        x, y, z, albedo = px
        mu0 = x * sx + z * sz                      # how directly the sun shines on this point
        lit = min(1.25, 2 * mu0 / (mu0 + z + 1e-6)) if mu0 > 0 else 0.0
        lit *= max(0.0, min(1.0, (mu0 + 0.03) / 0.06))      # soft day/night line
        earth = 0.055 * (1 - min(1.0, max(0.0, mu0 * 12 + 0.5))) * earth_strength
        v = albedo * lit * 0.92 + albedo * earth
        o = k * 4
        out[o] = min(255, int(v * 244))
        out[o + 1] = min(255, int(v * 238))
        out[o + 2] = min(255, int(v * (300 if lit < 0.05 else 222)))   # earthshine is bluish
        out[o + 3] = 255
    return bytes(out)


def milky_way_points():
    """A soft scatter of faint stars sweeping up from the left, kept clear of the moon."""
    rnd = random.Random(5)
    points = []
    while len(points) < 420:
        t = rnd.random()
        cx = 70 + t * 380
        cy = 245 - t * 250 + math.sin(t * 4) * 14
        spread = (rnd.random() - 0.5) * (30 + rnd.random() * 38)
        x, y = cx + spread * 0.55, cy + spread * 0.8          # in a 600 x 338 picture, y down
        if math.hypot(x - 522, y - 67.6) < 28.7 * 2.4 or y > 240 or y < 2:
            continue
        points.append((x / 600, 1 - y / 338, rnd.random() * 0.6 + 0.2,
                       0.12 + rnd.random() * 0.28))
    return points


# ============================================================
#  Small reusable widgets
# ============================================================
class Pill(ButtonBehavior, Label):
    """A rounded button with text."""
    bg = ListProperty(PANEL)
    full_round = False                  # True = completely round ends, however tall

    def __init__(self, **kwargs):
        kwargs.setdefault("font_size", "18sp")
        kwargs.setdefault("bold", True)
        super().__init__(**kwargs)
        with self.canvas.before:
            self._colour = Color(*self.bg)
            self._shape = RoundedRectangle(radius=[20])
        self.bind(pos=self._redraw, size=self._redraw, bg=self._redraw, state=self._redraw)

    def _redraw(self, *args):
        self._shape.pos = self.pos
        self._shape.size = self.size
        self._shape.radius = [self.height / 2 if self.full_round else min(self.height / 2, 30)]
        shade = 0.75 if self.state == "down" else 1.0
        r, g, b, a = self.bg
        self._colour.rgba = (r * shade, g * shade, b * shade, a)


class TapLabel(ButtonBehavior, Label):
    """Text you can tap (used for the clock)."""


class IconButton(ButtonBehavior, Widget):
    """A round button with a drawn play / pause / prev / next symbol."""
    icon = StringProperty("play")
    bg = ListProperty(PANEL)
    fg = ListProperty(TEXT)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self.draw, size=self.draw, icon=self.draw, bg=self.draw,
                  fg=self.draw, state=self.draw)

    def draw(self, *args):
        self.canvas.clear()
        d = min(self.width, self.height)
        cx, cy = self.center
        s = d * 0.17
        shade = 0.75 if self.state == "down" else 1.0
        r, g, b, a = self.bg
        with self.canvas:
            Color(r * shade, g * shade, b * shade, a)
            Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d))
            ring = getattr(self, "ring", None)
            if ring is not None:                   # outlined button (vinyl screen)
                Color(ring[0], ring[1], ring[2], ring[3] * (0.6 if self.state == "down" else 1))
                Line(circle=(cx, cy, d / 2 - 1.5), width=1.5)
            Color(*self.fg)
            if self.icon == "play":
                Triangle(points=[cx - s * 0.7, cy - s, cx - s * 0.7, cy + s, cx + s, cy])
            elif self.icon == "pause":
                Rectangle(pos=(cx - s * 0.8, cy - s), size=(s * 0.55, s * 2))
                Rectangle(pos=(cx + s * 0.25, cy - s), size=(s * 0.55, s * 2))
            elif self.icon == "next":
                Triangle(points=[cx - s, cy - s, cx - s, cy + s, cx + s * 0.4, cy])
                Rectangle(pos=(cx + s * 0.45, cy - s), size=(s * 0.3, s * 2))
            elif self.icon == "prev":
                Triangle(points=[cx + s, cy - s, cx + s, cy + s, cx - s * 0.4, cy])
                Rectangle(pos=(cx - s * 0.75, cy - s), size=(s * 0.3, s * 2))
            elif self.icon == "shuffle":           # two fine crossing curves, open arrow tips
                w = max(1.2, d * 0.02)
                for sign in (1, -1):
                    y0, y1 = cy - sign * s * 0.7, cy + sign * s * 0.7
                    Line(bezier=[cx - s * 1.25, y0, cx - s * 0.2, y0, cx + s * 0.1, y1,
                                 cx + s * 1.2, y1], width=w, cap="round")
                    tx = cx + s * 1.25
                    Line(points=[tx - s * 0.42, y1 + s * 0.36, tx, y1, tx - s * 0.42, y1 - s * 0.36],
                         width=w, cap="round", joint="round")
            elif self.icon in ("repeat", "repeat_one"):   # a fine loop with an open arrow
                w = max(1.2, d * 0.02)
                Line(rounded_rectangle=(cx - s * 1.15, cy - s * 0.7, s * 2.3, s * 1.4, s * 0.5),
                     width=w)
                tx, ty = cx + s * 0.3, cy + s * 0.7
                Line(points=[tx - s * 0.36, ty + s * 0.36, tx, ty, tx - s * 0.36, ty - s * 0.36],
                     width=w, cap="round", joint="round")
                if self.icon == "repeat_one":
                    Rectangle(pos=(cx - w, cy - s * 0.35), size=(w * 2, s * 0.7))
            if getattr(self, "dot", False):        # "on" dot under the icon
                dot_colour = getattr(self, "dot_colour", None)
                if dot_colour is not None:
                    Color(*dot_colour)
                Ellipse(pos=(cx - 2.5, cy - s * 2.0 - 2.5), size=(5, 5))
                Color(*self.fg)
            mark = getattr(self, "mark", None)
            if mark == "sparkle":                  # a little four-point star, top right
                mx, my, m = cx + s * 1.5, cy + s * 1.2, s * 0.42
                Triangle(points=[mx, my + m, mx - m * 0.28, my, mx + m * 0.28, my])
                Triangle(points=[mx, my - m, mx - m * 0.28, my, mx + m * 0.28, my])
                Triangle(points=[mx - m, my, mx, my + m * 0.28, mx, my - m * 0.28])
                Triangle(points=[mx + m, my, mx, my + m * 0.28, mx, my - m * 0.28])
            elif mark == "one":                    # a tiny 1 in the middle of the loop
                w1 = max(1.5, d * 0.03)
                Line(points=[cx - s * 0.18, cy + s * 0.2, cx + s * 0.05, cy + s * 0.38,
                             cx + s * 0.05, cy - s * 0.38], width=w1, cap="round", joint="round")
            if self.icon == "plus":
                w = max(2, d * 0.06)
                Rectangle(pos=(cx - w / 2, cy - s * 1.1), size=(w, s * 2.2))
                Rectangle(pos=(cx - s * 1.1, cy - w / 2), size=(s * 2.2, w))
            elif self.icon == "check":
                w = max(2, d * 0.05)
                Line(points=[cx - s * 1.0, cy, cx - s * 0.3, cy - s * 0.75, cx + s * 1.1, cy + s * 0.8],
                     width=w, cap="round", joint="round")
            elif self.icon == "search":
                w = max(1.5, d * 0.05)
                Line(circle=(cx - s * 0.25, cy + s * 0.25, s * 0.8), width=w)
                Line(points=[cx + s * 0.33, cy - s * 0.33, cx + s * 1.05, cy - s * 1.05],
                     width=w * 1.2, cap="round")
            elif self.icon == "cross":
                w = max(1.5, d * 0.05)
                Line(points=[cx - s * 0.8, cy - s * 0.8, cx + s * 0.8, cy + s * 0.8], width=w, cap="round")
                Line(points=[cx - s * 0.8, cy + s * 0.8, cx + s * 0.8, cy - s * 0.8], width=w, cap="round")
            elif self.icon == "dots":               # settings: three quiet dots
                r = max(2.2, d * 0.05)
                gap = r * 3.4
                for i in (-1, 0, 1):
                    Ellipse(pos=(cx + i * gap - r, cy - r), size=(r * 2, r * 2))
            elif self.icon == "gear":
                w = max(1.5, d * 0.045)
                Line(circle=(cx, cy, s * 0.95), width=w)
                for i in range(8):                  # the teeth
                    a = math.radians(i * 45)
                    Line(points=[cx + math.cos(a) * s * 1.05, cy + math.sin(a) * s * 1.05,
                                 cx + math.cos(a) * s * 1.55, cy + math.sin(a) * s * 1.55],
                         width=w * 1.3, cap="square")
                Line(circle=(cx, cy, s * 0.35), width=w * 0.8)


SPOTIFY_ICON_FILE = os.path.join(LOGO_FOLDER, "spotify.png")
SPOTIFY_RECORD = "__spotify__"            # the turntable's "station" while Spotify plays


class SpotifyButton(ButtonBehavior, Widget):
    """A round black button with Spotify's own icon (logos/spotify.png) in the middle.
    Spotify's rules: the green icon only on black or white, not stretched, and clear
    space around it of half its height - so the icon is half the circle's width.
    Without the file it falls back to a green circle that says Spotify."""
    _texture = None
    _tried = False

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.word = Label(text="Spotify", bold=True, font_size="13sp", color=TEXT)
        self.add_widget(self.word)
        self.bind(pos=self.draw, size=self.draw, state=self.draw)

    @classmethod
    def icon(cls):
        if not cls._tried:
            cls._tried = True
            if os.path.exists(SPOTIFY_ICON_FILE):
                try:
                    cls._texture = CoreImage(SPOTIFY_ICON_FILE).texture
                except Exception as error:
                    print("Couldn't load the Spotify icon:", error)
        return cls._texture

    def draw(self, *args):
        self.canvas.before.clear()
        d = min(self.width, self.height)
        cx, cy = self.center
        texture = self.icon()
        shade = 0.7 if self.state == "down" else 1.0
        with self.canvas.before:
            if texture is not None:
                Color(0, 0, 0, 1)
                Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d))
                if self.state == "down":
                    Color(1, 1, 1, 0.15)
                    Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d))
                side = d * 0.5
                tw, th = texture.size
                scale = side / max(tw, th)            # keep its shape, never stretch it
                w, h = tw * scale, th * scale
                Color(1, 1, 1, 1)
                Rectangle(texture=texture, pos=(cx - w / 2, cy - h / 2), size=(w, h))
            else:
                r, g, b, a = SPOTIFY_GREEN
                Color(r * shade, g * shade, b * shade, a)
                Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d))
        self.word.opacity = 0 if texture is not None else 1
        self.word.font_size = d * 0.2
        self.word.size = self.size
        self.word.pos = self.pos


def left_label(**kwargs):
    """A label whose text lines up on the left."""
    label = Label(halign="left", valign="middle", **kwargs)
    label.bind(size=label.setter("text_size"))
    return label


# ============================================================
#  Vinyl pieces
# ============================================================
class SpinningRecord(Widget):
    """The big record. Everything drawn on it (including its label) turns."""
    angle = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.colour = rgb("#d4537e")
        self.station = None
        # The record is drawn around the point (0, 0). One Translate moves it to its
        # place and the Rotate turns it around (0, 0), so it always spins on the spot.
        with self.canvas.before:
            PushMatrix()
            self._move = Translate(0, 0)
            self._rotate = Rotate(angle=0, axis=(0, 0, 1), origin=(0, 0))
        self._art = InstructionGroup()
        self.canvas.add(self._art)
        self.label = Label(bold=True, halign="center", valign="middle",
                           color=(0.12, 0.05, 0.08, 0.9))
        self.add_widget(self.label)
        self.cover = None                         # album art for the Spotify record
        self._still = InstructionGroup()          # moved into place but never turned
        with self.canvas.after:
            PopMatrix()
            PushMatrix()
            self._move_still = Translate(0, 0)
        self.canvas.after.add(self._still)
        self.canvas.after.add(PopMatrix())
        self.bind(pos=self._turn, size=self.draw, angle=self._turn)

    def _turn(self, *args):
        cx, cy = self.center
        self._move.xy = (cx, cy)                  # the record's middle, every time
        self._move_still.xy = (cx, cy)
        self._rotate.angle = -self.angle          # clockwise, like a real record

    def set_cover(self, texture):
        self.cover = texture
        if self.station == SPOTIFY_RECORD:
            self.draw()

    def set_station(self, name, colour):
        self.station = name
        self.colour = colour
        if name == SPOTIFY_RECORD:
            self.label.text = ""
            self.draw()
            return
        words = name.upper().split(" ", 1)
        if len(words) == 2 and len(name) > 8:
            self.label.text = words[0] + "\n" + words[1]
        else:
            self.label.text = name.upper()
        self.draw()

    def draw(self, *args):
        d = min(self.width, self.height)
        cx, cy = 0, 0                             # drawn around (0, 0): see __init__
        self._turn()
        self._art.clear()
        self._art.add(Color(*rgb("#0b0b0d")))
        self._art.add(Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d)))
        for i, fraction in enumerate((0.46, 0.42, 0.38, 0.34, 0.30, 0.26)):
            self._art.add(Color(*rgb("#1c1c20" if i % 2 == 0 else "#151518")))
            self._art.add(Line(circle=(cx, cy, d * fraction), width=1))
        # a little white mark so you can see it turning
        self._art.add(Color(1, 1, 1, 0.08))
        self._art.add(Line(circle=(cx, cy, d * 0.4, 20, 50), width=2))
        self._still.clear()
        if self.station == SPOTIFY_RECORD:
            # The album cover is the label (it turns with the record, like a picture disc)
            r = d * 0.2
            if self.cover is not None:
                self._art.add(Color(1, 1, 1, 1))
                self._art.add(Ellipse(texture=self.cover, pos=(cx - r, cy - r), size=(r * 2, r * 2)))
            else:
                self._art.add(Color(*rgb("#3a3a3f")))
                self._art.add(Ellipse(pos=(cx - r, cy - r), size=(r * 2, r * 2)))
            self._art.add(Color(0, 0, 0, 0.35))
            self._art.add(Line(circle=(cx, cy, r), width=1.5))
            # The black centre dot with Spotify's icon stays upright (Spotify's rules:
            # no rotating, green only on black, clear space of half its height)
            dot = d * 0.055
            self._still.add(Color(0, 0, 0, 1))
            self._still.add(Ellipse(pos=(cx - dot, cy - dot), size=(dot * 2, dot * 2)))
            icon = SpotifyButton.icon()
            if icon is not None:
                tw, th = icon.size
                scale = dot / max(tw, th)          # icon = half the dot's width
                w, h = tw * scale, th * scale
                self._still.add(Color(1, 1, 1, 1))
                self._still.add(Rectangle(texture=icon, pos=(cx - w / 2, cy - h / 2), size=(w, h)))
            self.label.opacity = 0
            return
        logo = load_logo(self.station) if self.station else None
        self._art.add(Color(*self.colour))
        if logo:
            self._art.add(Ellipse(pos=(cx - d * 0.2, cy - d * 0.2), size=(d * 0.4, d * 0.4)))
            add_logo(self._art, logo, cx, cy, d * 0.375)    # the logo turns with the record
        else:
            self._art.add(Ellipse(pos=(cx - d * 0.17, cy - d * 0.17), size=(d * 0.34, d * 0.34)))
            self._art.add(Color(*rgb("#d3d1c7")))           # spindle hole (not over a logo)
            self._art.add(Ellipse(pos=(cx - 4, cy - 4), size=(8, 8)))
        self.label.opacity = 0 if logo else 1
        self.label.size = (d * 0.3, d * 0.3)
        self.label.center = (cx, cy - d * 0.06)
        self.label.font_size = d * 0.045
        self.label.text_size = self.label.size


def _turn_point(point, pivot, degrees):
    """Turns a point around a pivot (anticlockwise for positive degrees)."""
    a = math.radians(degrees)
    dx, dy = point[0] - pivot[0], point[1] - pivot[1]
    return (pivot[0] + dx * math.cos(a) - dy * math.sin(a),
            pivot[1] + dx * math.sin(a) + dy * math.cos(a))


class Turntable(Widget):
    """A wooden turntable: platter with strobe dots, the spinning record, a tonearm
    with a counterweight and lift lever, and a power light. Swaps records with an animation."""
    arm_lift = NumericProperty(1.0)     # 0 = needle on the record, 1 = lifted off to the side
    rec_slide = NumericProperty(0.0)    # 0 = on the platter, -1 = slid off, +1 = arriving

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.playing = False
        self.busy = False
        self.pending = None
        self.square = (0, 0, 100)
        self._art = InstructionGroup()
        self.canvas.add(self._art)
        self.record = SpinningRecord(size_hint=(None, None))
        self.add_widget(self.record)
        self._arm = InstructionGroup()
        self.canvas.after.add(self._arm)
        self.bind(pos=self.layout, size=self.layout,
                  arm_lift=lambda *a: self.draw_arm(), rec_slide=lambda *a: self.place_record())
        Clock.schedule_interval(self.spin, 1 / 30)

    def spin(self, dt):
        if self.playing and not self.busy and self.arm_lift < 0.05:
            self.record.angle = (self.record.angle + SPIN_SPEED * dt) % 360
        if not self.busy:                          # make sure it sits right on the platter
            x0, y0, side = self.square
            cx, cy = self.record.center
            if (self.rec_slide != 0 or abs(cx - (x0 + side / 2)) > 0.5
                    or abs(cy - (y0 + side / 2)) > 0.5 or abs(self.record.width - side * 0.82) > 0.5):
                self.rec_slide = 0
                self.place_record()

    def set_playing(self, playing):
        if playing == self.playing:
            return
        self.playing = playing
        self.draw_arm()
        if not self.busy:
            Animation.cancel_all(self, "arm_lift")
            Animation(arm_lift=0 if playing else 1, d=0.45, t="in_out_sine").start(self)

    # --- Swapping records ---
    def swap_to(self, name, colour):
        if self.busy:
            self.pending = (name, colour)
            return
        self.busy = True
        Animation.cancel_all(self, "arm_lift")
        lift = Animation(arm_lift=1, d=0.45, t="in_out_sine")
        lift.bind(on_complete=lambda *a: self._slide_off(name, colour))
        lift.start(self)

    def _slide_off(self, name, colour):
        off = Animation(rec_slide=-1, d=0.5, t="in_cubic")
        off.bind(on_complete=lambda *a: self._slide_on(name, colour))
        off.start(self)

    def _slide_on(self, name, colour):
        self.record.set_station(name, colour)
        self.record.angle = 0
        self.rec_slide = 1
        on = Animation(rec_slide=0, d=0.6, t="out_cubic")
        on.bind(on_complete=lambda *a: self._lower_arm())
        on.start(self)

    def _lower_arm(self):
        if self.playing:
            down = Animation(arm_lift=0, d=0.45, t="in_out_sine")
            down.bind(on_complete=lambda *a: self._swap_done())
            down.start(self)
        else:
            self._swap_done()

    def _swap_done(self):
        self.busy = False
        self.rec_slide = 0
        self.place_record()
        if self.pending:
            name, colour = self.pending
            self.pending = None
            if name != self.record.station:
                self.swap_to(name, colour)

    # --- Drawing ---
    def layout(self, *args):
        side = min(self.width, self.height)
        x0 = self.x + (self.width - side) / 2
        y0 = self.y + (self.height - side) / 2
        self.square = (x0, y0, side)
        cx, cy = x0 + side / 2, y0 + side / 2
        art = self._art
        art.clear()
        # Wooden base with a little grain
        art.add(Color(*rgb("#3a2414")))
        art.add(RoundedRectangle(pos=(x0, y0), size=(side, side), radius=[side * 0.06]))
        art.add(Color(*rgb("#5a3a22")))
        art.add(RoundedRectangle(pos=(x0 + 2, y0 + 2), size=(side - 4, side - 4),
                                 radius=[side * 0.06]))
        art.add(Color(*rgb("#4a2e1a", 0.7)))
        for f, wobble in ((0.15, 0.02), (0.35, -0.025), (0.56, 0.03), (0.75, -0.02), (0.93, 0.015)):
            yy = y0 + side * f
            art.add(Line(bezier=[x0 + 4, yy, x0 + side * 0.35, yy + side * wobble,
                                 x0 + side * 0.65, yy - side * wobble, x0 + side - 4, yy],
                         width=0.8))
        # Platter and its strobe dots
        art.add(Color(*rgb("#2a2a2e")))
        p = side * 0.9
        art.add(Ellipse(pos=(cx - p / 2, cy - p / 2), size=(p, p)))
        art.add(Color(*rgb("#3a3a3f")))
        p = side * 0.88
        art.add(Ellipse(pos=(cx - p / 2, cy - p / 2), size=(p, p)))
        art.add(Color(*rgb("#9a9aa0")))
        dot = max(2, side * 0.009)
        for k in range(72):
            a = math.radians(k * 5)
            px, py = cx + math.cos(a) * side * 0.4275, cy + math.sin(a) * side * 0.4275
            art.add(Rectangle(pos=(px - dot / 2, py - dot / 2), size=(dot, dot)))
        # Power light (bottom right)
        self._led = Color(*rgb("#e24b4a" if self.playing else "#3a2414"))
        art.add(self._led)
        led = side * 0.026
        art.add(Ellipse(pos=(x0 + side * 0.945 - led / 2, y0 + side * 0.06 - led / 2),
                        size=(led, led)))
        self.place_record()
        self.draw_arm()

    def place_record(self, *args):
        x0, y0, side = self.square
        s = self.rec_slide
        if s < 0:                                   # sliding off, up and to the left
            dx, dy = -0.6 * side * -s, 0.45 * side * -s
        else:                                       # arriving from the sleeves (bottom right)
            dx, dy = 0.7 * side * s, -0.8 * side * s
        r = side * 0.82 * (1 - 0.3 * abs(s))
        self.record.size = (r, r)
        self.record.center = (x0 + side / 2 + dx, y0 + side / 2 + dy)
        self.record.opacity = 1 - abs(s)
        self.record.draw()

    def draw_arm(self):
        x0, y0, side = self.square
        if hasattr(self, "_led"):
            self._led.rgba = rgb("#e24b4a" if self.playing else "#3a2414")
        pivot = (x0 + side * 0.88, y0 + side * 0.88)
        turn = 20 * self.arm_lift                    # lift swings the arm off the record
        elbow = _turn_point((x0 + side * 0.84, y0 + side * 0.52), pivot, turn)
        tip = _turn_point((x0 + side * 0.73, y0 + side * 0.38), pivot, turn)
        weight = _turn_point((x0 + side * 0.93, y0 + side * 0.955), pivot, turn)
        arm = self._arm
        arm.clear()
        # pivot base
        arm.add(Color(*rgb("#2c2c31")))
        k = side * 0.065
        arm.add(Ellipse(pos=(pivot[0] - k, pivot[1] - k), size=(2 * k, 2 * k)))
        arm.add(Color(*rgb("#46464c")))
        k2 = k * 0.7
        arm.add(Ellipse(pos=(pivot[0] - k2, pivot[1] - k2), size=(2 * k2, 2 * k2)))
        # counterweight behind the pivot
        arm.add(Color(*rgb("#8a8a90")))
        arm.add(Line(points=[*pivot, *weight], width=side * 0.028, cap="round"))
        # the arm and headshell
        arm.add(Color(*rgb("#c8c6bd")))
        arm.add(Line(points=[*pivot, *elbow, *tip], width=max(2, side * 0.012),
                     cap="round", joint="round"))
        ux, uy = tip[0] - elbow[0], tip[1] - elbow[1]
        length = math.hypot(ux, uy) or 1
        ux, uy = ux / length, uy / length
        arm.add(Color(*rgb("#d3d1c7")))
        arm.add(Line(points=[tip[0] - ux * side * 0.01, tip[1] - uy * side * 0.01,
                             tip[0] + ux * side * 0.045, tip[1] + uy * side * 0.045],
                     width=side * 0.022, cap="round"))
        arm.add(Color(*rgb("#b4b2a9")))
        k3 = side * 0.016
        arm.add(Ellipse(pos=(pivot[0] - k3, pivot[1] - k3), size=(2 * k3, 2 * k3)))
        # lift lever along the bottom edge: the knob slides right when the arm is lifted
        lx, ly = x0 + side * 0.76, y0 + side * 0.06
        arm.add(Color(*rgb("#3a2414")))
        arm.add(RoundedRectangle(pos=(lx, ly - side * 0.015), size=(side * 0.14, side * 0.03),
                                 radius=[side * 0.015]))
        arm.add(Color(*rgb("#d3d1c7")))
        knob = side * 0.034
        kx = lx + side * 0.025 + side * 0.09 * self.arm_lift
        arm.add(Ellipse(pos=(kx - knob / 2, ly - knob / 2), size=(knob, knob)))


class SleeveButton(ButtonBehavior, Widget):
    """A record sleeve with the station's logo. The chosen one has its record peeking out."""
    peek = NumericProperty(0)

    def __init__(self, name, initials, colour, **kwargs):
        super().__init__(**kwargs)
        self.name = name
        self.colour = colour
        self.selected = False
        self.logo = load_logo(name)
        self._art = InstructionGroup()
        self.canvas.add(self._art)
        self.label = Label(text=initials, bold=True, font_size="18sp",
                           color=(0.04, 0.04, 0.05, 1), opacity=0 if self.logo else 1)
        self.add_widget(self.label)
        self.bind(pos=self.draw, size=self.draw, state=self.draw, peek=self.draw)

    def set_selected(self, selected):
        if selected != self.selected:
            self.selected = selected
            Animation.cancel_all(self, "peek")
            Animation(peek=1 if selected else 0, d=0.35, t="out_cubic").start(self)
            self.draw()

    def draw(self, *args):
        side = min(self.width, self.height * 0.63)
        x0 = self.center_x - side / 2
        y0 = self.y
        art = self._art
        art.clear()
        # the record, sliding up out of the sleeve
        disc = side * 0.78
        dcx, dcy = self.center_x, y0 + side / 2 + side * 0.56 * self.peek
        art.add(Color(*rgb("#4a4a52")))                      # light rim so it shows on the dark screen
        art.add(Ellipse(pos=(dcx - disc / 2 - 1.5, dcy - disc / 2 - 1.5), size=(disc + 3, disc + 3)))
        art.add(Color(*rgb("#0b0b0d")))
        art.add(Ellipse(pos=(dcx - disc / 2, dcy - disc / 2), size=(disc, disc)))
        art.add(Color(*rgb("#26262b")))
        art.add(Line(circle=(dcx, dcy, disc * 0.36), width=1))
        art.add(Color(*self.colour))
        mid = disc * 0.32
        art.add(Ellipse(pos=(dcx - mid / 2, dcy - mid / 2), size=(mid, mid)))
        # the sleeve
        shade = 0.8 if self.state == "down" else 1.0
        if self.selected:
            art.add(Color(*TEXT))
            art.add(RoundedRectangle(pos=(x0 - 3, y0 - 3), size=(side + 6, side + 6), radius=[6]))
        r, g, b, a = self.colour
        art.add(Color(r * shade, g * shade, b * shade, a))
        art.add(RoundedRectangle(pos=(x0, y0), size=(side, side), radius=[4]))
        inner = side - 4
        background = self.logo["background"] if self.logo else self.colour
        r, g, b, a = background
        art.add(Color(r * shade, g * shade, b * shade, a))
        art.add(RoundedRectangle(pos=(x0 + 2, y0 + 2), size=(inner, inner), radius=[3]))
        if self.logo:
            tw, th = self.logo["texture"].size
            scale = min(inner * 0.8 / tw, inner * 0.8 / th)
            w, h = tw * scale, th * scale
            art.add(Color(shade, shade, shade, 1))
            art.add(Rectangle(texture=self.logo["texture"],
                              pos=(self.center_x - w / 2, y0 + side / 2 - h / 2), size=(w, h)))
        self.label.size = (side, side)
        self.label.center = (self.center_x, y0 + side / 2)


# ============================================================
#  Night sky picture
# ============================================================
# Real constellations. Each star is (right ascension in hours, declination in degrees, size).
# "red" marks orange-red giant stars, "cluster" marks the Pleiades (drawn as a little huddle).
CONSTELLATIONS = [
    {"name": "Orion",
     "stars": [(5.92, 7.4, 2.6), (5.42, 6.35, 2), (5.68, -1.94, 1.8), (5.60, -1.2, 1.9),
               (5.53, -0.3, 1.8), (5.80, -9.67, 1.8), (5.24, -8.2, 2.6), (5.59, 9.93, 1.3)],
     "lines": [(7, 0), (7, 1), (0, 2), (1, 4), (2, 3), (3, 4), (2, 5), (4, 6)], "red": [0]},
    {"name": "The Plough",
     "stars": [(11.06, 61.75, 2.2), (11.03, 56.38, 2), (11.9, 53.69, 1.9), (12.26, 57.03, 1.5),
               (12.9, 55.96, 2.2), (13.4, 54.93, 2), (13.79, 49.31, 2)],
     "lines": [(0, 1), (1, 2), (2, 3), (3, 0), (3, 4), (4, 5), (5, 6)]},
    {"name": "Cassiopeia",
     "stars": [(0.15, 59.15, 2), (0.68, 56.54, 2.2), (0.95, 60.72, 2.2), (1.43, 60.24, 1.9),
               (1.91, 63.67, 1.6)],
     "lines": [(0, 1), (1, 2), (2, 3), (3, 4)]},
    {"name": "Leo",
     "stars": [(10.14, 11.97, 2.4), (10.12, 16.76, 1.6), (10.33, 19.84, 2), (10.28, 23.42, 1.5),
               (9.88, 26.0, 1.5), (9.76, 23.77, 1.7), (11.24, 20.52, 1.9), (11.82, 14.57, 2.1),
               (11.24, 15.43, 1.6)],
     "lines": [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (2, 6), (6, 7), (7, 8), (8, 0)]},
    {"name": "Cygnus",
     "stars": [(20.69, 45.28, 2.4), (20.37, 40.26, 2), (19.51, 27.96, 1.9), (20.77, 33.97, 1.8),
               (19.75, 45.13, 1.7)],
     "lines": [(0, 1), (1, 2), (4, 1), (1, 3)]},
    {"name": "Taurus",
     "stars": [(4.6, 16.51, 2.5), (5.44, 28.61, 2), (5.63, 21.14, 1.7), (4.48, 15.87, 1.5),
               (4.33, 15.63, 1.5), (4.38, 17.54, 1.4), (4.48, 19.18, 1.6), (3.79, 24.1, 0)],
     "lines": [(2, 0), (0, 3), (3, 4), (4, 5), (5, 6), (6, 1)], "red": [0], "cluster": 7},
    {"name": "Gemini",
     "stars": [(7.58, 31.89, 2.2), (7.76, 28.03, 2.4), (6.63, 16.4, 2), (6.73, 25.13, 1.6),
               (6.38, 22.51, 1.6), (7.34, 21.98, 1.6)],
     "lines": [(0, 1), (0, 3), (3, 4), (1, 5), (5, 2)]},
    {"name": "Lyra",
     "stars": [(18.62, 38.78, 2.6), (18.75, 37.6, 1.4), (18.91, 36.9, 1.4), (18.98, 32.69, 1.6),
               (18.83, 33.36, 1.6), (18.74, 39.6, 1.3)],
     "lines": [(0, 1), (0, 5), (1, 2), (2, 3), (3, 4), (4, 1)]},
]
CONSTELLATION_SECONDS = 60      # how long each constellation stays before the next
CONSTELLATION_FADE = 1.4        # seconds to fade in or out


def boxes_overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by


class NightSky(Widget):
    """Sky that follows the real sunset, stars, Milky Way, planets, a real constellation,
    the detailed moon, hills, shooting stars, satellites and planes."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        rnd = random.Random(7)
        self.stars = []
        for _ in range(110):
            self.stars.append((rnd.random(), 0.25 + rnd.random() * 0.75, rnd.uniform(0.8, 2.6),
                               rnd.random() < 0.25, rnd.uniform(0, 6.3), rnd.uniform(1.5, 3.5),
                               rnd.uniform(0.35, 0.95)))
        self.milky = milky_way_points()
        self.sky = rgb("#0a1230")
        self.phase = 0.25
        self.level = 1.0                      # how visible the stars are (twilight = faint)
        self.show_milky = True
        self.planets = []
        self.time = 0.0
        self.twinklers = []
        self._art = InstructionGroup()
        self.canvas.add(self._art)

        # The detailed moon picture (worked out once, then lit for each phase)
        self.moon_surface = moon_surface()
        self.moon_texture = Texture.create(size=(MOON_PIXELS, MOON_PIXELS), colorfmt="rgba")
        self.moon_texture_phase = None

        # Constellation layer
        self._con = InstructionGroup()
        self.canvas.add(self._con)
        self._con_colours = []
        self.con_alpha = 0.0
        self.con_target = 0.0
        self.con_index = random.randrange(len(CONSTELLATIONS)) - 1
        self.con_place = None
        self._last_centre = None

        # Shooting stars, satellites and planes
        self._shoot_colour = Color(1, 1, 1, 0)
        self._shoot_line = Line(points=[0, 0, 0, 0], width=1.4, cap="round")
        self._sat_colour = Color(1, 1, 1, 0)
        self._sat_dot = Ellipse(size=(3, 3))
        self._red_colour = Color(1, 0.42, 0.42, 0)
        self._red_dot = Ellipse(size=(4, 4))
        self._white_colour = Color(1, 1, 1, 0)
        self._white_dot = Ellipse(size=(3, 3))
        for item in (self._shoot_colour, self._shoot_line, self._sat_colour, self._sat_dot,
                     self._red_colour, self._red_dot, self._white_colour, self._white_dot):
            self.canvas.after.add(item)
        self._shoot = None
        self._sat = None
        self._plane = None

        self.bind(pos=self.draw, size=self.draw)
        Clock.schedule_interval(self.twinkle, 0.1)
        Clock.schedule_interval(self.maybe_shoot, 11)
        Clock.schedule_interval(self.maybe_traffic, 10)
        Clock.schedule_interval(self._move_traffic, 1 / 30)
        Clock.schedule_interval(self._fade_constellation, 1 / 30)
        Clock.schedule_once(self.next_constellation, 1)
        Clock.schedule_interval(self.next_constellation, CONSTELLATION_SECONDS)

    def set_sky(self, colour, phase, level=1.0, show_milky=True, planets=()):
        planets = list(planets)
        changed = (any(abs(a - b) > 0.004 for a, b in zip(colour, self.sky))
                   or abs(phase - self.phase) > 0.002 or abs(level - self.level) > 0.02
                   or show_milky != self.show_milky or planets != self.planets)
        if changed:
            self.sky, self.phase, self.level = colour, phase, level
            self.show_milky, self.planets = show_milky, planets
            self.draw()

    def draw(self, *args):
        x, y, w, h = self.x, self.y, self.width, self.height
        level = self.level
        self._art.clear()
        self.twinklers = []
        self._art.add(Color(*self.sky))
        self._art.add(Rectangle(pos=self.pos, size=self.size))
        # Milky Way (only once it's properly dark)
        if self.show_milky:
            for fx, fy, r, a in self.milky:
                self._art.add(Color(0.87, 0.9, 1, a * level))
                d = r * 2 * w / 600
                self._art.add(Ellipse(pos=(x + fx * w - d / 2, y + fy * h - d / 2), size=(d, d)))
        # Stars
        for fx, fy, r, twinkles, offset, speed, bright in self.stars:
            colour = Color(1, 1, 1, bright * level)
            self._art.add(colour)
            self._art.add(Ellipse(pos=(x + fx * w - r / 2, y + fy * h - r / 2), size=(r, r)))
            if twinkles:
                self.twinklers.append((colour, bright * level, offset, speed))
        # Planets: bright and steady (they don't twinkle)
        unit = w / 600
        for _, colour, size, fx, fy in self.planets:
            px, py = x + fx * w, y + fy * h
            r = size * unit
            glow = rgb(colour, 0.12 * level)
            self._art.add(Color(*glow))
            self._art.add(Ellipse(pos=(px - r * 2.1, py - r * 2.1), size=(r * 4.2, r * 4.2)))
            self._art.add(Color(*rgb(colour, level)))
            self._art.add(Ellipse(pos=(px - r, py - r), size=(2 * r, 2 * r)))
        # Moon: a smooth glow with a faint halo ring (brighter when the moon is fuller),
        # then the detailed picture
        r = h * 0.085
        mx, my = x + w * 0.87, y + h * 0.8
        lit = (1 - math.cos(2 * math.pi * self.phase)) / 2      # 0 new moon .. 1 full
        reach = r * MOON_GLOW_REACH
        self._art.add(Color(1, 1, 1, 0.35 + 0.65 * lit))
        self._art.add(Rectangle(texture=moon_glow_texture(), pos=(mx - reach, my - reach),
                                size=(2 * reach, 2 * reach)))
        if self.moon_texture_phase is None or abs(self.phase - self.moon_texture_phase) > 0.002:
            self.moon_texture.blit_buffer(moon_picture(self.moon_surface, self.phase),
                                          colorfmt="rgba", bufferfmt="ubyte")
            self.moon_texture_phase = self.phase
        self._art.add(Color(1, 1, 1, 1))
        self._art.add(Rectangle(texture=self.moon_texture, pos=(mx - r, my - r), size=(2 * r, 2 * r)))
        # Hills
        self._art.add(Color(*rgb("#0b1532")))
        self._art.add(self.hill(0.22, 0.035, 0.6))
        self._art.add(Color(*rgb("#060b1f")))
        self._art.add(self.hill(0.15, 0.025, 2.1))
        self.draw_constellation()

    # --- Constellations ---
    def next_constellation(self, dt=None):
        if self.width < 200:                  # screen not laid out yet
            return
        if self.con_alpha > 0:
            self.con_target = 0.0             # fade the old one out first
            Clock.schedule_once(self._show_next, CONSTELLATION_FADE + 0.1)
        else:
            self._show_next()

    def _show_next(self, dt=None):
        self.con_index = (self.con_index + 1) % len(CONSTELLATIONS)
        place = self.place(CONSTELLATIONS[self.con_index])
        if place is not None:
            self.con_place = place
            self.con_alpha = 0.0
            self.draw_constellation()
            self.con_target = 1.0

    def place(self, con):
        """Pick a random spot, size and slight tilt that keeps clear of the clock,
        date, moon and hills. Returns positions as fractions of the screen."""
        w, h = self.width, self.height
        margin = 0.02 * w
        sky = (0.02 * w, 0.30 * h, 0.96 * w, 0.66 * h)             # where stars may go
        moon_r = 0.085 * h
        keep_clear = [(0, 0.38 * h, 0.46 * w, 0.62 * h),            # clock, date, weather, moon name
                      (0.87 * w - moon_r - 0.03 * w, 0.8 * h - moon_r - 0.04 * h, w, h)]  # moon
        dec0 = math.radians(sum(s[1] for s in con["stars"]) / len(con["stars"]))
        flat = [(-ra * 15 * math.cos(dec0), dec) for ra, dec, _ in con["stars"]]   # east on the left
        cx = sum(p[0] for p in flat) / len(flat)
        cy = sum(p[1] for p in flat) / len(flat)
        for attempt in range(400):
            tilt = random.uniform(-0.22, 0.22)
            ca, sa = math.cos(tilt), math.sin(tilt)
            pts = [((px - cx) * ca - (py - cy) * sa, (px - cx) * sa + (py - cy) * ca)
                   for px, py in flat]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            min_x, min_y = min(xs), min(ys)
            span_x = (max(xs) - min_x) or 1
            span_y = (max(ys) - min_y) or 1
            size = random.uniform(0.18, 0.32) * w * (1 - 0.35 * attempt / 400)   # smaller if space is tight
            k = min(size / span_x, size * 0.8 / span_y)
            box_w, box_h = span_x * k, span_y * k
            room_x = sky[2] - box_w - 2 * margin
            room_y = sky[3] - box_h - 2 * margin
            if room_x <= 0 or room_y <= 0:
                continue
            bx = sky[0] + margin + random.random() * room_x
            by = sky[1] + margin + random.random() * room_y
            box = (bx - margin, by - margin, box_w + 2 * margin, box_h + 2 * margin)
            if any(boxes_overlap(box, zone) for zone in keep_clear):
                continue
            centre = (bx + box_w / 2) / w
            if (self._last_centre is not None and abs(centre - self._last_centre) < 0.2
                    and attempt < 250):
                continue                      # don't reappear in the same spot
            self._last_centre = centre
            return {"points": [((bx + (px - min_x) * k) / w, (by + (py - min_y) * k) / h)
                               for px, py in pts],
                    "grow": max(0.75, min(1.15, size / (0.25 * w)))}
        return None

    def draw_constellation(self):
        self._con.clear()
        self._con_colours = []
        if self.con_place is None:
            return
        con = CONSTELLATIONS[self.con_index]
        x, y, w, h = self.x, self.y, self.width, self.height
        pts = [(x + fx * w, y + fy * h) for fx, fy in self.con_place["points"]]
        unit = w / 600 * self.con_place["grow"]

        def colour(r, g, b, a):
            c = Color(r, g, b, a * self.con_alpha * self.level)
            self._con_colours.append((c, a))
            self._con.add(c)

        colour(0.56, 0.63, 0.85, 0.35)
        for a, b in con["lines"]:
            self._con.add(Line(points=[*pts[a], *pts[b]], width=1.1))
        for i, (_, _, size) in enumerate(con["stars"]):
            px, py = pts[i]
            if i == con.get("cluster"):
                colour(0.87, 0.9, 1, 0.9)
                d = 1.8 * unit
                for j in range(6):
                    ox, oy = math.cos(j) * 5 * unit, math.sin(j * 1.7) * 3.5 * unit
                    self._con.add(Ellipse(pos=(px + ox - d / 2, py + oy - d / 2), size=(d, d)))
                continue
            if i in con.get("red", []):
                colour(1, 0.81, 0.62, 1)      # orange-red giant
            else:
                colour(1, 1, 1, 1)
            r = size * unit
            self._con.add(Ellipse(pos=(px - r, py - r), size=(2 * r, 2 * r)))

    def _fade_constellation(self, dt):
        if self.con_alpha == self.con_target:
            return
        step = dt / CONSTELLATION_FADE
        if self.con_alpha < self.con_target:
            self.con_alpha = min(self.con_target, self.con_alpha + step)
        else:
            self.con_alpha = max(self.con_target, self.con_alpha - step)
        for c, base in self._con_colours:
            c.a = base * self.con_alpha * self.level

    def hill(self, base, height, seed):
        x, y, w, h = self.x, self.y, self.width, self.height
        verts = []
        n = 48
        for i in range(n + 1):
            px = x + w * i / n
            wave = 0.6 * math.sin(i * 0.35 + seed) + 0.4 * math.sin(i * 0.13 + seed * 2)
            py = y + h * (base + height * wave)
            verts += [px, py, 0, 0, px, y, 0, 0]
        return Mesh(vertices=verts, indices=list(range(2 * (n + 1))), mode="triangle_strip")

    def twinkle(self, dt):
        self.time += dt
        for colour, bright, offset, speed in self.twinklers:
            colour.a = bright * (0.55 + 0.45 * math.sin(self.time * speed + offset))

    # --- Shooting stars: new place, angle, length and speed every time ---
    def maybe_shoot(self, dt):
        if self._shoot is None and random.random() < 0.6 and self.width > 200:
            w, h = self.width, self.height
            angle = random.uniform(0.25, 0.75)                  # how steeply it falls
            side = 1 if random.random() < 0.5 else -1           # heading right or left
            ux, uy = side * math.cos(angle), -math.sin(angle) - 0.25
            length = math.hypot(ux, uy)
            self._shoot = {"x": self.x + random.uniform(0.07, 0.87) * w,
                           "y": self.y + random.uniform(0.6, 0.94) * h,
                           "ux": ux / length, "uy": uy / length,
                           "tail": random.uniform(0.06, 0.15) * w,
                           "travel": random.uniform(0.15, 0.35) * w,
                           "time": random.uniform(0.6, 1.1), "t": 0.0}
            Clock.schedule_interval(self._shoot_step, 1 / 30)

    def _shoot_step(self, dt):
        s = self._shoot
        s["t"] += dt
        progress = s["t"] / s["time"]
        if progress >= 1:
            self._shoot_colour.a = 0
            self._shoot = None
            return False                      # stop this animation
        hx = s["x"] + s["ux"] * s["travel"] * progress
        hy = s["y"] + s["uy"] * s["travel"] * progress
        tail = s["tail"] * min(1, progress * 3)
        self._shoot_line.points = [hx - s["ux"] * tail, hy - s["uy"] * tail, hx, hy]
        self._shoot_colour.a = math.sin(math.pi * progress) * self.level
        return True

    # --- Satellites and planes, now and then ---
    def maybe_traffic(self, dt):
        if self.width < 200:
            return
        w, h = self.width, self.height
        if self._sat is None and self.level > 0.6 and random.random() < 0.12:
            left_to_right = random.random() < 0.5
            y0 = random.uniform(0.6, 0.95) * h
            y1 = max(0.35 * h, min(0.97 * h, y0 + random.uniform(-0.25, 0.25) * h))
            self._sat = {"from": (-0.02 * w if left_to_right else 1.02 * w, y0),
                         "to": (1.02 * w if left_to_right else -0.02 * w, y1),
                         "time": random.uniform(20, 30), "t": 0.0}
        if self._plane is None and random.random() < 0.08:
            left_to_right = random.random() < 0.5
            y0 = random.uniform(0.45, 0.8) * h
            self._plane = {"from": (-0.02 * w if left_to_right else 1.02 * w, y0),
                           "to": (1.02 * w if left_to_right else -0.02 * w,
                                  y0 + random.uniform(-0.1, 0.1) * h),
                           "time": random.uniform(14, 20), "t": 0.0}

    def _move_traffic(self, dt):
        if self._sat is not None:
            s = self._sat
            s["t"] += dt
            k = s["t"] / s["time"]
            if k >= 1:
                self._sat = None
                self._sat_colour.a = 0
            else:
                px = self.x + s["from"][0] + (s["to"][0] - s["from"][0]) * k
                py = self.y + s["from"][1] + (s["to"][1] - s["from"][1]) * k
                self._sat_dot.pos = (px - 1.5, py - 1.5)
                self._sat_colour.a = 0.8 * self.level * min(1, k * 10, (1 - k) * 10)
        if self._plane is not None:
            p = self._plane
            p["t"] += dt
            k = p["t"] / p["time"]
            if k >= 1:
                self._plane = None
                self._red_colour.a = self._white_colour.a = 0
            else:
                px = self.x + p["from"][0] + (p["to"][0] - p["from"][0]) * k
                py = self.y + p["from"][1] + (p["to"][1] - p["from"][1]) * k
                self._red_dot.pos = (px - 2, py - 2)
                self._white_dot.pos = (px + 6, py - 1.5)
                blink = int(p["t"] / 0.6) % 2
                self._red_colour.a = 1.0 if blink else 0.15
                self._white_colour.a = 0.15 if blink else 0.9


# ============================================================
#  The two screens
# ============================================================
# ============================================================
#  Vinyl home screen: a floating record in a glow of the music's colour
# ============================================================
VINYL_DARK = rgb("#110b0a")
CREAM_TEXT = rgb("#f6e9e2")
GLOW_SIZE = (160, 90)
_GLOW_CACHE = {}


def spaced(text):
    """Small spaced-out capitals: 'Now playing' -> 'N O W   P L A Y I N G'."""
    return "   ".join(" ".join(word) for word in text.upper().split())


def light_shade(colour, amount=0.62):
    r, g, b = colour[:3]
    return [r + (1 - r) * amount, g + (1 - g) * amount, b + (1 - b) * amount, 1]


def dark_shade(colour, amount=0.45):
    r, g, b = colour[:3]
    return [r * amount, g * amount, b * amount, 1]


def vivid(colour):
    """Album covers can average out grey or very dark; lift them so the glow shows."""
    h, sat, v = colorsys.rgb_to_hsv(*colour[:3])
    r, g, b = colorsys.hsv_to_rgb(h, max(sat, 0.35), max(v, 0.6))
    return [r, g, b, 1]


def glow_texture(colour):
    """A soft glow centred on the record: the colour fading to a darker shade, then
    to nothing. Made once per colour (small, and stretched smoothly over the screen)."""
    key = tuple(round(c, 2) for c in colour[:3])
    if key in _GLOW_CACHE:
        return _GLOW_CACHE[key]
    w, h = GLOW_SIZE
    sw, sh = 1280.0, 720.0                         # work in screen proportions
    cx, cy = 0.28 * sw, 0.5 * sh
    far = math.hypot(sw - cx, cy)                  # to the farthest corner
    bright, deep = list(key), dark_shade(key)[:3]
    data = bytearray(w * h * 4)
    for j in range(h):
        y = (j + 0.5) / h * sh
        for i in range(w):
            x = (i + 0.5) / w * sw
            t = math.hypot(x - cx, y - cy) / far
            if t < 0.36:
                k = t / 0.36
                col = [bright[c] + (deep[c] - bright[c]) * k for c in range(3)]
                a = 0.73 + (0.4 - 0.73) * k
            elif t < 0.7:
                k = (t - 0.36) / 0.34
                col = deep
                a = 0.4 * (1 - k) ** 1.6
            else:
                col, a = deep, 0.0
            o = (j * w + i) * 4
            data[o] = int(col[0] * 255)
            data[o + 1] = int(col[1] * 255)
            data[o + 2] = int(col[2] * 255)
            data[o + 3] = int(a * 255)
    texture = Texture.create(size=(w, h), colorfmt="rgba")
    texture.blit_buffer(bytes(data), colorfmt="rgba", bufferfmt="ubyte")
    texture.mag_filter = "linear"
    _GLOW_CACHE[key] = texture
    return texture


def _cloud_points(cx, cy, s):
    """Outline of a little cloud centred near (cx, cy), about 2s wide."""
    pts = []
    def arc(ox, oy, r, start, end, steps=10):
        for k in range(steps + 1):
            a = math.radians(start + (end - start) * k / steps)
            pts.extend([ox + math.cos(a) * r, oy + math.sin(a) * r])
    base = cy - s * 0.42
    arc(cx - s * 0.55, base + s * 0.32, s * 0.32, 270, 90 + 40)       # left bump
    arc(cx - s * 0.05, base + s * 0.62, s * 0.5, 160, 20)             # top bump
    arc(cx + s * 0.62, base + s * 0.36, s * 0.36, 110, -90)           # right bump
    pts.extend([cx - s * 0.55, base])                                 # flat bottom
    return pts


def _moon_points(cx, cy, r):
    """Outline of a crescent moon."""
    pts = []
    ox, oy, orr = cx + r * 0.55, cy + r * 0.35, r * 0.85
    outer = [(cx + math.cos(math.radians(a)) * r, cy + math.sin(math.radians(a)) * r)
             for a in range(0, 361, 8)]
    keep = [p for p in outer if math.hypot(p[0] - ox, p[1] - oy) > orr]
    inner = [(ox + math.cos(math.radians(a)) * orr, oy + math.sin(math.radians(a)) * orr)
             for a in range(0, 361, 8)]
    inside = [p for p in inner if math.hypot(p[0] - cx, p[1] - cy) < r]
    # walk the outer edge, then back along the inner edge
    ordered = sorted(keep, key=lambda p: math.atan2(p[1] - oy, p[0] - ox) % (2 * math.pi))
    back = sorted(inside, key=lambda p: -(math.atan2(p[1] - cy, p[0] - cx) % (2 * math.pi)))
    for x, y in ordered + back:
        pts.extend([x, y])
    return pts


class WeatherIcon(Widget):
    """A small, softly animated line icon for the weather: sun rays slowly turn,
    clouds drift, rain and snow fall, fog lines slide, lightning flickers."""
    kind = StringProperty("")
    colour = ListProperty([1, 1, 1, 1])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.t = 0.0
        self.bind(pos=self.draw, size=self.draw, kind=self.draw, colour=self.draw)
        Clock.schedule_interval(self._tick, 1 / 20)

    def _tick(self, dt):
        if self.kind and self.opacity > 0 and self.get_root_window() is not None:
            self.t += dt
            self.draw()

    def draw(self, *args):
        self.canvas.clear()
        if not self.kind:
            return
        d = min(self.width, self.height)
        cx, cy = self.center
        s = d * 0.36
        w = max(1.2, d * 0.05)
        t = self.t
        k = self.kind
        with self.canvas:
            Color(*self.colour)
            if k in ("sun", "sun_cloud"):
                sx, sy, sr = (cx, cy, s * 0.5) if k == "sun" else (cx - s * 0.62, cy + s * 0.62, s * 0.3)
                Line(circle=(sx, sy, sr), width=w)
                turn = t * 360 / 14.0                   # one slow turn every 14 seconds
                for i in range(8):
                    a = math.radians(i * 45 + turn)
                    Line(points=[sx + math.cos(a) * sr * 1.5, sy + math.sin(a) * sr * 1.5,
                                 sx + math.cos(a) * sr * 2.05, sy + math.sin(a) * sr * 2.05],
                         width=w, cap="round")
            if k in ("moon", "moon_cloud"):
                mx, my, mr = (cx, cy, s * 0.8) if k == "moon" else (cx - s * 0.62, cy + s * 0.62, s * 0.5)
                Line(points=_moon_points(mx, my, mr), width=w, close=True, joint="round")
            if k in ("sun_cloud", "moon_cloud", "cloud", "rain", "drizzle", "snow", "thunder"):
                drift = math.sin(t * 2 * math.pi / 4.0) * d * 0.04
                lift = 0 if k in ("sun_cloud", "moon_cloud", "cloud") else s * 0.35
                Color(*self.colour)
                nudge = s * 0.25 if k in ("sun_cloud", "moon_cloud") else 0
                Line(points=_cloud_points(cx + drift + s * 0.15 + nudge, cy + lift - s * 0.1 - nudge, s),
                     width=w, close=True, joint="round")
            if k in ("rain", "drizzle"):
                count = 3 if k == "rain" else 2
                for i in range(count):
                    phase = (t / 1.2 + i / float(count)) % 1.0
                    x = cx - s * 0.5 + i * s * (0.5 if k == "rain" else 0.8) + s * 0.1
                    y = cy - s * 0.35 - phase * s * 0.7
                    Color(self.colour[0], self.colour[1], self.colour[2],
                          self.colour[3] * (1 - phase))
                    Line(points=[x, y, x - s * 0.1, y - s * (0.3 if k == "rain" else 0.18)],
                         width=w, cap="round")
            if k == "snow":
                for i in range(3):
                    phase = (t / 2.4 + i / 3.0) % 1.0
                    x = cx - s * 0.45 + i * s * 0.5 + math.sin(t * 2 + i) * s * 0.08
                    y = cy - s * 0.35 - phase * s * 0.75
                    Color(self.colour[0], self.colour[1], self.colour[2],
                          self.colour[3] * (1 - phase))
                    Ellipse(pos=(x - w, y - w), size=(w * 2.2, w * 2.2))
            if k == "thunder":
                flash = 1.0 if (t % 3.5) < 0.25 else 0.55        # a flicker now and then
                Color(self.colour[0], self.colour[1], self.colour[2], self.colour[3] * flash)
                Line(points=[cx + s * 0.1, cy - s * 0.2, cx - s * 0.15, cy - s * 0.6,
                             cx + s * 0.1, cy - s * 0.6, cx - s * 0.12, cy - s * 1.0],
                         width=w, joint="round", cap="round")
            if k == "fog":
                for i in range(3):
                    slide = math.sin(t * 2 * math.pi / 5.0 + i) * s * 0.15
                    y = cy + s * 0.5 - i * s * 0.5
                    Line(points=[cx - s + slide + i * s * 0.15, y, cx + s + slide - i * s * 0.1, y],
                         width=w, cap="round")


class FloatingDeck(Widget):
    """The record floating on its own, with a soft shadow and a still sheen of light.
    Same controls as the old turntable: record, set_playing, swap_to, busy, pending.
    Swapping: the record drifts off to the left and fades, then the new one floats in."""
    offset = NumericProperty(0.0)       # sideways shift, as a share of the record's size
    shrink = NumericProperty(0.0)       # 0 = full size, 1 = 80%
    fade = NumericProperty(1.0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.playing = False
        self.busy = False
        self.pending = None
        self._shadow = InstructionGroup()
        self.canvas.before.add(self._shadow)
        self.record = SpinningRecord(size_hint=(None, None))
        self.add_widget(self.record)
        self._sheen = InstructionGroup()          # light on the record: it doesn't turn
        self.canvas.after.add(self._sheen)
        self.bind(pos=self.place_record, size=self.place_record, offset=self.place_record,
                  shrink=self.place_record, fade=self.place_record)
        Clock.schedule_interval(self.spin, 1 / 30)

    def base_size(self):
        return min(self.width, self.height) * 0.96

    def place_record(self, *args):
        base = self.base_size()
        d = base * (1 - 0.2 * self.shrink)
        cx = self.center_x + self.offset * base
        cy = self.center_y
        self.record.size = (d, d)
        self.record.center = (cx, cy)
        self.record.opacity = self.fade
        # shadow: soft layers a little down and to the right
        sh = self._shadow
        sh.clear()
        for i, (grow, alpha) in enumerate(((1.10, 0.06), (1.06, 0.09), (1.03, 0.12), (1.0, 0.16))):
            sd = d * grow
            sh.add(Color(0, 0, 0, alpha * self.fade))
            sh.add(Ellipse(pos=(cx - sd / 2 + d * 0.03, cy - sd / 2 - d * 0.05), size=(sd, sd)))
        # sheen: two faint arcs of reflected light
        sn = self._sheen
        sn.clear()
        r = d / 2
        sn.add(Color(1, 1, 1, 0.07 * self.fade))
        sn.add(Line(circle=(cx, cy, r * 0.82, 300, 345), width=r * 0.05))
        sn.add(Color(1, 1, 1, 0.045 * self.fade))
        sn.add(Line(circle=(cx, cy, r * 0.82, 120, 160), width=r * 0.04))

    def spin(self, dt):
        if self.playing and not self.busy:
            self.record.angle = (self.record.angle + SPIN_SPEED * dt) % 360
        self.record._turn()
        if not self.busy and (abs(self.record.center_x - self.center_x) > 0.5
                              or self.offset != 0 or self.fade != 1):
            self.offset, self.shrink, self.fade = 0.0, 0.0, 1.0   # self-heal
            self.place_record()

    def set_playing(self, playing):
        self.playing = playing

    def swap_to(self, name, colour):
        if self.busy:
            self.pending = (name, colour)
            return
        self.busy = True
        Animation.cancel_all(self)
        away = Animation(offset=-0.7, shrink=1, fade=0, d=0.6, t="in_cubic")
        away.bind(on_complete=lambda *a: self._float_in(name, colour))
        away.start(self)

    def _float_in(self, name, colour):
        self.record.set_station(name, colour)
        self.record.angle = 0
        self.offset, self.shrink, self.fade = -0.3, 1.0, 0.0
        back = Animation(offset=0, shrink=0, fade=1, d=0.7, t="out_cubic")
        back.bind(on_complete=lambda *a: self._swap_done())
        back.start(self)

    def _swap_done(self):
        self.busy = False
        self.offset, self.shrink, self.fade = 0.0, 0.0, 1.0
        self.place_record()
        if self.pending:
            name, colour = self.pending
            self.pending = None
            if name != self.record.station:
                self.swap_to(name, colour)


class LogoBadge(ButtonBehavior, Widget):
    """A station as a small round logo. The playing one is bigger with a coloured ring."""

    def __init__(self, name, initials, colour, **kwargs):
        super().__init__(**kwargs)
        self.name = name
        self.colour = colour
        self.selected = False
        self.logo = load_logo(name)
        self._art = InstructionGroup()
        self.canvas.add(self._art)
        self.label = Label(text=initials, bold=True, font_size="14sp", color=(1, 1, 1, 1),
                           opacity=0 if self.logo else 1)
        self.add_widget(self.label)
        self.bind(pos=self.draw, size=self.draw, state=self.draw)

    def set_selected(self, selected):
        if selected != self.selected:
            self.selected = selected
            self.draw()

    def draw(self, *args):
        art = self._art
        art.clear()
        cx, cy = self.center
        d = 56 if self.selected else 44
        if self.state == "down":
            d -= 4
        self.opacity = 1 if self.selected else 0.8
        if self.selected:                          # ring in the station's colour
            art.add(Color(*self.colour))
            art.add(Line(circle=(cx, cy, d / 2 + 5), width=2.5))
        if self.logo:
            add_logo(art, self.logo, cx, cy, d)
        else:
            art.add(Color(*self.colour))
            art.add(Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d)))
        self.label.center = self.center


class SpotifyBadge(ButtonBehavior, Widget):
    """Spotify as the last 'station': black circle, green icon, green ring when it's on."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.selected = False
        self.bind(pos=self.draw, size=self.draw, state=self.draw)

    def set_selected(self, selected):
        if selected != self.selected:
            self.selected = selected
            self.draw()

    def draw(self, *args):
        self.canvas.clear()
        cx, cy = self.center
        d = 56 if self.selected else 44
        if self.state == "down":
            d -= 4
        icon = SpotifyButton.icon()
        with self.canvas:
            if self.selected:
                Color(*SPOTIFY_GREEN)
                Line(circle=(cx, cy, d / 2 + 5), width=2.5)
            Color(0, 0, 0, 1) if icon is not None else Color(*SPOTIFY_GREEN)
            Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d))
            if icon is not None:
                tw, th = icon.size
                scale = (d / 2) / max(tw, th)
                w, h = tw * scale, th * scale
                Color(1, 1, 1, 1)
                Rectangle(texture=icon, pos=(cx - w / 2, cy - h / 2), size=(w, h))


class ThinSlider(Widget):
    """A slim line with a round knob (Kivy's own slider is too chunky for this screen)."""
    value = NumericProperty(50)
    colour = ListProperty([1, 1, 1, 1])

    def __init__(self, low=0, high=100, **kwargs):
        super().__init__(**kwargs)
        self.low, self.high = low, high
        self.bind(pos=self.draw, size=self.draw, value=self.draw, colour=self.draw)

    def draw(self, *args):
        self.canvas.clear()
        y = self.center_y
        x0, x1 = self.x + 12, self.right - 12
        f = (self.value - self.low) / float(self.high - self.low)
        kx = x0 + (x1 - x0) * max(0, min(1, f))
        with self.canvas:
            Color(1, 1, 1, 0.15)
            Rectangle(pos=(x0, y - 1), size=(x1 - x0, 2))
            Color(*self.colour)
            Rectangle(pos=(x0, y - 1), size=(kx - x0, 2))
            Color(*CREAM_TEXT)
            Ellipse(pos=(kx - 11, y - 11), size=(22, 22))

    def _set_from(self, touch):
        x0, x1 = self.x + 12, self.right - 12
        f = (touch.x - x0) / max(1.0, x1 - x0)
        self.value = round(self.low + max(0, min(1, f)) * (self.high - self.low))

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            touch.grab(self)
            self._set_from(touch)
            return True
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if touch.grab_current is self:
            self._set_from(touch)
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            return True
        return super().on_touch_up(touch)


class HairProgress(Widget):
    """A hairline showing how far through the song you are (Spotify)."""
    fraction = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self.draw, size=self.draw, fraction=self.draw, opacity=self.draw)

    def draw(self, *args):
        self.canvas.clear()
        y = self.center_y
        with self.canvas:
            Color(1, 1, 1, 0.15)
            Rectangle(pos=(self.x, y), size=(self.width, 1.2))
            Color(*CREAM_TEXT)
            Rectangle(pos=(self.x, y), size=(self.width * max(0, min(1, self.fraction)), 1.2))


class GlassPill(ButtonBehavior, Label):
    """A see-through label with a fine outline (the alarm, on the vinyl screen)."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self._draw, size=self._draw, state=self._draw)

    def _draw(self, *args):
        self.canvas.before.clear()
        r = min(self.height / 2, 18)
        with self.canvas.before:
            Color(1, 1, 1, 0.14 if self.state == "down" else 0.08)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[r])
            Color(1, 1, 1, 0.14)
            Line(rounded_rectangle=(self.x, self.y, self.width, self.height, r), width=1)


class SearchPill(GlassPill):
    """'Search' in a glass pill with a fine magnifying glass on the left (Spotify screen)."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self._icon, size=self._icon, state=self._icon)

    def _icon(self, *args):
        self.canvas.after.clear()
        r = self.height * 0.17
        cx, cy = self.x + 16 + r, self.center_y + r * 0.2
        with self.canvas.after:
            Color(*self.color)
            Line(circle=(cx, cy, r), width=1.3)
            Line(points=[cx + r * 0.72, cy - r * 0.72, cx + r * 1.55, cy - r * 1.55],
                 width=1.5, cap="round")


class GlassPanel(BoxLayout):
    """The frosted panel the song and controls sit on. 'glass' fades the panel itself
    while the song inside stays."""
    glass = NumericProperty(1.0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            self._fill_colour = Color(1, 1, 1, 0.07)
            self._fill = RoundedRectangle(radius=[22])
            self._edge_colour = Color(1, 1, 1, 0.12)
            self._edge = Line(width=1)
        self.bind(pos=self._draw, size=self._draw,
                  glass=lambda *a: (setattr(self._fill_colour, "a", 0.07 * self.glass),
                                    setattr(self._edge_colour, "a", 0.12 * self.glass)))

    def _draw(self, *args):
        self._fill.pos, self._fill.size = self.pos, self.size
        self._edge.rounded_rectangle = (self.x, self.y, self.width, self.height, 22)


class VinylScreen(Screen):
    glow_mix = NumericProperty(1.0)     # cross-fade between the old and new glow colour

    def __init__(self, hub, **kwargs):
        super().__init__(name="day", **kwargs)
        self.hub = hub
        font = alarm_font()
        self.glow_colour = None
        with self.canvas.before:
            Color(*VINYL_DARK)
            self._bg = Rectangle()
            self._old_glow_colour = Color(1, 1, 1, 0)
            self._old_glow = Rectangle()
            self._new_glow_colour = Color(1, 1, 1, 0)
            self._new_glow = Rectangle()
        self.bind(pos=self._fill, size=self._fill, glow_mix=self._mix)

        row = BoxLayout(padding=[24, 26, 40, 22], spacing=34)
        self.turntable = FloatingDeck(size_hint_x=0.9)    # about 560px wide: a big record
        row.add_widget(self.turntable)

        side = BoxLayout(orientation="vertical", spacing=8)
        top = BoxLayout(size_hint_y=None, height=52, spacing=12)
        self.date_label = Label(font_name=font, font_size="18sp", color=CREAM_TEXT,
                                size_hint_x=None, width=300)
        self.date_label.bind(texture_size=lambda w, ts: setattr(w, "width", ts[0] + 4))
        self.weather_icon = WeatherIcon(size_hint=(None, None), size=(28, 28),
                                        pos_hint={"center_y": 0.5})
        self.top_weather = left_label(font_name=font, font_size="18sp", color=CREAM_TEXT,
                                      shorten=True, shorten_from="right")
        top.add_widget(self.date_label)
        top.add_widget(self.weather_icon)
        top.add_widget(self.top_weather)
        self.alarm_pill = GlassPill(font_name=font, font_size="17sp", color=CREAM_TEXT,
                                    size_hint=(None, None), height=40, width=200,
                                    pos_hint={"center_y": 0.5},
                                    on_press=lambda b: hub.open_alarm())
        self.alarm_pill.bind(texture_size=lambda p, ts: setattr(p, "width", ts[0] + 34))
        top.add_widget(self.alarm_pill)
        self.settings_button = IconButton(icon="dots", bg=(0, 0, 0, 0), fg=CREAM_TEXT,
                                          size_hint=(None, None), size=(48, 44),
                                          pos_hint={"center_y": 0.5},
                                          on_press=lambda b: hub.open_settings())
        top.add_widget(self.settings_button)
        side.add_widget(top)
        self.idle_gap = Widget(size_hint_y=None, height=0)    # grows when the controls fade
        side.add_widget(self.idle_gap)

        self.time_label = TapLabel(font_name=font, font_size="150sp", color=CREAM_TEXT,
                                   halign="left", valign="middle", size_hint_y=1.25,
                                   on_press=lambda b: hub.swap_scene())
        self.time_label.bind(size=self.time_label.setter("text_size"))
        side.add_widget(self.time_label)
        self.weather_label = left_label(font_name=font, italic=True, font_size="20sp",
                                        color=CREAM_TEXT, size_hint_y=None, height=30,
                                        shorten=True, shorten_from="right")
        # (the weather now shares the date line at the top)

        panel = GlassPanel(orientation="vertical", size_hint_y=None, height=242,
                           padding=[28, 18, 24, 12], spacing=4)
        self.now_label = left_label(font_name=font, font_size="13sp", color=CREAM_TEXT,
                                    shorten=True, shorten_from="right",
                                    size_hint_y=None, height=24)
        self.song_label = left_label(font_name=font, font_size="30sp", color=CREAM_TEXT,
                                     shorten=True, shorten_from="right")
        self.save_button = IconButton(icon="plus", bg=(0, 0, 0, 0), fg=CREAM_TEXT,
                                      size_hint=(None, None), size=(46, 46),
                                      pos_hint={"center_y": 0.5},
                                      on_press=lambda b: hub.save_song_button())
        self.save_button.ring = CREAM_TEXT
        song_row = BoxLayout(size_hint_y=None, height=46, spacing=10)
        song_row.add_widget(self.song_label)
        song_row.add_widget(self.save_button)
        self.artist_label = left_label(font_name=font, italic=True, font_size="21sp",
                                       color=CREAM_TEXT, shorten=True, shorten_from="right",
                                       size_hint_y=None, height=30)
        self.progress = HairProgress(size_hint_y=None, height=12)
        for widget in (self.now_label, song_row, self.artist_label, self.progress):
            panel.add_widget(widget)
        controls = BoxLayout(size_hint_y=None, height=84, spacing=10)
        clear = (0, 0, 0, 0)
        self.prev_button = IconButton(icon="prev", bg=clear, fg=CREAM_TEXT,
                                      size_hint=(None, None), size=(60, 60),
                                      pos_hint={"center_y": 0.5},
                                      on_press=lambda b: self._skip(-1))
        self.play_button = IconButton(icon="play", bg=clear, fg=CREAM_TEXT,
                                      size_hint=(None, None), size=(72, 72),
                                      pos_hint={"center_y": 0.5},
                                      on_press=lambda b: self._play())
        self.play_button.ring = CREAM_TEXT
        self.next_button = IconButton(icon="next", bg=clear, fg=CREAM_TEXT,
                                      size_hint=(None, None), size=(60, 60),
                                      pos_hint={"center_y": 0.5},
                                      on_press=lambda b: self._skip(1))
        self.volume = ThinSlider(value=hub.settings["volume"])
        self.volume.bind(value=self._volume_moved)
        for widget in (self.prev_button, self.play_button, self.next_button,
                       Widget(size_hint_x=None, width=10), self.volume):
            controls.add_widget(widget)
        panel.add_widget(controls)
        side.add_widget(panel)

        side.add_widget(Widget(size_hint_y=None, height=6))
        records = BoxLayout(size_hint_y=None, height=66, spacing=8)
        self.records_row = records
        self.record_buttons = []
        for i, name in enumerate(hub.station_names()):
            initials, colour = station_style(name, i)
            button = LogoBadge(name, initials, colour, size_hint=(None, None), size=(60, 66),
                               on_press=lambda b: hub.play_station(b.name))
            self.record_buttons.append(button)
            records.add_widget(button)
        divider = Widget(size_hint_x=None, width=9)
        with divider.canvas:
            Color(1, 1, 1, 0.2)
            divider_line = Rectangle()
        divider.bind(pos=lambda w, v: setattr(divider_line, "pos", (w.center_x, w.center_y - 18)),
                     size=lambda w, v: setattr(divider_line, "size", (1, 36)))
        records.add_widget(divider)
        self.spotify_badge = SpotifyBadge(size_hint=(None, None), size=(60, 66),
                                          on_press=lambda b: hub.choose_spotify())
        records.add_widget(self.spotify_badge)
        records.add_widget(Widget())
        side.add_widget(records)
        self.station_label = left_label(font_name=font, font_size="13sp", color=CREAM_TEXT,
                                        size_hint_y=None, height=22)
        side.add_widget(self.station_label)
        self.panel = panel
        self.controls_row = controls

        row.add_widget(side)
        self.add_widget(row)
        self.spotify_mode = False      # True while the Spotify record is on
        self._progress_wanted = False
        self._save_wanted = False
        self.cover_url = None
        self.cover_colour = None
        self._volume_from_user = True

    # --- The glow behind everything ---
    def _fill(self, *args):
        for shape in (self._bg, self._old_glow, self._new_glow):
            shape.pos, shape.size = self.pos, self.size

    def _mix(self, *args):
        self._new_glow_colour.a = self.glow_mix
        self._old_glow_colour.a = 1 - self.glow_mix

    def set_glow(self, colour):
        key = tuple(round(c, 2) for c in colour[:3])
        if key == self.glow_colour:
            return
        first = self.glow_colour is None
        self.glow_colour = key
        self._old_glow.texture = self._new_glow.texture
        self._new_glow.texture = glow_texture(colour)
        Animation.cancel_all(self, "glow_mix")
        if first:
            self.glow_mix = 1.0
            self._mix()
        else:
            self.glow_mix = 0.0
            Animation(glow_mix=1.0, d=1.2, t="in_out_sine").start(self)

    def _show_save(self, show):
        self._save_wanted = show
        show = show and self.hub.controls_visible
        self.save_button.opacity = 1 if show else 0
        self.save_button.disabled = not show

    def set_controls(self, visible):
        """Fade the buttons away when left alone. The record, clock, date and weather,
        and the song stay; the clock and song drift down a little into the space."""
        target = 1.0 if visible else 0.0
        for widget in (self.alarm_pill, self.settings_button, self.now_label, self.progress,
                       self.controls_row, self.records_row, self.station_label):
            Animation.cancel_all(widget, "opacity")
            Animation(opacity=target if widget is not self.progress or self._progress_wanted
                      else 0, d=0.8, t="in_out_sine").start(widget)
            widget.disabled = not visible
        Animation.cancel_all(self.panel, "glass")
        Animation(glass=target, d=0.8, t="in_out_sine").start(self.panel)
        Animation.cancel_all(self.idle_gap, "height")
        Animation(height=0 if visible else 44, d=0.8, t="in_out_sine").start(self.idle_gap)
        Animation.cancel_all(self.records_row, "height")
        Animation(height=66 if visible else 22, d=0.8, t="in_out_sine").start(self.records_row)
        self._show_save(getattr(self, "_save_wanted", False))

    def _tint(self, colour):
        """Text colours follow the music: a light shade for labels, cream for the rest."""
        light = light_shade(colour)
        for label in (self.date_label, self.now_label, self.artist_label, self.weather_label,
                      self.station_label, self.top_weather):
            label.color = light
        self.weather_icon.colour = light
        self.volume.colour = light

    # While the Spotify record is on, the buttons and volume work Spotify
    def _skip(self, step):
        if self.spotify_mode:
            if step > 0:
                self.hub.spotify.next()
            else:
                self.hub.spotify.previous()
        else:
            self.hub.change_station(step)

    def _play(self):
        if self.spotify_mode:
            self.hub.toggle_spotify()
        else:
            self.hub.toggle_play()

    def _volume_moved(self, slider, value):
        if not self._volume_from_user:
            return
        if self.spotify_mode:
            self.hub.spotify.set_volume(value)
        else:
            self.hub.set_volume(value)

    def _set_volume_quietly(self, value):
        if abs(self.volume.value - value) > 0.5:
            self._volume_from_user = False
            self.volume.value = value
            self._volume_from_user = True

    def _cover_ready(self, path, url):
        if url != self.cover_url:
            return                                  # the song changed while downloading
        try:
            texture = CoreImage(path).texture
        except Exception as error:
            print("Couldn't show album art on the record:", error)
            return
        self.turntable.record.set_cover(texture)
        try:
            self.cover_colour = vivid(average_colour(texture))
        except Exception:
            self.cover_colour = None

    def _which_record(self, hub):
        """Spotify's record while Spotify mode is on (shared with the night screen)."""
        self.spotify_mode = hub.spotify_mode
        return self.spotify_mode

    def _common(self, hub, now):
        date = now.strftime("%A %d %B").replace(" 0", " ")
        self.date_label.text = date + ("   ·" if hub.weather_text else "")
        self.top_weather.text = hub.weather_text or ""     # e.g. "London 7° cloudy"
        self.weather_icon.kind = hub.weather_kind if hub.weather_text else ""
        self.weather_icon.width = 28 if self.weather_icon.kind else 0
        self.time_label.text = now.strftime("%H:%M")
        self.weather_label.text = hub.weather_text or ""
        self.alarm_pill.text = hub.alarm_short_text()
        self.spotify_badge.set_selected(hub.spotify_mode)

    def refresh(self, hub, now):
        if self._which_record(hub):
            self.refresh_spotify(hub, now)
            return
        self._common(hub, now)
        name = hub.current_station
        playing = hub.playing_radio
        _, colour = station_style(name, hub.station_names().index(name))
        if hub.alarm_tone_playing:
            self.now_label.text = spaced("Alarm ringing")
        elif playing:
            self.now_label.text = spaced("Now playing") + "   ·   " + spaced(name)
        else:
            self.now_label.text = spaced("Paused") + "   ·   " + spaced(name)
        song = hub.song if playing and not hub.alarm_tone_playing else None
        if song:
            self.song_label.text, self.artist_label.text = song
        else:
            self.song_label.text = name
            self.artist_label.text = "live radio" if playing else ""
        self._progress_wanted = False
        self.progress.opacity = 0
        self._show_save(bool(song) and not hub.radio_song_saved(song))   # real, unsaved songs only
        self.play_button.icon = "pause" if playing else "play"
        self.set_glow(colour)
        self._tint(colour)
        self.turntable.set_playing(playing)
        record = self.turntable.record
        if record.station is None:
            record.set_station(name, colour)            # first start: no animation
        elif record.station != name and (self.turntable.pending is None
                                         or self.turntable.pending[0] != name):
            self.turntable.swap_to(name, colour)
        for button in self.record_buttons:
            button.set_selected(button.name == name)
        self.station_label.text = spaced(name)
        self._set_volume_quietly(hub.settings["volume"])

    def refresh_spotify(self, hub, now):
        link = hub.spotify
        self._common(hub, now)
        playing = link.playing()
        t = link.track
        where = link.context or "Spotify"
        lead = "Now playing" if playing else "Paused"
        self.now_label.text = spaced(lead) + "   ·   " + spaced("Spotify") + "   ·   " + spaced(where)
        self.song_label.text = t["title"] or "Spotify"
        self.artist_label.text = t["artists"] + ("  ·  " + t["album"] if t.get("album") else "")
        if hub.is_enhanced_pick():
            self.artist_label.text += "  ·  enhanced pick"
        self._show_save(bool(t.get("uri")) and hub.song_in_playing_playlist() is not True)
        duration = t.get("duration") or 0
        self._progress_wanted = bool(duration)
        self.progress.opacity = 1 if (duration and hub.controls_visible) else 0
        self.progress.fraction = link.position_ms() / duration if duration else 0
        self.play_button.icon = "pause" if playing else "play"
        url = t["cover"]
        if url != self.cover_url:                  # new album: its cover on the label
            self.cover_url = url
            self.cover_colour = None
            if url:
                fetch_cover(url, lambda path, u=url: self._cover_ready(path, u))
            else:
                self.turntable.record.set_cover(None)
        colour = self.cover_colour or SPOTIFY_GREEN
        self.set_glow(colour)
        self._tint(colour)
        self.turntable.set_playing(playing)
        record = self.turntable.record
        if record.station is None:
            record.set_station(SPOTIFY_RECORD, SPOTIFY_GREEN)
        elif record.station != SPOTIFY_RECORD and (self.turntable.pending is None
                                                   or self.turntable.pending[0] != SPOTIFY_RECORD):
            self.turntable.swap_to(SPOTIFY_RECORD, SPOTIFY_GREEN)
        for button in self.record_buttons:
            button.set_selected(False)
        self.station_label.text = "Tap a station for the radio"
        self._set_volume_quietly(link.volume)


class NightScreen(Screen):
    def __init__(self, hub, **kwargs):
        super().__init__(name="night", **kwargs)
        self.hub = hub
        self.sky = NightSky()
        self.add_widget(self.sky)
        layer = FloatLayout()

        text = BoxLayout(orientation="vertical", size_hint=(0.42, 0.5),
                         pos_hint={"x": 0.04, "top": 0.92})
        self.time_label = TapLabel(font_name=night_font(), font_size="160sp", color=NIGHT_TEXT,
                                   halign="left", valign="middle", size_hint_y=0.56,
                                   on_press=lambda b: hub.swap_scene())
        self.time_label.bind(size=self.time_label.setter("text_size"))
        self.date_label = left_label(font_size="22sp", color=NIGHT_DIM, size_hint_y=0.16)
        self.weather_label = left_label(font_size="18sp", color=NIGHT_DIM,
                                        shorten=True, shorten_from="right")
        self.weather_icon = WeatherIcon(size_hint=(None, None), size=(30, 30),
                                        pos_hint={"center_y": 0.5})
        self.weather_icon.colour = NIGHT_DIM
        weather_row = BoxLayout(size_hint_y=0.14, spacing=8)
        weather_row.add_widget(self.weather_icon)
        weather_row.add_widget(self.weather_label)
        self.moon_label = left_label(font_size="18sp", color=rgb("#5f70a8"), size_hint_y=0.14)
        for widget in (self.time_label, self.date_label, weather_row, self.moon_label):
            text.add_widget(widget)
        layer.add_widget(text)

        # One frosted strip with outlined buttons (matches the vinyl screen)
        bar = GlassPanel(size_hint=(0.95, None), height=100, spacing=12,
                         padding=[16, 8, 16, 8], pos_hint={"center_x": 0.5, "y": 0.03})
        self.bar = bar
        clear = (0, 0, 0, 0)
        outline = list(NIGHT_DIM[:3]) + [0.55]
        self.alarm_pill = GlassPill(size_hint=(None, None), size=(170, 58), color=NIGHT_TEXT,
                                    font_size="16sp", pos_hint={"center_y": 0.5},
                                    on_press=lambda b: hub.open_alarm())
        self.sleep_pill = GlassPill(size_hint=(None, None), size=(120, 58), color=NIGHT_TEXT,
                                    font_size="16sp", pos_hint={"center_y": 0.5},
                                    on_press=lambda b: hub.cycle_sleep())
        bar.add_widget(self.alarm_pill)
        bar.add_widget(self.sleep_pill)
        gear = IconButton(icon="dots", size_hint=(None, None), size=(58, 58), bg=clear,
                          fg=NIGHT_TEXT, pos_hint={"center_y": 0.5},
                          on_press=lambda b: hub.open_settings())
        bar.add_widget(gear)
        bar.add_widget(SpotifyButton(size_hint=(None, None), size=(58, 58),
                                     pos_hint={"center_y": 0.5},
                                     on_press=lambda b: hub.open_spotify()))
        # Only shown while Spotify is on: tap to go back to the radio
        self.radio_pill = GlassPill(text="Radio", size_hint=(None, None), size=(0, 58),
                                    color=NIGHT_TEXT, font_size="16sp",
                                    pos_hint={"center_y": 0.5}, opacity=0, disabled=True,
                                    on_press=lambda b: hub.back_to_radio())
        bar.add_widget(self.radio_pill)
        bar.add_widget(Widget())
        bar.add_widget(IconButton(icon="prev", size_hint=(None, None), size=(64, 64),
                                  bg=clear, fg=NIGHT_TEXT, pos_hint={"center_y": 0.5},
                                  on_press=lambda b: self._skip(-1)))
        station = BoxLayout(orientation="vertical", size_hint_x=None, width=200, padding=[0, 4])
        self.station_block = station

        def line(**kwargs):
            label = Label(halign="center", valign="middle", shorten=True,
                          shorten_from="right", **kwargs)
            label.bind(size=label.setter("text_size"))
            return label

        self.on_air_label = line(text="ON AIR", font_size="13sp", color=rgb("#5f70a8"))
        self.station_label = line(font_size="20sp", bold=True, color=NIGHT_TEXT)
        self.artist_label = line(font_size="15sp", color=NIGHT_DIM)
        self.save_button = IconButton(icon="plus", bg=clear, fg=NIGHT_TEXT,
                                      size_hint=(None, None), size=(44, 44),
                                      pos_hint={"center_y": 0.5},
                                      on_press=lambda b: hub.save_song_button())
        self.save_button.ring = NIGHT_DIM
        self.artist_label.size_hint_y = 0.8
        for widget in (self.on_air_label, self.station_label, self.artist_label):
            station.add_widget(widget)
        bar.add_widget(station)
        bar.add_widget(IconButton(icon="next", size_hint=(None, None), size=(64, 64),
                                  bg=clear, fg=NIGHT_TEXT, pos_hint={"center_y": 0.5},
                                  on_press=lambda b: self._skip(1)))
        self.play_button = IconButton(icon="play", size_hint=(None, None), size=(76, 76),
                                      bg=clear, fg=NIGHT_TEXT, pos_hint={"center_y": 0.5},
                                      on_press=lambda b: self._play())
        self.play_button.ring = NIGHT_TEXT
        bar.add_widget(self.play_button)
        bar.add_widget(self.save_button)          # the + sits with the song's buttons
        bar.add_widget(Widget(size_hint_x=None, width=6))
        self.volume = ThinSlider(value=hub.settings["volume"], size_hint_x=None, width=150)
        self.volume.colour = rgb("#b8c4ee")
        self._volume_from_user = True
        self.volume.bind(value=self._volume_moved)
        bar.add_widget(self.volume)
        layer.add_widget(bar)
        self.idle_label = left_label(font_size="17sp", color=rgb("#5f70a8"), opacity=0,
                                     shorten=True, shorten_from="right",
                                     size_hint=(0.8, None), height=34,
                                     pos_hint={"x": 0.045, "y": 0.06})
        layer.add_widget(self.idle_label)
        self.add_widget(layer)

    # While Spotify is on, the arrows, play and volume work Spotify
    def _skip(self, step):
        if self.hub.spotify_mode:
            if step > 0:
                self.hub.spotify.next()
            else:
                self.hub.spotify.previous()
        else:
            self.hub.change_station(step)

    def _play(self):
        if self.hub.spotify_mode:
            self.hub.toggle_spotify()
        else:
            self.hub.toggle_play()

    def _volume_moved(self, slider, value):
        if not self._volume_from_user:
            return
        if self.hub.spotify_mode:
            self.hub.spotify.set_volume(value)
        else:
            self.hub.set_volume(value)

    def _set_volume_quietly(self, value):
        if abs(self.volume.value - value) > 0.5:
            self._volume_from_user = False
            self.volume.value = value
            self._volume_from_user = True

    def _show_spotify_bits(self, on):
        """Makes room for the Radio pill by narrowing the song block and the slider."""
        self.radio_pill.width = 84 if on else 0
        self.radio_pill.opacity = 1 if on else 0
        self.radio_pill.disabled = not on
        self.station_block.width = 175 if on else 200
        self.volume.width = 115 if on else 150

    def refresh(self, hub, now):
        self.time_label.text = now.strftime("%H:%M")
        self.date_label.text = now.strftime("%A %d %B")
        self.weather_label.text = hub.weather_text
        p = hub.moon
        self.moon_label.text = phase_name(p) + " tonight"
        alt = hub.sun_alt
        self.sky.set_sky(sky_from_sun(alt), p, star_level(alt), alt < -15, hub.planets)
        self.alarm_pill.text = hub.alarm_short_text()
        self._idle_text(hub)
        self.alarm_pill.color = NIGHT_TEXT if (hub.settings.get("alarm_on") or hub.snooze_until) else NIGHT_DIM
        self.sleep_pill.text = hub.sleep_text()
        self.sleep_pill.color = NIGHT_TEXT if hub.sleep_until else NIGHT_DIM
        self.weather_icon.kind = hub.weather_kind
        self._show_spotify_bits(hub.spotify_mode)
        if hub.spotify_mode:
            link = hub.spotify
            t = link.track
            where = (link.context or "").upper()
            self.on_air_label.text = "SPOTIFY" + ("  ·  " + where if where else "")
            self.on_air_label.color = SPOTIFY_GREEN
            if t["title"]:
                self.station_label.text = t["title"]
                self.artist_label.text = t["artists"]
                self.artist_label.opacity = 1
            else:
                self.station_label.text = "Spotify"
                self.artist_label.text = ""
                self.artist_label.opacity = 0
            self._show_save(bool(t.get("uri")) and hub.song_in_playing_playlist() is not True)
            playing = link.playing()
            self.play_button.icon = "pause" if playing else "play"
            self._play_colour(SPOTIFY_GREEN)
            self._set_volume_quietly(link.volume)
            return
        self.on_air_label.color = rgb("#5f70a8")
        self._play_colour(NIGHT_TEXT, rgb("#b8c4ee"))
        song = hub.song if hub.playing_radio and not hub.alarm_tone_playing else None
        if song:
            title, artist = song
            self.on_air_label.text = "ON AIR · " + hub.current_station.upper()
            self.station_label.text = title
            self.artist_label.text = artist
            self.artist_label.opacity = 1
        else:
            self.on_air_label.text = "ON AIR"
            self.station_label.text = hub.current_station
            self.artist_label.text = ""
            self.artist_label.opacity = 0
        self._show_save(bool(song) and not hub.radio_song_saved(song))
        self.play_button.icon = "pause" if hub.playing_radio else "play"
        self._set_volume_quietly(hub.settings["volume"])

    def _show_save(self, show):
        self.save_button.opacity = 1 if show else 0
        self.save_button.disabled = not show
        self.save_button.width = 44 if show else 0

    def _play_colour(self, colour, slider=None):
        if self.play_button.fg != list(colour) or getattr(self.play_button, "ring", None) != colour:
            self.play_button.fg = colour
            self.play_button.ring = colour
            self.play_button.draw()
        self.volume.colour = slider or colour

    def _idle_text(self, hub):
        """The faint line left when the bar fades: what's playing."""
        if hub.spotify_mode and hub.spotify.track.get("title"):
            t = hub.spotify.track
            text = "Spotify  ·  {}  —  {}".format(t["title"], t["artists"])
        elif hub.playing_radio and hub.song:
            text = "{}  ·  {}  —  {}".format(hub.current_station, hub.song[0], hub.song[1])
        elif hub.playing_radio:
            text = hub.current_station
        else:
            text = ""
        self.idle_label.text = text

    def set_controls(self, visible):
        Animation.cancel_all(self.bar, "opacity")
        Animation(opacity=1 if visible else 0, d=0.8, t="in_out_sine").start(self.bar)
        self.bar.disabled = not visible
        Animation.cancel_all(self.idle_label, "opacity")
        Animation(opacity=0 if visible else 1, d=0.8, t="in_out_sine").start(self.idle_label)


# ============================================================
#  Alarm page (scroll wheels + recent alarms) and the ringing screen
# ============================================================
RECENT_MAX = 6          # how many recent alarms to remember
WHEEL_ROW = 64          # height of one number on the wheels (pixels)

DAY_LOOK = {"bg": VINYL_BG, "panel": PANEL, "panel2": rgb("#202024"), "text": TEXT,
            "dim": TEXT_DIM, "faint": rgb("#4a4a50"), "accent": rgb("#d4537e"),
            "ok": GREEN}
NIGHT_LOOK = {"bg": rgb("#0a1230"), "panel": NIGHT_PANEL, "panel2": rgb("#0e1738"),
              "text": NIGHT_TEXT, "dim": NIGHT_DIM, "faint": rgb("#34407a"),
              "accent": rgb("#b8c4ee"), "ok": rgb("#3a4a8a")}


def hex_of(colour):
    """Turns a Kivy colour into text like 'f1efe8' for [color=...] markup."""
    return "".join("{:02x}".format(int(c * 255)) for c in colour[:3])


IDLE_SECONDS = 20                     # home screen controls fade after this long untouched
SONG_SHOW_SECONDS = 8                 # ...and come back this long when the song changes
ENHANCED_EVERY = 4                    # enhanced shuffle adds a song about every 4 songs
SPOTIFY_ALARM_WAIT = 15               # seconds to wait for Spotify before the backup tone
SPOTIFY_NAMES = {}                    # playlist uri -> name, for Spotify alarms


def is_spotify_tone(tone):
    return bool(tone) and tone.startswith("spotify:")


def tone_name(file):
    if is_spotify_tone(file):
        return "Spotify · " + SPOTIFY_NAMES.get(file, "playlist")
    for tone_file, name in TONES:
        if tone_file == file:
            return name
    return file


def when_text(date_text):
    """'Today', 'Yesterday', 'Mon', 'Last week' or a date."""
    try:
        day = datetime.strptime(date_text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return ""
    days = (datetime.now().date() - day).days
    if days <= 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if days < 7:
        return day.strftime("%a")
    if days < 14:
        return "Last week"
    return day.strftime("%d %b")


class Wheel(StencilView):
    """A number wheel you can flick up and down. It loops round (59 -> 00)."""
    value = NumericProperty(0)

    def __init__(self, loop, start, look, **kwargs):
        super().__init__(**kwargs)
        self.loop = loop
        self.look = look
        self.value = start
        self.on_change = None
        self._last = (0, 0)
        self._start_y = 0
        self._speed = 0
        with self.canvas.before:                     # the highlight band behind the chosen number
            Color(*look["panel"])
            self._band = RoundedRectangle(radius=[14])
        self.labels = [Label(bold=True) for _ in range(7)]
        for label in self.labels:
            self.add_widget(label)
        self.bind(pos=self.draw, size=self.draw, value=self.draw)

    def number(self):
        return int(round(self.value)) % self.loop

    def draw(self, *args):
        self._band.pos = (self.x + 4, self.center_y - WHEEL_ROW / 2 - 4)
        self._band.size = (self.width - 8, WHEEL_ROW + 8)
        base = math.floor(self.value)
        frac = self.value - base
        for i, label in enumerate(self.labels):
            d = i - 3
            offset = (d - frac) * WHEEL_ROW          # bigger numbers sit lower down
            dist = abs(offset) / WHEEL_ROW
            label.text = "{:02d}".format((base + d) % self.loop)
            label.font_size = 64 if dist < 0.5 else max(30, 56 - dist * 10)
            colour = self.look["text"] if dist < 0.5 else self.look["faint"]
            label.color = list(colour[:3]) + [max(0, 1 - dist * 0.28)]
            label.size = (self.width, WHEEL_ROW)
            label.center = (self.center_x, self.center_y - offset)

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return False
        Animation.cancel_all(self, "value")
        if touch.is_mouse_scrolling:
            step = 1 if touch.button == "scrollup" else -1
            self._glide(round(self.value) + step, 0.2)
            return True
        touch.grab(self)
        self._last = (touch.y, monotonic())
        self._start_y = touch.y
        self._speed = 0
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is not self:
            return False
        now = monotonic()
        last_y, last_time = self._last
        rows = (touch.y - last_y) / WHEEL_ROW
        self.value += rows                           # drag up = bigger numbers
        self._speed = rows / max(0.001, now - last_time)
        self._last = (touch.y, now)
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        if abs(touch.y - self._start_y) < 10:        # a tap, not a drag
            steps = round((self.center_y - touch.y) / WHEEL_ROW)
            self._glide(round(self.value) + steps, 0.3)
            return True
        if monotonic() - self._last[1] > 0.12:       # finger stopped before letting go
            self._speed = 0
        self._glide(round(self.value + self._speed * 0.18), 0.35)
        return True

    def _glide(self, target, seconds):
        Animation.cancel_all(self, "value")
        anim = Animation(value=target, d=seconds, t="out_cubic")
        anim.bind(on_complete=lambda *a: self._settled())
        anim.start(self)

    def _settled(self):
        self.value = self.number()
        if self.on_change:
            self.on_change()

    def go_to(self, number):
        """Spin the short way round to a number."""
        diff = (number - self.number()) % self.loop
        if diff > self.loop / 2:
            diff -= self.loop
        self._glide(round(self.value) + diff, 0.45)


class BackButton(ButtonBehavior, Widget):
    """A round button with a drawn back arrow."""

    def __init__(self, look, **kwargs):
        super().__init__(**kwargs)
        self.look = look
        self.bind(pos=self.draw, size=self.draw, state=self.draw)

    def draw(self, *args):
        self.canvas.clear()
        d = min(self.width, self.height)
        cx, cy = self.center
        s = d * 0.2
        shade = 0.75 if self.state == "down" else 1.0
        r, g, b, a = self.look["panel"]
        with self.canvas:
            Color(r * shade, g * shade, b * shade, a)
            Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d))
            Color(*self.look["text"])
            width = max(1.5, d * 0.045)
            Line(points=[cx - s * 1.1, cy, cx + s * 1.1, cy], width=width, cap="round")
            Line(points=[cx - s * 0.2, cy + s * 0.9, cx - s * 1.1, cy, cx - s * 0.2, cy - s * 0.9],
                 width=width, cap="round", joint="round")


class ReleaseSlider(Slider):
    """A slider that tells you when the finger lets go."""

    def __init__(self, released=None, **kwargs):
        self._released = released
        super().__init__(**kwargs)

    def on_touch_up(self, touch):
        letting_go = touch.grab_current is self
        result = super().on_touch_up(touch)
        if letting_go and self._released is not None:
            self._released(self.value)
        return result


class ToggleSwitch(ButtonBehavior, Widget):
    active = BooleanProperty(True)

    def __init__(self, look, **kwargs):
        super().__init__(**kwargs)
        self.look = look
        self.bind(pos=self.draw, size=self.draw, active=self.draw)

    def draw(self, *args):
        self.canvas.clear()
        h = self.height
        knob = h - 8
        with self.canvas:
            Color(*(self.look["ok"] if self.active else self.look["faint"]))
            RoundedRectangle(pos=self.pos, size=self.size, radius=[h / 2])
            Color(*self.look["text"])
            x = self.right - 4 - knob if self.active else self.x + 4
            Ellipse(pos=(x, self.y + 4), size=(knob, knob))


class RecentCard(ButtonBehavior, BoxLayout):
    """One recent alarm: big time, then tone and when you last used it."""

    def __init__(self, entry, look, selected, editing=False, **kwargs):
        editing = editing and not entry.get("placeholder")
        right_gap = 62 if editing else 16              # keep text clear of the delete circle
        super().__init__(orientation="vertical", padding=[16, 8, right_gap, 8], **kwargs)
        self.entry = entry
        self.look = look
        self.selected = selected
        self.editing = editing
        self.add_widget(left_label(text=entry["time"], font_size="30sp", bold=True,
                                   color=look["text"]))
        when = when_text(entry.get("date"))
        detail = tone_name(entry["tone"])
        if when:
            detail += "  [color={}]· {}[/color]".format(hex_of(look["dim"]), when)
        self.add_widget(left_label(text=detail, markup=True, font_size="15sp",
                                   color=look["text"], shorten=True,
                                   shorten_from="right"))
        self.bind(pos=self.draw, size=self.draw, state=self.draw)

    def on_delete_circle(self, pos):
        """True if a tap landed on the delete circle (with a little room to spare)."""
        r = 17
        cx, cy = self.right - r - 14, self.center_y
        return self.editing and math.hypot(pos[0] - cx, pos[1] - cy) <= r + 12

    def draw(self, *args):
        self.canvas.before.clear()
        shade = 0.8 if self.state == "down" else 1.0
        r, g, b, a = self.look["panel"]
        with self.canvas.before:
            Color(r * shade, g * shade, b * shade, a)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[14])
            if self.selected:
                Color(*self.look["accent"])
                Line(rounded_rectangle=(self.x + 1, self.y + 1, self.width - 2,
                                        self.height - 2, 14), width=2)
        self.canvas.after.clear()
        if self.editing:                       # thin outlined circle with an x
            r = 17
            cx, cy = self.right - r - 14, self.center_y
            dim = self.look["dim"]
            with self.canvas.after:
                if self.state == "down":
                    Color(*STOP_RED)
                    Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r))
                Color(dim[0], dim[1], dim[2], 0.6)
                Line(circle=(cx, cy, r), width=1.3)
                Color(*self.look["text"])
                k = r * 0.38
                Line(points=[cx - k, cy - k, cx + k, cy + k], width=1.4, cap="round")
                Line(points=[cx - k, cy + k, cx + k, cy - k], width=1.4, cap="round")


class AlarmPage(FloatLayout):
    """Full-screen alarm page. Every change takes effect straight away."""

    def __init__(self, hub, look, **kwargs):
        super().__init__(**kwargs)
        self.hub = hub
        self.look = look
        s = hub.settings
        hour, minute = (int(x) for x in s["alarm_time"].split(":"))
        self.tone = s["alarm_tone"]
        self.start = (s["alarm_time"], s["alarm_tone"])     # to see if anything changed
        self.edit_selected = None                          # recent alarm chosen in edit mode
        with self.canvas.before:
            Color(*look["bg"])
            self._bg = Rectangle()
        self.bind(pos=self._fill, size=self._fill)

        page = BoxLayout(orientation="vertical", padding=[24, 18, 24, 18], spacing=14)

        # --- Top bar ---
        top = BoxLayout(size_hint_y=None, height=58, spacing=12)
        top.add_widget(BackButton(look, size_hint=(None, None), size=(58, 58),
                                  pos_hint={"center_y": 0.5},
                                  on_press=lambda b: hub.close_alarm_page()))
        top.add_widget(Label(text="Alarm", font_size="24sp", bold=True, color=look["text"]))
        self.on_label = Label(font_size="18sp", color=look["dim"], size_hint_x=None, width=56)
        top.add_widget(self.on_label)
        self.switch = ToggleSwitch(look, active=s["alarm_on"], size_hint=(None, None),
                                   size=(84, 46), pos_hint={"center_y": 0.5})
        self.switch.bind(on_press=self.flip)
        top.add_widget(self.switch)
        page.add_widget(top)

        # --- Wheels on the left, recent alarms on the right ---
        middle = BoxLayout(spacing=18)
        left = BoxLayout(orientation="vertical", size_hint_x=1.05, padding=[0, 6, 0, 12])
        with left.canvas.before:
            Color(*look["panel2"])
            self._left_bg = RoundedRectangle(radius=[20])
        self.wheels = BoxLayout(spacing=6)
        self.wheels.add_widget(Widget())
        self.hour_wheel = Wheel(24, hour, look, size_hint_x=None, width=130)
        self.wheels.add_widget(self.hour_wheel)
        self.wheels.add_widget(Label(text=":", font_size="60sp", bold=True,
                                     color=look["text"], size_hint_x=None, width=30))
        self.minute_wheel = Wheel(60, minute, look, size_hint_x=None, width=130)
        self.wheels.add_widget(self.minute_wheel)
        self.wheels.add_widget(Widget())
        left.add_widget(self.wheels)
        self.countdown = Label(markup=True, font_size="17sp", color=look["text"],
                               size_hint_y=None, height=34)
        left.add_widget(self.countdown)
        self.left_panel = left
        left.bind(pos=self._place_panel, size=self._place_panel)
        middle.add_widget(left)

        right = BoxLayout(orientation="vertical", spacing=8)
        header = BoxLayout(size_hint_y=None, height=40, spacing=10)
        header.add_widget(left_label(text="Recent alarms", font_size="16sp", color=look["dim"]))
        self.editing = False
        self.edit_pill = Pill(text="Edit", font_size="16sp", size_hint_x=None, width=110,
                              bg=look["panel"], color=look["text"],
                              on_press=lambda b: self.toggle_edit())
        header.add_widget(self.edit_pill)
        right.add_widget(header)
        self.grid = GridLayout(cols=2, rows=3, spacing=10)
        right.add_widget(self.grid)
        middle.add_widget(right)
        page.add_widget(middle)

        # --- Tone strip and Save ---
        bottom = BoxLayout(size_hint_y=None, height=64, spacing=12)
        bottom.add_widget(Label(text="Tone", font_size="16sp", color=look["dim"],
                                size_hint_x=None, width=50))
        self.scroller = ScrollView(do_scroll_y=False, bar_width=0)
        strip = BoxLayout(size_hint_x=None, spacing=10, padding=[0, 6])
        strip.bind(minimum_width=strip.setter("width"))
        self.tone_pills = {}
        for file, name in TONES:
            pill = Pill(text=name, font_size="17sp", size_hint_x=None, width=140,
                        on_press=lambda b, f=file: self.pick_tone(f))
            pill.bind(texture_size=lambda p, ts: setattr(p, "width", ts[0] + 44))
            strip.add_widget(pill)
            self.tone_pills[file] = pill
        # Wake up to a Spotify playlist
        self.spotify_pill = Pill(text="Spotify", font_size="17sp", size_hint_x=None, width=140,
                                 on_press=lambda b: hub.open_alarm_spotify(self))
        self.spotify_pill.bind(texture_size=lambda p, ts: setattr(p, "width", ts[0] + 44))
        strip.add_widget(self.spotify_pill)
        self.scroller.add_widget(strip)
        bottom.add_widget(self.scroller)
        page.add_widget(bottom)
        self.add_widget(page)

        self._apply_soon = Clock.create_trigger(self.apply, 0.6)   # waits for both wheels
        self.hour_wheel.on_change = self._apply_soon
        self.minute_wheel.on_change = self._apply_soon
        self.refresh()
        self._tick = Clock.schedule_interval(lambda dt: self.refresh(), 30)
        Clock.schedule_once(self._show_chosen_tone, 0.3)
        for delay in (0, 0.15, 0.5):
            Clock.schedule_once(self._line_up_wheels, delay)

    def _line_up_wheels(self, dt):
        for wheel in (self.hour_wheel, self.minute_wheel):
            wheel.value = wheel.number()
            wheel.draw()

    # --- Drawing helpers ---
    def _fill(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size

    def _place_panel(self, *args):
        left = self.left_panel
        self._left_bg.pos = left.pos
        self._left_bg.size = left.size

    def _show_chosen_tone(self, dt):
        pill = self.spotify_pill if is_spotify_tone(self.tone) else self.tone_pills.get(self.tone)
        if pill is not None:
            self.scroller.scroll_to(pill, padding=40, animate=False)

    # Touches never reach the screens behind this page
    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True

    # --- Actions ---
    def chosen_time(self):
        return "{:02d}:{:02d}".format(self.hour_wheel.number(), self.minute_wheel.number())

    def apply(self, *args):
        """Sets the alarm to what's on the page right now. In edit mode, with a recent
        alarm chosen, the wheels change that alarm's time instead."""
        if self.editing and self.edit_selected:
            new = self.chosen_time()
            if new != self.edit_selected:
                self.hub.retime_recent(self.edit_selected, new)
                self.edit_selected = new
            self.refresh()
            return
        self.hub.apply_alarm(self.chosen_time(), self.tone, self.switch.active)
        self.refresh()

    def changed(self):
        s = self.hub.settings
        return (s["alarm_time"], s["alarm_tone"]) != self.start

    def flip(self, *args):
        self.switch.active = not self.switch.active
        self.apply()

    def pick_tone(self, file):
        self.hub.preview_tone(file)
        if self.editing:
            if self.edit_selected:                 # give the chosen recent alarm this tone
                self.hub.set_recent_tone(self.edit_selected, file)
                if self.edit_selected == self.chosen_time():
                    self.tone = file
            self.refresh()
        else:
            self.tone = file
            self.apply()

    def toggle_edit(self):
        self.editing = not self.editing
        if not self.editing and self.edit_selected:
            # back to the alarm that's set
            s = self.hub.settings
            hour, minute = (int(x) for x in s["alarm_time"].split(":"))
            self.tone = s["alarm_tone"]
            self.hour_wheel.go_to(hour)
            self.minute_wheel.go_to(minute)
        self.edit_selected = None
        self.refresh()

    def tap_recent(self, card):
        if not self.editing:
            self.load_recent(card)
            return
        if card.entry.get("placeholder"):
            return
        touch = getattr(card, "last_touch", None)
        if touch is not None and card.on_delete_circle(touch.pos):
            self.hub.delete_recent(card.entry["time"])
            if self.edit_selected == card.entry["time"]:
                self.edit_selected = None
            if not self.hub.recent_alarms():
                self.editing = False                # nothing left to edit
        else:
            self.edit_selected = card.entry["time"]  # choose it: the wheels and tones now edit it
            hour, minute = (int(x) for x in card.entry["time"].split(":"))
            self.hour_wheel.go_to(hour)
            self.minute_wheel.go_to(minute)
        self.refresh()

    def load_recent(self, card):
        hour, minute = (int(x) for x in card.entry["time"].split(":"))
        self.tone = card.entry["tone"]
        self.hour_wheel.go_to(hour)                # the alarm updates when the wheels stop
        self.minute_wheel.go_to(minute)
        self._apply_soon()

    def stop_ticking(self):
        self._tick.cancel()

    def refresh(self, *args):
        look = self.look
        chosen = self.chosen_time()
        self.on_label.text = "On" if self.switch.active else "Off"

        if self.switch.active:
            now = datetime.now()
            hour, minute = (int(x) for x in chosen.split(":"))
            ring = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if ring <= now:
                ring += timedelta(days=1)
            minutes = math.ceil((ring - now).total_seconds() / 60)
            day = "today" if ring.date() == now.date() else "tomorrow"
            self.countdown.text = "Rings in [b]{} h {} min[/b]  [color={}]· {}[/color]".format(
                minutes // 60, minutes % 60, hex_of(look["dim"]), day)
        else:
            self.countdown.text = "[color={}]Alarm is off[/color]".format(hex_of(look["dim"]))

        if self.editing:
            chosen_entry = next((r for r in self.hub.recent_alarms()
                                 if r.get("time") == self.edit_selected), None)
            shown_tone = chosen_entry["tone"] if chosen_entry else None
        else:
            shown_tone = self.tone
        for file, pill in self.tone_pills.items():
            if file == shown_tone:
                pill.bg = look["accent"]
                pill.color = rgb("#18181b")
            else:
                pill.bg = look["panel"]
                pill.color = look["text"]
        if is_spotify_tone(shown_tone):
            self.spotify_pill.text = tone_name(shown_tone)
            self.spotify_pill.bg = SPOTIFY_GREEN
            self.spotify_pill.color = rgb("#04342c")
        else:
            self.spotify_pill.text = "Spotify"
            self.spotify_pill.bg = look["panel"]
            self.spotify_pill.color = look["text"]

        self.edit_pill.text = "Done" if self.editing else "Edit"
        self.edit_pill.bg = look["accent"] if self.editing else look["panel"]
        self.edit_pill.color = rgb("#18181b") if self.editing else look["text"]
        entries = self.hub.recent_alarms() or [
            {"time": self.hub.settings["alarm_time"], "tone": self.hub.settings["alarm_tone"],
             "placeholder": True}]
        self.grid.clear_widgets()
        for entry in entries[:RECENT_MAX]:
            if self.editing:
                selected = entry["time"] == self.edit_selected
            else:
                selected = entry["time"] == chosen and entry["tone"] == self.tone
            self.grid.add_widget(RecentCard(entry, look, selected, self.editing,
                                            on_press=self.tap_recent))
        for _ in range(RECENT_MAX - len(entries[:RECENT_MAX])):
            self.grid.add_widget(Widget())                # keep empty slots in place


FONT_FOLDER = os.path.join(FOLDER, "fonts")
_ALARM_FONT = None


def alarm_font():
    """Quattrocento for the alarm screen: the Regular and Bold files from
    ~/music_console/fonts if they're there, otherwise the Pi's own copy
    (sudo apt install fonts-quattrocento), otherwise the normal font."""
    global _ALARM_FONT
    if _ALARM_FONT is None:
        def first(patterns):
            for pattern in patterns:
                found = sorted(glob.glob(pattern, recursive=True))
                if found:
                    return found[0]
            return None
        regular = first([os.path.join(FONT_FOLDER, "Quattrocento-Regular.*"),
                         os.path.join(FONT_FOLDER, "Quattrocento*Regular*"),
                         "/usr/share/fonts/**/Quattrocento-Regular.*"])
        bold = first([os.path.join(FONT_FOLDER, "Quattrocento-Bold.*"),
                      os.path.join(FONT_FOLDER, "Quattrocento*Bold*"),
                      "/usr/share/fonts/**/Quattrocento-Bold.*"])
        _ALARM_FONT = ""
        if regular or bold:
            try:
                LabelBase.register("AlarmSerif", fn_regular=regular or bold,
                                   fn_bold=bold or regular)
                _ALARM_FONT = "AlarmSerif"
            except Exception as error:
                print("Couldn't load the alarm font:", error)
    return _ALARM_FONT or "Roboto"


_NIGHT_FONT = None


def night_font():
    """Italiana for the night clock (Italiana-Regular.ttf in ~/music_console/fonts),
    otherwise the normal font."""
    global _NIGHT_FONT
    if _NIGHT_FONT is None:
        found = sorted(glob.glob(os.path.join(FONT_FOLDER, "Italiana*.*")))
        _NIGHT_FONT = ""
        if found:
            try:
                LabelBase.register("NightClock", fn_regular=found[0])
                _NIGHT_FONT = "NightClock"
            except Exception as error:
                print("Couldn't load the night clock font:", error)
    return _NIGHT_FONT or "Roboto"


SUN_COLOURS = (rgb("#854f0b"), rgb("#ba7517"), rgb("#ef9f27"))
SUN_SIZES = (1.5, 1.0, 0.56)            # glow widths, as a share of the screen width
SUN_START = (-1.18, -0.86, -0.48)       # where each glow's bottom edge starts (share of height)
SUN_RISE = (0.40, 0.42, 0.40)           # how far each one climbs during the fade-in
CREAM = rgb("#faeeda")
AMBER = rgb("#fac775")


class SnoozeButton(ButtonBehavior, BoxLayout):
    """See-through pill with a cream outline: 'Snooze' and '9 more minutes'."""

    def __init__(self, font, **kwargs):
        super().__init__(orientation="vertical", padding=[0, 18, 0, 18], **kwargs)
        self.add_widget(Label(text="Snooze", font_name=font, bold=True, font_size="34sp",
                              color=CREAM))
        self.add_widget(Label(text="{} more minutes".format(SNOOZE_MINUTES), font_name=font,
                              font_size="17sp", color=AMBER, size_hint_y=0.6))
        self.bind(pos=self._draw, size=self._draw, state=self._draw)

    def _draw(self, *args):
        self.canvas.before.clear()
        r = self.height / 2
        with self.canvas.before:
            Color(CREAM[0], CREAM[1], CREAM[2], 0.24 if self.state == "down" else 0.12)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[r])
            Color(*CREAM)
            Line(rounded_rectangle=(self.x, self.y, self.width, self.height, r), width=1.5)


class RingOverlay(FloatLayout):
    """The alarm screen: a sunrise that climbs and brightens while the alarm fades in,
    the time in Quattrocento, the date and weather, what's playing, Snooze and Stop."""

    def __init__(self, hub, **kwargs):
        super().__init__(**kwargs)
        self.hub = hub
        font = alarm_font()
        self.started = time_module.time()
        self.cover_url = None
        self.cover = None
        with self.canvas.before:
            self._bg_colour = Color(*rgb("#1a1010"))
            self._bg = Rectangle()
            self._glows = []
            for colour in SUN_COLOURS:
                c = Color(colour[0], colour[1], colour[2], 0.35)
                e = Ellipse()
                self._glows.append((c, e))
        self.bind(pos=self._draw, size=self._draw)

        self.date_label = Label(font_name=font, font_size="22sp", color=AMBER,
                                size_hint=(1, None), height=40,
                                pos_hint={"center_x": 0.5, "top": 0.97})
        self.add_widget(self.date_label)
        self.time_label = Label(font_name=font, font_size="150sp", color=CREAM,
                                size_hint=(1, 0.32), pos_hint={"center_x": 0.5, "top": 0.9})
        self.add_widget(self.time_label)

        # what's playing: a little cover (Spotify) and a line of text
        self.song_box = BoxLayout(size_hint=(None, None), size=(560, 58), spacing=14,
                                  padding=[8, 6, 22, 6],
                                  pos_hint={"center_x": 0.5, "center_y": 0.5})
        with self.song_box.canvas.before:
            Color(0.1, 0.06, 0.06, 0.35)
            self._song_bg = RoundedRectangle(radius=[29])
        self.song_box.bind(pos=self._draw_song, size=self._draw_song)
        self.cover_spot = Widget(size_hint=(None, None), size=(46, 46),
                                 pos_hint={"center_y": 0.5})
        self.cover_spot.bind(pos=self._draw_song, size=self._draw_song)
        self.song_box.add_widget(self.cover_spot)
        words = BoxLayout(orientation="vertical")
        self.hello = left_label(text="Good morning", font_name=font, bold=True,
                                font_size="19sp", color=CREAM)
        self.song_label = left_label(font_name=font, font_size="17sp", color=AMBER,
                                     shorten=True, shorten_from="right")
        words.add_widget(self.hello)
        words.add_widget(self.song_label)
        self.song_box.add_widget(words)
        self.add_widget(self.song_box)

        buttons = BoxLayout(size_hint=(0.84, 0.22), spacing=36,
                            pos_hint={"center_x": 0.5, "y": 0.07})
        buttons.add_widget(SnoozeButton(font, on_press=lambda b: hub.snooze_alarm()))
        stop = Pill(text="Stop", font_name=font, bold=True, font_size="48sp", bg=CREAM,
                    color=rgb("#633806"), size_hint_x=1.6,
                    on_press=lambda b: hub.stop_alarm())
        stop.full_round = True
        buttons.add_widget(stop)
        self.add_widget(buttons)
        self._rise_event = Clock.schedule_interval(self._rise, 1 / 15)
        self._draw()

    # --- the sunrise ---
    def progress(self):
        return min(1.0, (time_module.time() - self.started) / FADE_IN_SECONDS)

    def _rise(self, dt):
        self._draw()
        if self.progress() >= 1:
            self._rise_event = None
            return False
        return True

    def stop(self):
        if self._rise_event is not None:
            self._rise_event.cancel()
            self._rise_event = None

    def _draw(self, *args):
        t = self.progress()
        self._bg.pos = self.pos
        self._bg.size = self.size
        dark, warm = rgb("#1a1010"), rgb("#2c1a12")
        self._bg_colour.rgba = [dark[i] + (warm[i] - dark[i]) * t for i in range(3)] + [1]
        w, h = self.width, self.height
        for i, (colour, ellipse) in enumerate(self._glows):
            d = w * SUN_SIZES[i]
            bottom = self.y + h * (SUN_START[i] + SUN_RISE[i] * t)
            ellipse.pos = (self.center_x - d / 2, bottom)
            ellipse.size = (d, d)
            colour.a = 0.35 + 0.45 * t

    def _draw_song(self, *args):
        self._song_bg.pos = self.song_box.pos
        self._song_bg.size = self.song_box.size
        spot = self.cover_spot
        spot.canvas.before.clear()
        with spot.canvas.before:
            if self.cover is not None:
                Color(1, 1, 1, 1)
                RoundedRectangle(texture=self.cover, pos=spot.pos, size=spot.size, radius=[8])
            else:
                Color(*rgb("#d85a30"))
                RoundedRectangle(pos=spot.pos, size=spot.size, radius=[8])

    def _cover_ready(self, path, url):
        if url != self.cover_url:
            return
        try:
            self.cover = CoreImage(path).texture
        except Exception:
            self.cover = None
        self._draw_song()

    # --- every second ---
    def refresh(self, hub, now):
        self.time_label.text = now.strftime("%H:%M")
        date = now.strftime("%A %d %B").replace(" 0", " ")
        self.date_label.text = date + ("   ·   " + hub.weather_text if hub.weather_text else "")
        t = hub.spotify.track
        if hub.spotify_alarm and t["title"]:
            self.song_label.text = "{} · {}".format(t["title"], t["artists"]) if t["artists"] else t["title"]
            url = t["cover"]
        elif hub.spotify_alarm:
            self.song_label.text = "Starting " + tone_name(hub.settings["alarm_tone"]) + "..."
            url = ""
        else:
            self.song_label.text = tone_name(hub.ringing_tone)
            url = ""
        show_cover = bool(hub.spotify_alarm)
        self.cover_spot.width = 46 if show_cover else 0
        self.cover_spot.opacity = 1 if show_cover else 0
        if url != self.cover_url:
            self.cover_url = url
            self.cover = None
            self._draw_song()
            if url:
                fetch_cover(url, lambda path, u=url: self._cover_ready(path, u))


# ============================================================
#  The hub: all the behaviour lives here
# ============================================================
class Hub:
    def __init__(self, root):
        self.root = root
        self.settings = load_settings()
        self.current_station = self.settings["last_station"]
        self.player = None              # the mpv program playing radio or the alarm tone
        self.playing_radio = False
        self.alarm_tone_playing = False
        self.preview_player = None
        self.alarm_done = False
        self.snooze_until = None
        self.sleep_until = None
        self.sleep_index = 0
        self.fade_event = None
        self.fade_level = 0.0
        self.override = None            # scene chosen by tapping the clock
        self.last_scheduled = None
        self.moon = 0.25
        self.moon_checked = None
        self.sun_alt = -30.0
        self.sun_checked = None
        self.planets = []
        self.backlight = find_backlight()
        self.dimmed = False
        self.bright_until = None
        self.no_dim_until = None
        self.dim_overlay = DimOverlay()
        self.apply_screen_level()                  # her chosen brightness from the start
        self.spotify = SpotifyLink()
        self.spotify_web = SpotifyWeb()
        self.pairer = SoloistPairer()
        self.spotify_alarm = False     # True while the alarm is playing a Spotify playlist
        self.ringing_tone = ""
        self.spotify_backup_event = None
        self.alarm_spotify_volume = None
        self.sunrise_event = None
        SPOTIFY_NAMES.update(self.settings.get("spotify_names") or {})
        self.spotify_mode = False      # True while Spotify is the thing on (both home screens)
        self.controls_visible = True
        self.last_touch = time_module.time()
        self._song_key = None
        self.enhanced_shuffle = False
        self.enhanced_added = set()    # songs enhanced shuffle slipped in
        self._enh_count = 0
        self._enh_last = None
        self._enh_busy = False
        self._enh_tracks = {}
        self._enh_unusable = set()
        self._source_station = None
        self.setup_panel = None
        self.add_panel = None
        self.spotify_open = False
        self.spotify_was_playing = False
        self.song = None                 # (title, artist) from the station, if it sends one
        self.weather_text = ""
        self.weather_kind = ""
        threading.Thread(target=self._song_loop, daemon=True).start()
        threading.Thread(target=self._weather_loop, daemon=True).start()
        set_backlight(self.backlight, 1.0)        # start at full brightness
        self.alarm_page = None
        self.ring = None

        set_system_volume(self.settings["volume"])
        self.screens = ScreenManager(transition=FadeTransition(duration=SCENE_FADE))
        self.day = VinylScreen(self)
        self.night = NightScreen(self)
        self.screens.add_widget(self.day)
        self.screens.add_widget(self.night)
        self.spotify_screen = SpotifyScreen(self)
        self.screens.add_widget(self.spotify_screen)
        root.add_widget(self.screens)
        root.add_widget(self.dim_overlay)
        now = datetime.now()
        self.update_moon(now)
        self.screens.current = self.scheduled_scene(now)
        self.last_scheduled = self.screens.current
        self.update(0)
        Clock.schedule_interval(self.update, 1)

    # --- Helpers ---
    def station_names(self):
        return list(self.settings["stations"])

    # --- Quiet home screens: controls fade when left alone ---
    def _home_clear(self):
        """True when only a home screen is showing (no page, panel or alarm on top)."""
        if self.spotify_open:
            return False
        return all(w is self.screens or w is self.dim_overlay for w in self.root.children)

    def wake_controls(self):
        """Any touch. Returns True if it should only bring the controls back."""
        self.last_touch = time_module.time()
        if self.controls_visible:
            return False
        self._set_controls(True)
        return self._home_clear()

    def _set_controls(self, visible):
        if visible == self.controls_visible:
            return
        self.controls_visible = visible
        self.day.set_controls(visible)
        self.night.set_controls(visible)

    def _idle_step(self):
        key = (self.song, self.spotify.track.get("uri"), self.current_station, self.spotify_mode)
        if key != self._song_key:
            if self._song_key is not None:         # new song or station: show briefly
                self.last_touch = max(self.last_touch,
                                      time_module.time() - IDLE_SECONDS + SONG_SHOW_SECONDS)
                self._set_controls(True)
            self._song_key = key
        if not self._home_clear():
            self._set_controls(True)
            return
        if self.controls_visible and time_module.time() - self.last_touch > IDLE_SECONDS:
            self._set_controls(False)

    # --- The settings page ---
    def open_settings(self):
        if getattr(self, "settings_page", None) is None and self.ring is None:
            look = NIGHT_LOOK if self.screens.current == "night" else DAY_LOOK
            self.settings_page = SettingsPage(self, look)
            self.root.add_widget(self.settings_page)

    # --- Close hub and power off (from settings, each with a confirm pop-up) ---
    def _ask(self, title, message, confirm_text, action, danger=False):
        if getattr(self, "confirm_panel", None) is not None:
            return
        self.confirm_panel = ConfirmPanel(title, message, confirm_text,
                                          on_confirm=action, on_cancel=self.close_confirm,
                                          danger=danger)
        self.root.add_widget(self.confirm_panel)

    def close_confirm(self):
        panel = getattr(self, "confirm_panel", None)
        if panel is not None:
            self.root.remove_widget(panel)
            self.confirm_panel = None

    def ask_close_hub(self):
        self._ask("Close the hub?", "The music stops and the hub closes. "
                  "Restart the Pi to open it again.", "Close hub", self._close_hub)

    def _close_hub(self):
        self.close_confirm()
        App.get_running_app().stop()

    def ask_power_off(self):
        self._ask("Power off?", "The hub shuts the Pi down safely. Wait for the screen "
                  "to go dark before unplugging it.", "Power off", self._power_off,
                  danger=True)

    def _power_off(self):
        """Stops the music, then asks the Pi to shut down properly (like the
        Shutdown menu on the desktop), so nothing on the memory card gets damaged."""
        panel = self.confirm_panel
        panel.message.text = "Shutting down..."
        self.shut_down()
        for command in (["systemctl", "poweroff"], ["sudo", "-n", "systemctl", "poweroff"]):
            try:
                if subprocess.run(command, timeout=10, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL).returncode == 0:
                    return
            except (OSError, subprocess.SubprocessError):
                pass
        panel.message.text = "The Pi wouldn't shut down from here. Try again, or use the desktop menu."

    # --- Wi-Fi and Bluetooth pages (opened from settings) ---
    def page_look(self):
        return NIGHT_LOOK if self.screens.current == "night" else DAY_LOOK

    def open_page(self, page):
        self.root.add_widget(page)

    def close_page(self, page):
        if page.parent is not None:
            self.root.remove_widget(page)

    def open_wifi(self):
        self.open_page(WifiPage(self, self.page_look()))

    def open_bluetooth(self):
        self.open_page(BluetoothPage(self, self.page_look()))

    def refresh_settings(self):
        page = getattr(self, "settings_page", None)
        if page is not None:
            page.refresh()

    def close_settings(self):
        page = getattr(self, "settings_page", None)
        if page is not None:
            self.stop_preview()
            self.root.remove_widget(page)
            self.settings_page = None

    # --- Spotify as one of the stations ---
    def choose_spotify(self):
        """The Spotify badge: switch to Spotify (or open it if it's already on)."""
        link = self.spotify
        if self.spotify_mode or not (link.logged_in and link.track.get("uri")):
            self.open_spotify()
            return
        if self.playing_radio:
            self.stop_radio()
        if not link.playing():
            link.toggle()
        self.spotify_mode = True

    def alarm_short_text(self):
        if self.snooze_until:
            return "Snooze · " + self.snooze_until.strftime("%H:%M")
        if not self.settings["alarm_on"]:
            return "Alarm off"
        return "Alarm " + self.settings["alarm_time"]

    def alarm_text(self):
        if self.snooze_until:
            return "Snoozing · " + self.snooze_until.strftime("%H:%M")
        if not self.settings["alarm_on"]:
            return "Alarm off"
        now = datetime.now()
        hour, minute = (int(x) for x in self.settings["alarm_time"].split(":"))
        ring = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if ring <= now:
            ring += timedelta(days=1)
        minutes = math.ceil((ring - now).total_seconds() / 60)
        if minutes >= 60:
            left = "{} h {} min".format(minutes // 60, minutes % 60)
        else:
            left = "{} min".format(minutes)
        return "Alarm {} · in {}".format(self.settings["alarm_time"], left)

    def alarm_colour(self, on, off):
        if self.snooze_until:
            return SNOOZE_BLUE
        return on if self.settings["alarm_on"] else off

    def sleep_text(self):
        if not self.sleep_until:
            return "Sleep off"
        minutes = max(1, int((self.sleep_until - datetime.now()).total_seconds() // 60) + 1)
        return "Sleep {}m".format(minutes)

    def update_moon(self, now):
        utc = datetime.now(timezone.utc).replace(tzinfo=None)
        self.moon = moon_phase(utc)
        self.planets = visible_planets(utc)
        self.moon_checked = now

    def update_sun(self, now):
        self.sun_alt = sun_altitude(datetime.now(timezone.utc).replace(tzinfo=None))
        self.sun_checked = now

    # --- Every second ---
    def update(self, dt):
        now = datetime.now()
        current = now.strftime("%H:%M")
        s = self.settings

        if s["alarm_on"] and current == s["alarm_time"] and not self.alarm_done and not self.ring:
            self.alarm_done = True
            self.start_alarm()
        if current != s["alarm_time"]:
            self.alarm_done = False
        if self.snooze_until and now >= self.snooze_until:
            self.snooze_until = None
            self.start_alarm()
        if self.sleep_until and now >= self.sleep_until:
            self.sleep_until = None
            self.sleep_index = 0
            self.spotify.pause()
            self.stop_radio()

        # Day / night scene
        scheduled = self.scheduled_scene(now)
        if scheduled != self.last_scheduled:
            self.override = None
            self.last_scheduled = scheduled
        self._watch_soloist(now)
        self._update_source()
        self._enhanced_step()
        self._idle_step()
        playing = self.spotify.playing()
        if playing and not self.spotify_was_playing:   # someone started Spotify
            self.spotify_was_playing = True
            if self.playing_radio:
                self.stop_radio()
            if self.ring is None:
                self.spotify_open = True
        self.spotify_was_playing = playing
        target = "spotify" if self.spotify_open else (self.override or scheduled)
        if self.screens.current != target:
            self.screens.current = target

        if self.moon_checked is None or (now - self.moon_checked).total_seconds() > 600:
            self.update_moon(now)
        if self.sun_checked is None or (now - self.sun_checked).total_seconds() > 60:
            self.update_sun(now)
        self.apply_dimming(now)
        if self.ring:
            self.ring.refresh(self, now)
        self.day.refresh(self, now)
        self.night.refresh(self, now)
        self.spotify_screen.refresh(self, now)
        if getattr(self, "playlist_page", None) is not None:
            self.playlist_page.refresh()
        if self.setup_panel is not None:
            self.setup_panel.refresh()
        if self.add_panel is not None:
            self.add_panel.refresh()
        if getattr(self, "settings_page", None) is not None:
            self.settings_page.refresh()

    def scheduled_scene(self, now):
        t = now.strftime("%H:%M")
        night, day = self.settings["night_starts"], self.settings["day_starts"]
        if night > day:
            is_night = t >= night or t < day
        else:
            is_night = night <= t < day
        return "night" if is_night else "day"

    def swap_scene(self):
        self.override = "night" if self.screens.current == "day" else "day"
        self.screens.current = self.override

    # --- Radio ---
    def play_station(self, name):
        if self.ring:
            return
        self.current_station = name
        self.settings["last_station"] = name
        save_settings(self.settings)
        self.song = None
        self.spotify.pause()                       # only one thing plays at a time
        self._start_player(["mpv", "--no-video", "--really-quiet",
                            "--input-ipc-server=" + MPV_SOCKET,
                            self.settings["stations"][name]])
        self.playing_radio = True
        self.update(0)

    def _update_source(self):
        """Spotify mode while Spotify plays; radio mode while the radio plays.
        When both are paused, whichever was last stays - unless a new station is chosen."""
        name = self.current_station
        if self.playing_radio or (self._source_station is not None and name != self._source_station):
            self.spotify_mode = False
        elif self.spotify.playing() and not self.alarm_tone_playing:
            self.spotify_mode = True
        self._source_station = name

    def back_to_radio(self):
        """The Radio pill: leave Spotify and play the last station again."""
        self.spotify_mode = False
        self.play_station(self.current_station)

    def toggle_play(self):
        if self.playing_radio:
            self.stop_radio()
        else:
            self.play_station(self.current_station)

    def change_station(self, step):
        names = self.station_names()
        i = (names.index(self.current_station) + step) % len(names)
        if self.playing_radio:
            self.play_station(names[i])
        else:
            self.current_station = names[i]
            self.settings["last_station"] = names[i]
            save_settings(self.settings)
            self.update(0)

    def stop_radio(self):
        if self.playing_radio:
            self._stop_player()
            self.playing_radio = False
        self.update(0)

    def _start_player(self, command):
        self._stop_player()
        self.stop_preview()
        try:
            self.player = subprocess.Popen(command)
        except OSError:
            self.player = None

    def _stop_player(self):
        if self.player is not None:
            self.player.terminate()
            try:
                self.player.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.player.kill()
            self.player = None
        kill_stray_players()

    def set_volume(self, value):
        value = int(round(value))
        if value == self.settings["volume"]:
            return
        self.settings["volume"] = value
        save_settings(self.settings)
        if self.fade_event is None:            # don't fight the alarm fade-in
            set_system_volume(value)

    def cycle_sleep(self):
        self.sleep_index = (self.sleep_index + 1) % len(SLEEP_CHOICES)
        minutes = SLEEP_CHOICES[self.sleep_index]
        self.sleep_until = datetime.now() + timedelta(minutes=minutes) if minutes else None
        self.update(0)

    # --- Alarm settings ---
    def open_alarm(self):
        if self.alarm_page is not None or self.ring is not None:
            return
        look = NIGHT_LOOK if self.screens.current == "night" else DAY_LOOK
        self.alarm_page = AlarmPage(self, look)
        self.root.add_widget(self.alarm_page)

    def close_alarm_page(self):
        self.close_alarm_spotify()
        self.stop_preview()
        if self.alarm_page is not None:
            if self.alarm_page.changed():          # add the final time to recent alarms
                self.remember_alarm(self.settings["alarm_time"], self.settings["alarm_tone"])
            self.alarm_page.stop_ticking()
            self.root.remove_widget(self.alarm_page)
            self.alarm_page = None

    def recent_alarms(self):
        return self.settings.setdefault("recent_alarms", [])

    def delete_recent(self, time_text):
        self.settings["recent_alarms"] = [r for r in self.recent_alarms()
                                          if r.get("time") != time_text]
        save_settings(self.settings)

    def apply_alarm(self, time_text, tone, on):
        s = self.settings
        if (s["alarm_time"], s["alarm_tone"], s["alarm_on"]) == (time_text, tone, on):
            return
        s["alarm_time"] = time_text
        s["alarm_tone"] = tone
        s["alarm_on"] = on
        if time_text == datetime.now().strftime("%H:%M"):
            self.alarm_done = True                  # don't ring the moment you set it
        if not on:
            self.snooze_until = None
        save_settings(s)
        self.update(0)

    def set_recent_tone(self, time_text, tone):
        for entry in self.recent_alarms():
            if entry.get("time") == time_text:
                entry["tone"] = tone
        if self.settings["alarm_time"] == time_text:
            self.settings["alarm_tone"] = tone      # it's the alarm that's set: change that too
        save_settings(self.settings)

    def retime_recent(self, old, new):
        """Changes the time of a recent alarm (and of the set alarm, if it's that one)."""
        recent = self.recent_alarms()
        entry = next((r for r in recent if r.get("time") == old), None)
        if entry is None:
            return
        recent[:] = [r for r in recent if r is entry or r.get("time") != new]   # no duplicates
        entry["time"] = new
        if self.settings["alarm_time"] == old:
            self.settings["alarm_time"] = new
            if new == datetime.now().strftime("%H:%M"):
                self.alarm_done = True
        save_settings(self.settings)
        self.update(0)

    def remember_alarm(self, time_text, tone):
        s = self.settings
        recent = [r for r in self.recent_alarms() if r.get("time") != time_text]
        recent.insert(0, {"time": time_text, "tone": tone,
                          "date": datetime.now().strftime("%Y-%m-%d")})
        s["recent_alarms"] = recent[:RECENT_MAX]
        save_settings(s)
        self.update(0)

    def tone_path(self, file):
        path = os.path.join(TONE_FOLDER, file)
        return path if os.path.exists(path) else BACKUP_SOUND

    def set_alarm_volume(self, level, tone):
        """The alarm page slider: save the level and play 3 seconds at that volume."""
        self.settings["alarm_volume"] = max(10, min(100, int(level)))
        save_settings(self.settings)
        if is_spotify_tone(tone):                  # a playlist can't preview instantly
            tone = self.settings.get("backup_tone") or TONES[0][0]
        self.preview_tone(tone)
        if self.preview_player is None:
            return
        set_system_volume(self.settings["alarm_volume"])
        self.volume_previewing = True
        self.volume_preview = Clock.schedule_once(self._end_volume_preview, 3)

    def _end_volume_preview(self, dt=None):
        self.volume_preview = None
        self.stop_preview()

    def preview_tone(self, file):
        self.stop_preview()
        if is_spotify_tone(file):
            return                                 # nothing to preview
        try:
            self.preview_player = subprocess.Popen(
                ["mpv", "--no-video", "--really-quiet", self.tone_path(file)])
        except OSError:
            self.preview_player = None

    def stop_preview(self):
        if self.preview_player is not None:
            self.preview_player.terminate()
            self.preview_player = None
        event = getattr(self, "volume_preview", None)
        if event is not None:                      # a volume preview was cut short
            event.cancel()
            self.volume_preview = None
        if getattr(self, "volume_previewing", False):
            self.volume_previewing = False
            if self.ring is None:
                set_system_volume(self.settings["volume"])   # back to the radio's level

    # --- Song titles and weather (run in the background) ---
    def _song_loop(self):
        bbc_checked, bbc_station, bbc_song = 0, None, None
        while True:
            if self.playing_radio and os.path.exists(MPV_SOCKET):
                station = self.current_station
                title = (mpv_property("metadata/by-key/icy-title")
                         or mpv_property("media-title"))
                song = split_song(title)
                service = bbc_service(station, self.settings["stations"].get(station))
                if song is None and service:       # BBC streams don't carry song names
                    if station != bbc_station or time_module.time() - bbc_checked > BBC_CHECK_SECONDS:
                        bbc_station, bbc_checked = station, time_module.time()
                        bbc_song = bbc_now_playing(service)
                    song = bbc_song
                self.song = song
            else:
                self.song = None
            time_module.sleep(4)

    def _weather_loop(self):
        while True:
            found = fetch_weather()
            if found:
                self.weather_text, self.weather_kind = found
            time_module.sleep(WEATHER_MINUTES * 60 if found else 120)

    def _watch_soloist(self, now):
        """If Soloist stays logged out (e.g. it started before the Wi-Fi), restart it."""
        link = self.spotify
        if self.pairer.busy():
            self.soloist_down_since = self.soloist_gone_since = None   # meant to be off
            return
        if not link.connected:                      # e.g. left stopped by a crash mid-pairing
            if getattr(self, "soloist_gone_since", None) is None:
                self.soloist_gone_since = now
            elif (now - self.soloist_gone_since).total_seconds() > 60:
                self.soloist_gone_since = None
                try:
                    subprocess.Popen(["systemctl", "--user", "start", "soloist.service"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except OSError:
                    pass
        else:
            self.soloist_gone_since = None
        if not link.connected or link.logged_in:
            self.soloist_down_since = None
            return
        if getattr(self, "soloist_down_since", None) is None:
            self.soloist_down_since = now
            return
        last = getattr(self, "soloist_restarted", None)
        waited = (now - self.soloist_down_since).total_seconds()
        if waited > 90 and (last is None or (now - last).total_seconds() > 600):
            print("Soloist isn't logged in - restarting it")
            self.soloist_restarted = now
            self.soloist_down_since = None
            try:
                subprocess.Popen(["systemctl", "--user", "restart", "soloist.service"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass

    # --- Spotify screen ---
    def open_spotify(self):
        self.spotify_open = True
        self.update(0)

    def close_spotify(self):
        self.close_search()
        self.spotify_open = False
        self.update(0)

    # --- Searching Spotify ---
    def open_search(self):
        if getattr(self, "search_page", None) is None:
            self.search_page = SearchPage(self)
            self.root.add_widget(self.search_page)

    def close_search(self):
        self.close_artist()
        self.close_playlist()
        page = getattr(self, "search_page", None)
        if page is not None:
            self.root.remove_widget(page)
            self.search_page = None

    def search_play(self, song):
        """Plays a song picked from search, then shows it on the Spotify screen."""
        self.play_playlist(song["uri"])
        self.close_search()
        self.spotify_open = True

    def open_artist(self, artist):
        self.close_artist()
        page = ArtistPage(self, artist)
        self.artist_page = page
        self.root.add_widget(page)
        web = self.spotify_web

        def load():
            songs, albums = [], []
            try:
                songs, _ = web.search('artist:"{}"'.format(artist["name"].replace('"', "")), "track")
            except Exception as error:
                print("Couldn't load the artist's songs:", error)
            try:
                albums = web.artist_albums(artist["uri"])
            except Exception as error:
                print("Couldn't load the artist's albums:", error)
            Clock.schedule_once(lambda dt: page.set_results(songs, albums))
        threading.Thread(target=load, daemon=True).start()

    def close_artist(self):
        page = getattr(self, "artist_page", None)
        if page is not None:
            self.root.remove_widget(page)
            self.artist_page = None

    def play_playlist(self, uri, checked=False):
        if not self.spotify.logged_in:
            if not checked:                        # ask Soloist again, then try once more
                self.spotify.send("get_auth_state")
                Clock.schedule_once(lambda dt: self.play_playlist(uri, checked=True), 1.2)
                return
            self.spotify_web.message = "First choose Music Hub in Spotify on a phone, then tap again"
            return
        self.spotify_web.message = ""
        if self.playing_radio:
            self.stop_radio()
        self.spotify.play_uri(uri)

    def open_playlist(self, playlist):
        self.close_playlist()
        page = PlaylistPage(self, playlist)
        self.playlist_page = page
        self.root.add_widget(page)

        def load():
            try:
                if playlist["uri"].startswith("spotify:album:"):
                    tracks = self.spotify_web.album_tracks(playlist["uri"])
                else:
                    tracks = self.spotify_web.playlist_tracks(playlist["uri"])
            except Exception as error:
                print("Couldn't load playlist songs:", error)
                tracks = None
            Clock.schedule_once(lambda dt: page.set_tracks(tracks))
        threading.Thread(target=load, daemon=True).start()

    def close_playlist(self):
        page = getattr(self, "playlist_page", None)
        if page is not None:
            self.root.remove_widget(page)
            self.playlist_page = None

    def play_playlist_from(self, playlist, index, shuffle=False, checked=False):
        """Plays a playlist from the start (index None) or from a chosen song."""
        if not self.spotify.logged_in:
            if not checked:
                self.spotify.send("get_auth_state")
                Clock.schedule_once(lambda dt: self.play_playlist_from(
                    playlist, index, shuffle, checked=True), 1.2)
                return
            self.spotify_web.message = "First choose Music Hub in Spotify on a phone, then tap again"
            self.close_playlist()
            return
        if self.playing_radio:
            self.stop_radio()
        page = getattr(self, "playlist_page", None)
        tracks = (page.tracks or []) if page is not None else []
        track_uri = tracks[index]["uri"] if index is not None and index < len(tracks) else None
        link = self.spotify

        def work():
            link.send("set_shuffle", enabled=bool(shuffle))
            if self.spotify_web.play_in_context(playlist["uri"], track_uri):
                return
            if track_uri:                          # fall back: the song, then the rest queued up
                link.play_uri(track_uri)
                time_module.sleep(1)
                for song in tracks[index + 1:index + 21]:
                    link.send("add_to_queue", uri=song["uri"])
            else:
                link.play_uri(playlist["uri"])
        threading.Thread(target=work, daemon=True).start()
        self.close_search()                        # also closes the playlist / album page
        self.spotify_open = True

    def spotify_account_button(self):
        web = self.spotify_web
        if web.signing_in:
            return
        if web.signed_in():
            web.sign_out()                         # then sign in as someone else
        web.start_sign_in()

    # --- Waking up to Spotify ---
    def open_alarm_spotify(self, page):
        if getattr(self, "alarm_chooser", None) is None:
            self.alarm_chooser = SpotifyAlarmChooser(self, page)
            self.root.add_widget(self.alarm_chooser)

    def close_alarm_spotify(self):
        chooser = getattr(self, "alarm_chooser", None)
        if chooser is not None:
            self.root.remove_widget(chooser)
            self.alarm_chooser = None

    def choose_alarm_playlist(self, page, playlist, backup):
        uri = playlist["uri"]
        SPOTIFY_NAMES[uri] = playlist["name"]
        names = self.settings.setdefault("spotify_names", {})
        names[uri] = playlist["name"]
        if not is_spotify_tone(backup):
            self.settings["backup_tone"] = backup
        save_settings(self.settings)
        self.close_alarm_spotify()
        page.pick_tone(uri)                        # same as tapping a tone (edit mode too)

    # --- The gear: setting up a new Spotify account ---
    def open_setup(self):
        if self.setup_panel is None:
            self.setup_panel = SetupPanel(self)
            self.root.add_widget(self.setup_panel)

    def close_setup(self):
        if self.pairer.busy():
            return                                 # cancel the pairing first
        if self.setup_panel is not None:
            self.root.remove_widget(self.setup_panel)
            self.setup_panel = None
        if self.pairer.state in ("done", "failed"):
            self.pairer.state = "idle"

    def pair_button(self):
        if self.pairer.busy():
            self.pairer.cancel()
        else:
            if self.playing_radio:
                self.stop_radio()
            self.pairer.start()
        if self.setup_panel is not None:
            self.setup_panel.refresh()

    def setup_sign_in_button(self):
        web = self.spotify_web
        if web.signing_in:
            return
        if web.signed_in():
            web.sign_out()                         # then sign in as someone else
        web.message = ""
        web.start_sign_in()

    # --- The + button: add the song that's playing to a playlist ---
    # --- The + on the home screens: save what's playing to a playlist ---
    def save_song_button(self):
        if self.spotify_mode:
            self.open_add()                        # the Spotify song: straight to playlists
        elif self.song:
            self.open_radio_add(self.song, self.current_station)

    def open_radio_add(self, song, station):
        if self.add_panel is not None or getattr(self, "lookup_panel", None) is not None:
            return
        title, artist = song
        self._radio_adding = (title, artist)      # remembered once it's saved
        panel = LookupPanel(self, title, artist)
        self.lookup_panel = panel
        self.root.add_widget(panel)
        web = self.spotify_web
        if not web.signed_in():
            panel.message.text = "Sign in from the gear on the Spotify screen first (step 2)."
            return

        def work():
            try:
                found, problem = web.find_song(title, artist), None
            except Exception as error:
                found, problem = None, error
            Clock.schedule_once(lambda dt: self._radio_song_found(panel, found, problem, station))
        threading.Thread(target=work, daemon=True).start()

    def _radio_song_found(self, panel, found, problem, station):
        if panel is not getattr(self, "lookup_panel", None):
            return                                 # closed while searching
        if problem is not None:
            print("Couldn't search for the radio song:", problem)
            panel.message.text = "That didn't work. Check the internet and try again."
            return
        if found is None:
            panel.message.text = "Couldn't find this one on Spotify."
            return
        self.close_lookup()
        self.add_panel = AddToPlaylistPanel(self, found, heading="Found on Spotify",
                                            note="Heard on " + station)
        self.add_panel.radio_song = getattr(self, "_radio_adding", None)
        self.root.add_widget(self.add_panel)

    def close_lookup(self):
        panel = getattr(self, "lookup_panel", None)
        if panel is not None:
            self.root.remove_widget(panel)
            self.lookup_panel = None

    # --- Shuffle: off -> shuffle -> enhanced shuffle ---
    def cycle_shuffle(self):
        link = self.spotify
        if not link.shuffle:
            link.send("set_shuffle", enabled=True)
            self.enhanced_shuffle = False
        elif not self.enhanced_shuffle:
            self.enhanced_shuffle = True
            self._enh_count = ENHANCED_EVERY - 1   # first extra song after this one
            self._enh_last = link.track.get("uri")
        else:
            link.send("set_shuffle", enabled=False)
            self.enhanced_shuffle = False

    def _enhanced_step(self):
        """Enhanced shuffle: every few songs, slip in a song by one of the playlist's
        artists that isn't already in the playlist (only works on her own playlists)."""
        link = self.spotify
        if self.enhanced_shuffle and not link.shuffle and link.connected and not self._enh_busy:
            self.enhanced_shuffle = False          # shuffle was turned off (e.g. on the phone)
        if not (self.enhanced_shuffle and link.playing()):
            return
        uri = link.track.get("uri")
        if uri and uri != self._enh_last:
            self._enh_last = uri
            if uri not in self.enhanced_added:
                self._enh_count += 1
        context = link.context_uri
        if (self._enh_count < ENHANCED_EVERY or self._enh_busy
                or not context.startswith("spotify:playlist:") or context in self._enh_unusable):
            return
        self._enh_busy = True
        web = self.spotify_web

        def work():
            try:
                tracks = self._enh_tracks.get(context)
                if tracks is None:
                    tracks = web.playlist_tracks(context, most=2000)
                    if tracks is None:             # Spotify won't show this playlist's songs
                        self._enh_unusable.add(context)
                        return
                    self._enh_tracks[context] = tracks
                inside = set(t["uri"] for t in tracks)
                artists = [t["artists"].split(", ")[0] for t in tracks if t["artists"]]
                for _ in range(3):
                    if not artists:
                        return
                    who = random.choice(artists)
                    found, _ = web.search('artist:"{}"'.format(who.replace('"', "")), "track")
                    fresh = [f for f in found if f["uri"] not in inside
                             and f["uri"] not in self.enhanced_added
                             and who.lower() in f["artists"].lower()]
                    if fresh:
                        pick = random.choice(fresh)
                        self.enhanced_added.add(pick["uri"])
                        link.send("add_to_queue", uri=pick["uri"])
                        print("Enhanced shuffle added:", pick["title"], "-", pick["artists"])
                        self._enh_count = 0
                        return
            except Exception as error:
                print("Enhanced shuffle couldn't add a song:", error)
            finally:
                self._enh_busy = False
        threading.Thread(target=work, daemon=True).start()

    def song_in_playing_playlist(self):
        """True if the Spotify song is already in her own playlist that's playing,
        False if it isn't, None if we can't tell (an album, Spotify's own playlists...)."""
        link, web = self.spotify, self.spotify_web
        uri = link.track.get("uri") or ""
        context = link.context_uri or ""
        if not (uri and context.startswith("spotify:playlist:") and web.signed_in()):
            return None
        if not any(p["uri"] == context for p in web.own_playlists()):
            return None
        return web.has_song(context, uri)

    def is_enhanced_pick(self):
        return self.spotify.track.get("uri") in self.enhanced_added

    def open_add(self, song=None):
        song = dict(song or self.spotify.track)
        if not song.get("uri") or self.add_panel is not None:
            return
        self.add_panel = AddToPlaylistPanel(self, song)
        self.root.add_widget(self.add_panel)

    def close_add(self):
        if self.add_panel is not None:
            self.root.remove_widget(self.add_panel)
            self.add_panel = None

    def add_song_to(self, playlist, song):
        panel = self.add_panel
        if panel is None:
            return
        panel.say("Adding to {}...".format(playlist["name"]))

        def work():
            result = self.spotify_web.add_song(playlist["uri"], song["uri"])
            Clock.schedule_once(lambda dt: self._song_added(panel, playlist, result))
        threading.Thread(target=work, daemon=True).start()

    def _song_added(self, panel, playlist, result):
        if panel is not self.add_panel:
            return                                 # closed in the meantime
        if result in ("added", "already"):
            self.remember_radio_song(getattr(panel, "radio_song", None))
        if result == "added":
            panel.say("Added to {}".format(playlist["name"]))
            Clock.schedule_once(lambda dt: self.close_add() if self.add_panel is panel else None, 1.5)
        elif result == "already":
            panel.say("It's already in {}".format(playlist["name"]))
        elif result == "permission":
            panel.say("Spotify said no. Sign in again from the gear (step 2).")
        else:
            panel.say("That didn't work. Check the internet and try again.")

    # --- Radio songs she has already saved (so the + can hide for them) ---
    @staticmethod
    def _radio_key(song):
        title, artist = song
        return (title.strip().lower() + " | " + artist.strip().lower())

    def remember_radio_song(self, song):
        if not song:
            return
        saved = self.settings.setdefault("saved_radio_songs", [])
        key = self._radio_key(song)
        if key not in saved:
            saved.append(key)
            del saved[:-500]                       # keep the newest 500
            save_settings(self.settings)
        self.update(0)                             # hide the + straight away

    def radio_song_saved(self, song):
        return bool(song) and self._radio_key(song) in self.settings.get("saved_radio_songs", [])

    def toggle_spotify(self):
        if self.playing_radio:
            self.stop_radio()
        self.spotify.toggle()

    # --- Night dimming ---
    def in_dim_hours(self, now):
        t = now.strftime("%H:%M")
        start, end = self.settings["dim_starts"], self.settings["dim_ends"]
        if start > end:
            return t >= start or t < end
        return start <= t < end

    def apply_dimming(self, now):
        should_dim = (self.in_dim_hours(now) and self.ring is None
                      and (self.bright_until is None or now >= self.bright_until)
                      and (self.no_dim_until is None or now >= self.no_dim_until))
        if should_dim == self.dimmed:
            return
        self.dimmed = should_dim
        self.apply_screen_level()

    def day_level(self):
        """Her chosen normal brightness, as a fraction (never below 20%)."""
        return max(0.2, min(1.0, self.settings.get("brightness", 100) / 100.0))

    def apply_screen_level(self, level=None):
        if level is None:
            level = min(DIM_LEVEL, self.day_level()) if self.dimmed else self.day_level()
        if not set_backlight(self.backlight, level):
            # no backlight control: darken the picture instead
            self.dim_overlay.set_dark(0.55 if self.dimmed else (1 - level) * 0.8)

    def preview_brightness(self, percent):
        """The alarm page slider while it's being dragged: show it straight away."""
        self.apply_screen_level(max(0.2, min(1.0, percent / 100.0)))

    def set_brightness(self, percent):
        self.settings["brightness"] = int(max(20, min(100, percent)))
        save_settings(self.settings)
        self.apply_screen_level()

    def wake_from_touch(self):
        """A tap at night brightens the screen for a while. Returns True if the tap
        should only wake the screen (so you don't press a button you can't see)."""
        now = datetime.now()
        if not self.in_dim_hours(now):
            return False
        was_dimmed = self.dimmed
        self.bright_until = now + timedelta(seconds=BRIGHT_SECONDS)
        self.apply_dimming(now)
        return was_dimmed

    def keep_bright_after_alarm(self):
        now = datetime.now()
        end = datetime.strptime(self.settings["dim_ends"], "%H:%M")
        end = now.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
        if end <= now:
            end += timedelta(days=1)
        self.no_dim_until = min(end, now + timedelta(hours=1))

    # --- Ringing ---
    def start_alarm(self):
        self.spotify.pause()
        self.close_playlist()
        self.close_alarm_page()
        self.close_settings()
        self.sleep_until = None
        self.sleep_index = 0
        self.playing_radio = False
        tone = self.settings["alarm_tone"]
        self.alarm_tone_playing = True
        if is_spotify_tone(tone):
            self._start_spotify_alarm(tone)
        else:
            self._ring_tone(tone)
        # start quiet and get louder
        self.fade_level = START_VOLUME
        set_system_volume(self.fade_level)
        if self.fade_event is not None:
            self.fade_event.cancel()
        self.fade_event = Clock.schedule_interval(self._fade_step, 1)
        self.ring = RingOverlay(self)
        self.root.add_widget(self.ring)
        self._sunrise_screen()
        self.keep_bright_after_alarm()
        self.update(0)

    def _ring_tone(self, tone):
        self.ringing_tone = tone
        self._start_player(["mpv", "--no-video", "--really-quiet", "--loop=inf",
                            self.tone_path(tone)])

    def _start_spotify_alarm(self, uri):
        """Wake up to a playlist from its first song. If Spotify isn't playing within
        SPOTIFY_ALARM_WAIT seconds (no internet, logged out...), the backup tone rings."""
        link = self.spotify
        self.spotify_alarm = True
        self.ringing_tone = uri
        self.alarm_spotify_volume = link.volume
        if not (link.connected and link.logged_in):
            self._spotify_alarm_backup(0)          # no point waiting
            return

        def work():
            link.send("set_shuffle", enabled=False)
            link.set_volume(100)                   # the hub's fade sets how loud it gets
            if not self.spotify_web.play_in_context(uri):
                link.play_uri(uri)
        threading.Thread(target=work, daemon=True).start()
        self.spotify_backup_event = Clock.schedule_once(self._spotify_alarm_backup,
                                                        SPOTIFY_ALARM_WAIT)

    def _spotify_alarm_backup(self, dt):
        self.spotify_backup_event = None
        if not self.alarm_tone_playing or not self.spotify_alarm or self.spotify.playing():
            return                                 # stopped, snoozed, or Spotify is playing
        print("Spotify didn't start for the alarm - playing the backup tone")
        self._finish_spotify_alarm()
        self._ring_tone(self.settings.get("backup_tone") or TONES[0][0])

    def _finish_spotify_alarm(self):
        if self.spotify_backup_event is not None:
            self.spotify_backup_event.cancel()
            self.spotify_backup_event = None
        if self.spotify_alarm:
            self.spotify_alarm = False
            self.spotify.pause()
            if self.alarm_spotify_volume is not None:
                self.spotify.set_volume(self.alarm_spotify_volume)   # back to her own level
            self.alarm_spotify_volume = None

    def _sunrise_screen(self):
        """If the screen was dimmed for the night, brighten it slowly with the sunrise."""
        if self.sunrise_event is not None:
            self.sunrise_event.cancel()
            self.sunrise_event = None
        if not self.dimmed:
            return
        self.dimmed = False                        # so apply_dimming doesn't jump to full
        if self.backlight is None:
            Animation.cancel_all(self.dim_overlay, "darkness")
            Animation(darkness=0, d=FADE_IN_SECONDS).start(self.dim_overlay)
            return
        started = time_module.time()

        def step(dt):
            t = min(1.0, (time_module.time() - started) / FADE_IN_SECONDS)
            top = self.day_level()
            set_backlight(self.backlight, DIM_LEVEL + (top - DIM_LEVEL) * t)
            if t >= 1 or self.ring is None:
                set_backlight(self.backlight, top)
                self.sunrise_event = None
                return False
            return True
        self.sunrise_event = Clock.schedule_interval(step, 0.5)

    def _fade_step(self, dt):
        target = self.settings.get("alarm_volume", 75)
        self.fade_level += (target - START_VOLUME) / FADE_IN_SECONDS
        if self.fade_level >= target:
            set_system_volume(target)
            self.fade_event = None
            return False
        set_system_volume(self.fade_level)
        return True

    def _end_ringing(self):
        self._finish_spotify_alarm()
        self._stop_player()
        self.alarm_tone_playing = False
        self.ringing_tone = ""
        if self.fade_event is not None:
            self.fade_event.cancel()
            self.fade_event = None
        set_system_volume(self.settings["volume"])
        if self.ring is not None:
            self.ring.stop()
            self.root.remove_widget(self.ring)
            self.ring = None

    def stop_alarm(self):
        self._end_ringing()
        self.snooze_until = None
        self.override = None                   # night sky before 07:00, vinyl after
        self.update(0)

    def snooze_alarm(self):
        self._end_ringing()
        self.snooze_until = datetime.now() + timedelta(minutes=SNOOZE_MINUTES)
        self.update(0)

    def shut_down(self):
        set_backlight(self.backlight, 1.0)          # never leave the screen dim
        self.spotify_web._stop_sign_in()
        self.pairer.shut_down()
        self._end_ringing()
        self.stop_preview()
        self._stop_player()


MPV_SOCKET = "/tmp/music-hub-mpv.sock"


def kill_stray_players():
    """Stops any radio player of ours still running (for example one left over
    from an earlier start of the hub), so pause really means quiet."""
    try:
        subprocess.run(["pkill", "-f", "input-ipc-server=" + MPV_SOCKET], timeout=2,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass
WEATHER_PLACE = ("London", 51.5072, -0.1276)
WEATHER_MINUTES = 15


def mpv_property(name):
    """Asks the radio player (mpv) for a property, e.g. the song title."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1.0)
            s.connect(MPV_SOCKET)
            s.sendall((json.dumps({"command": ["get_property", name]}) + "\n").encode())
            data = b""
            while True:                       # skip any status messages before the answer
                while b"\n" in data:
                    line, data = data.split(b"\n", 1)
                    if not line.strip():
                        continue
                    message = json.loads(line.decode("utf-8", "ignore"))
                    if "error" in message:
                        return message.get("data") if message["error"] == "success" else None
                chunk = s.recv(4096)
                if not chunk:
                    return None
                data += chunk
    except (OSError, ValueError):
        pass
    return None


BBC_SERVICES = {"BBC Radio 1": "bbc_radio_one", "BBC Radio 2": "bbc_radio_two"}
BBC_NOW_PLAYING = "https://rms.api.bbc.co.uk/v2/services/{}/segments/latest"
BBC_CHECK_SECONDS = 30


def bbc_service(station, url):
    """The BBC's id for a station (from the stream link, or by name), or None."""
    match = re.search(r"station=(bbc_[a-z0-9_]+)", url or "")
    if match:
        return match.group(1)
    return BBC_SERVICES.get(station)


def bbc_now_playing(service):
    """What the BBC says is on air right now: (song, artist), or None between songs."""
    try:
        request = urllib.request.Request(BBC_NOW_PLAYING.format(service),
                                         headers={"User-Agent": "music-hub"})
        with urllib.request.urlopen(request, timeout=6) as reply:
            data = json.loads(reply.read().decode("utf-8"))
    except Exception as error:
        print("BBC now playing didn't answer:", error)
        return None
    for item in data.get("data") or []:
        if not (item.get("offset") or {}).get("now_playing"):
            continue
        titles = item.get("titles") or {}
        artist, song = titles.get("primary"), titles.get("secondary")
        if artist and song:
            return song, artist
    return None


def split_song(title):
    """'Artist - Song' -> ('Song', 'Artist'). Anything else (a stream name) -> None."""
    if not isinstance(title, str) or " - " not in title or "://" in title:
        return None
    artist, song = title.split(" - ", 1)
    artist, song = artist.strip(), song.strip()
    if not artist or not song:
        return None
    return song, artist


def weather_words(code, is_day):
    if code == 0:
        return "sunny" if is_day else "clear"
    if code == 1:
        return "mostly sunny" if is_day else "mostly clear"
    if code == 2:
        return "partly cloudy"
    if code == 3:
        return "cloudy"
    if code in (45, 48):
        return "foggy"
    if 51 <= code <= 57:
        return "drizzle"
    if 61 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "thunderstorms"
    return ""


def weather_kind(code, is_day):
    """Which little icon to draw for the weather."""
    if code == 0:
        return "sun" if is_day else "moon"
    if code in (1, 2):
        return "sun_cloud" if is_day else "moon_cloud"
    if code == 3:
        return "cloud"
    if code in (45, 48):
        return "fog"
    if 51 <= code <= 57:
        return "drizzle"
    if 61 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "thunder"
    return "cloud"


def describe_weather(data):
    """Turns the weather service's answer into e.g. 'London 7° cloudy, rain later'."""
    place = WEATHER_PLACE[0]
    current = data["current"]
    code = int(current["weather_code"])
    words = weather_words(code, bool(current.get("is_day", 1)))
    text = "{} {}° {}".format(place, int(round(current["temperature_2m"])), words).strip()
    wet_now = words in ("drizzle", "rain", "snow", "thunderstorms")
    hourly = data.get("hourly", {})
    times = hourly.get("time", [])
    chances = hourly.get("precipitation_probability", [])
    codes = hourly.get("weather_code", [])
    hour = current["time"][:13]
    start = next((i for i, t in enumerate(times) if t[:13] == hour), None)
    if start is not None and not wet_now:
        for i in range(start + 1, min(start + 13, len(times))):
            if i < len(chances) and chances[i] is not None and chances[i] >= 50:
                later = weather_words(int(codes[i]), True) if i < len(codes) else "rain"
                text += ", {} later".format("snow" if later == "snow" else "rain")
                break
    return text


def fetch_weather():
    """London weather from Open-Meteo (free, no account needed).
    Returns (words, icon kind), or None."""
    _, lat, lon = WEATHER_PLACE
    url = ("https://api.open-meteo.com/v1/forecast?latitude={}&longitude={}"
           "&current=temperature_2m,weather_code,is_day"
           "&hourly=precipitation_probability,weather_code"
           "&forecast_days=2&timezone=Europe%2FLondon").format(lat, lon)
    try:
        with urllib.request.urlopen(url, timeout=10) as reply:
            data = json.loads(reply.read().decode())
        current = data["current"]
        kind = weather_kind(int(current["weather_code"]), bool(current.get("is_day", 1)))
        return describe_weather(data), kind
    except Exception as error:                 # no internet, or the service is down
        print("Weather not available:", error)
        return None


def find_backlight():
    """The screen's brightness control, if the Pi has one we can use."""
    for folder in sorted(glob.glob("/sys/class/backlight/*")):
        try:
            with open(os.path.join(folder, "max_brightness")) as file:
                return folder, int(file.read().strip())
        except (OSError, ValueError):
            continue
    return None


def set_backlight(backlight, fraction):
    """Sets the screen brightness. Returns False if that isn't possible."""
    if backlight is None:
        return False
    folder, top = backlight
    try:
        with open(os.path.join(folder, "brightness"), "w") as file:
            file.write(str(max(1, int(round(top * fraction)))))
        return True
    except OSError:
        return False


class DimOverlay(Widget):
    """A see-through dark layer, used only if the backlight can't be turned down."""
    darkness = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas:
            self._colour = Color(0, 0, 0, 0)
            self._rect = Rectangle()
        self.bind(pos=self._fill, size=self._fill)
        self.bind(darkness=lambda w, v: setattr(self._colour, "a", v))

    def _fill(self, *args):
        self._rect.pos = self.pos
        self._rect.size = self.size

    def set_dark(self, alpha):
        Animation.cancel_all(self, "darkness")
        Animation(darkness=alpha, d=1.0).start(self)


# ============================================================
#  Spotify (through Spotify Soloist running on the Pi)
# ============================================================
SOLOIST_URL = "ws://127.0.0.1:7781/"
COVER_FOLDER = "/tmp/music-hub-covers"
SPOTIFY_GREEN = rgb("#1d9e75")
SHUFFLE_OFF = rgb("#5f5e5a")          # shuffle / repeat when they're off
SHUFFLE_ENHANCED = rgb("#9fe1cb")     # enhanced shuffle: a soft green


def _deco(entity):
    return (entity or {}).get("decorations") or {}


def entity_name(entity):
    return (_deco(entity).get("identity") or {}).get("name") or ""


def track_info(item):
    """Pulls title, artists, album, cover picture and length out of a Soloist entity."""
    d = _deco(item)
    artists = []
    for creator in d.get("creators") or []:
        name = entity_name((creator or {}).get("entity"))
        if name:
            artists.append(name)
    covers = (d.get("visual_identity") or {}).get("cover") or []
    url = ""
    best = None
    for cover in covers:
        size = cover.get("size")
        if not cover.get("url"):
            continue
        if isinstance(size, (int, float)):
            score = abs(size - 640)
        else:                                   # sizes given as words
            score = {"xlarge": 0, "large": 1, "default": 2, "medium": 3, "small": 4}.get(str(size).lower(), 5)
        if best is None or score < best:
            best, url = score, cover["url"]
    return {"title": entity_name(item),
            "uri": (item or {}).get("uri") or "",
            "artists": ", ".join(artists),
            "album": entity_name(((d.get("parent") or {}).get("entity"))),
            "cover": url,
            "duration": int((d.get("playback") or {}).get("duration_ms") or 0)}


class SpotifyLink:
    """Talks to Spotify Soloist in the background and keeps track of what's playing."""

    def __init__(self):
        self.connected = False
        self.logged_in = False
        self.active = False
        self.status = "idle"
        self.track = track_info(None)
        self.context = ""
        self.context_uri = ""
        self.position = {"position_ms": 0, "timestamp_ms": 0, "speed": 1}
        self.volume = 50
        self.shuffle = False
        self.repeat = "off"
        self.upcoming = []
        self._ws = None
        self._lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    # --- Connection ---
    def _run(self):
        while True:
            try:
                import websocket                   # python3-websocket
                ws = websocket.create_connection(SOLOIST_URL, timeout=5)
                ws.settimeout(10)
                self._ws = ws
                self.connected = True
                self.send("get_auth_state")
                self.send("get_state")
                self.send("get_queue", limit=3)
                while True:
                    try:
                        text = ws.recv()
                    except websocket.WebSocketTimeoutException:
                        self.send("get_auth_state")  # quiet for a while: check in
                        self.send("get_state")
                        continue
                    if not text:
                        raise ConnectionError("closed")
                    self._handle(json.loads(text))
            except Exception as error:
                if self.connected:
                    print("Spotify connection lost:", error)
                self.connected = False
                self._ws = None
                time_module.sleep(5)

    def send(self, command, **fields):
        message = {"type": "command", "command": command}
        message.update(fields)
        ws = self._ws
        if ws is None:
            return False
        try:
            with self._lock:
                ws.send(json.dumps(message))
            return True
        except Exception:
            return False

    def _handle(self, m):
        kind = m.get("type")
        if kind == "auth_state":
            was = self.logged_in
            self.logged_in = bool(m.get("logged_in"))
            self.active = bool(m.get("is_active"))
            if self.logged_in and not was:         # just finished logging in: catch up
                self.send("get_state")
                self.send("get_queue", limit=3)
        elif kind == "playback_state":
            self.logged_in = True                  # only sent once it's signed in
            self.status = m.get("status") or self.status
            if "item" in m:
                self._new_track(m.get("item"))
            if "context" in m:
                self.context = entity_name(m.get("context"))
                self.context_uri = (m.get("context") or {}).get("uri") or ""
            if m.get("position"):
                self.position = m["position"]
            if "volume" in m:
                self.volume = m.get("volume") or 0
            if "is_active" in m:
                self.active = bool(m.get("is_active"))
            self._options(m.get("options"))
        elif kind == "playback_changed":
            self.status = m.get("status") or self.status
        elif kind == "track_changed":
            self._new_track(m.get("item"))
            self.send("get_queue", limit=3)
        elif kind == "context_changed":
            self.context = entity_name(m.get("context"))
            self.context_uri = (m.get("context") or {}).get("uri") or ""
        elif kind == "position_sync":
            self.position = m.get("position") or self.position
        elif kind == "volume_changed":
            self.volume = m.get("volume") or 0
        elif kind == "options_changed":
            self._options(m.get("options"))
        elif kind == "device_changed":
            self.active = bool(m.get("is_active"))
        elif kind == "queue_changed":
            self.upcoming = [track_info((e or {}).get("item")) for e in (m.get("upcoming") or [])][:3]
        elif kind == "error":
            message = m.get("message") or ""
            if "authentication" in message:
                self.logged_in = False            # Soloist isn't signed in to Spotify
            else:
                print("Spotify:", message)

    def _new_track(self, item):
        info = track_info(item)
        if info["title"] or not item:
            self.track = info

    def _options(self, options):
        if options:
            self.shuffle = bool(options.get("shuffle"))
            self.repeat = options.get("repeat") or "off"

    # --- What the screen needs ---
    def playing(self):
        return self.connected and self.status in ("playing", "buffering")

    def position_ms(self):
        p = self.position or {}
        pos = p.get("position_ms") or 0
        if self.status == "playing" and p.get("timestamp_ms"):
            pos += (time_module.time() * 1000 - p["timestamp_ms"]) * (p.get("speed") or 1)
        duration = self.track.get("duration") or 0
        return max(0, min(pos, duration)) if duration else max(0, pos)

    # --- Buttons ---
    def toggle(self):
        if self.playing():
            self.send("pause")
        else:
            if not self.active:
                self.send("activate")
            self.send("play")

    def pause(self):
        if self.playing():
            self.send("pause")

    def next(self):
        self.send("skip_next")

    def previous(self):
        self.send("skip_prev")

    def set_volume(self, value):
        self.volume = int(value)
        self.send("set_volume", volume=int(value))

    def toggle_shuffle(self):
        self.send("set_shuffle", enabled=not self.shuffle)

    def cycle_repeat(self):
        """off -> repeat playlist -> repeat song -> off"""
        if self.repeat == "off":
            self.send("set_repeat_track", enabled=False)
            self.send("set_repeat_context", enabled=True)
        elif self.repeat == "context":
            self.send("set_repeat_context", enabled=False)
            self.send("set_repeat_track", enabled=True)
        else:
            self.send("set_repeat_track", enabled=False)
            self.send("set_repeat_context", enabled=False)

    def play_uri(self, uri):
        if not self.active:
            self.send("activate")
        self.send("play", uri=uri)


SOLOIST_BINARY = os.path.expanduser("~/.local/bin/soloist")
SOLOIST_KEY_FILE = os.path.expanduser("~/.config/soloist/env")
SOLOIST_DATA = os.path.expanduser("~/.local/share/soloist")
PAIR_LOG = "/tmp/music-hub-pair.log"
PAIR_SECONDS = 300


def soloist_key():
    """Reads the Soloist API key from ~/.config/soloist/env (SOLOIST_API_KEY=...)."""
    try:
        with open(SOLOIST_KEY_FILE) as file:
            for line in file:
                name, _, value = line.strip().partition("=")
                if name.strip() == "SOLOIST_API_KEY":
                    return value.strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


class SoloistPairer:
    """Pairs the hub with a new phone / Spotify account.
    Stops the normal Soloist service, runs 'soloist --pair' until someone chooses
    Music Hub in their Spotify app (Soloist saves the new login and exits), then
    starts the normal service again - whatever happens."""

    def __init__(self):
        self.state = "idle"        # idle, starting, waiting, done, failed
        self.message = ""
        self.started = 0
        self._cancel = False
        self._thread = None

    def busy(self):
        return self.state in ("starting", "waiting")

    def seconds_left(self):
        if self.state != "waiting":
            return 0
        return max(0, int(PAIR_SECONDS - (time_module.time() - self.started)))

    def start(self):
        if self.busy():
            return
        self._cancel = False
        self.state, self.message = "starting", "Getting ready..."
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def cancel(self):
        if self.busy():
            self._cancel = True

    def shut_down(self):
        """The hub is closing: stop any pairing and make sure the normal player is back."""
        if self.busy():
            self._cancel = True
            if self._thread is not None:
                self._thread.join(timeout=8)
            self._service("start")

    def _service(self, action):
        try:
            subprocess.run(["systemctl", "--user", action, "soloist.service"], timeout=60,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as error:
            print("Couldn't {} Soloist:".format(action), error)

    def _run(self):
        key = soloist_key()
        if not key or not os.path.exists(SOLOIST_BINARY):
            self.state, self.message = "failed", "Spotify player isn't installed properly"
            return
        self._service("stop")
        process = None
        try:
            log = open(PAIR_LOG, "w")
            process = subprocess.Popen(
                [SOLOIST_BINARY, "--pair", "--device-name", "Music Hub", "--api-key", key,
                 "--data-dir", SOLOIST_DATA], stdout=log, stderr=subprocess.STDOUT)
            self.started = time_module.time()
            self.state, self.message = "waiting", ""
            code = None
            while code is None:
                time_module.sleep(0.5)
                code = process.poll()
                if code is None and (self._cancel or self.seconds_left() == 0):
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                    break
            log.close()
            if self._cancel:
                self.state, self.message = "failed", "Cancelled"
            elif code is None:
                self.state, self.message = "failed", "No phone chose Music Hub in time"
            elif code == 0:
                self.state, self.message = "done", "Paired"
            elif code == 10:
                self.state, self.message = "failed", "The Spotify player is updating itself - try again in a minute"
            else:
                self.state, self.message = "failed", "Pairing didn't work - try again"
                print("Soloist pairing ended with code", code, "- see", PAIR_LOG)
        except Exception as error:
            print("Pairing failed:", error)
            self.state, self.message = "failed", "Pairing didn't work - try again"
            if process is not None and process.poll() is None:
                process.kill()
        finally:
            self._service("start")                 # always put the normal player back


def fetch_cover(url, done):
    """Downloads album art in the background, then calls done(path) on the main thread."""
    def work():
        try:
            os.makedirs(COVER_FOLDER, exist_ok=True)
            name = "".join(ch for ch in url if ch.isalnum())[-40:] + ".jpg"
            path = os.path.join(COVER_FOLDER, name)
            if not os.path.exists(path):
                with urllib.request.urlopen(url, timeout=10) as reply:
                    data = reply.read()
                with open(path + ".part", "wb") as file:
                    file.write(data)
                os.replace(path + ".part", path)
            Clock.schedule_once(lambda dt: done(path))
        except Exception as error:
            print("Album art not available:", error)
    threading.Thread(target=work, daemon=True).start()


def average_colour(texture):
    data = texture.pixels
    count = len(data) // 4
    step = max(1, count // 2000)
    r = g = b = n = 0
    for i in range(0, count, step):
        o = i * 4
        r += data[o]
        g += data[o + 1]
        b += data[o + 2]
        n += 1
    if not n:
        return SPOTIFY_GREEN
    return [r / n / 255, g / n / 255, b / n / 255, 1]


def ms_text(ms):
    seconds = int(ms // 1000)
    return "{}:{:02d}".format(seconds // 60, seconds % 60)


class CoverSleeve(Widget):
    """Album art on a sleeve, with the record peeking out and spinning while it plays."""
    angle = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.texture = None
        self.label_colour = SPOTIFY_GREEN
        self.spinning = False
        with self.canvas.before:
            PushMatrix()
            self._rotate = Rotate(angle=0, axis=(0, 0, 1))
        self._record = InstructionGroup()
        self.canvas.add(self._record)
        with self.canvas.after:
            PopMatrix()
        self._cover = InstructionGroup()
        self.canvas.after.add(self._cover)
        self.bind(pos=self.draw, size=self.draw)
        Clock.schedule_interval(self._spin, 1 / 30)

    def _spin(self, dt):
        if self.spinning:
            self.angle = (self.angle + SPIN_SPEED * dt) % 360
            self._rotate.angle = -self.angle

    def set_cover(self, texture):
        self.texture = texture
        self.label_colour = average_colour(texture) if texture else SPOTIFY_GREEN
        self.draw()

    def draw(self, *args):
        side = min(self.width / 1.22, self.height)
        x0 = self.x
        y0 = self.y + (self.height - side) / 2
        rcx, rcy = x0 + side * 0.72, y0 + side / 2           # record pokes out to the right
        self._rotate.origin = (rcx, rcy)
        rec = self._record
        rec.clear()
        d = side * 0.96
        rec.add(Color(*rgb("#0b0b0d")))
        rec.add(Ellipse(pos=(rcx - d / 2, rcy - d / 2), size=(d, d)))
        for i, f in enumerate((0.45, 0.40, 0.35, 0.30, 0.25)):
            rec.add(Color(*rgb("#1d1d22" if i % 2 == 0 else "#151518")))
            rec.add(Line(circle=(rcx, rcy, d * f), width=1))
        rec.add(Color(1, 1, 1, 0.08))
        rec.add(Line(circle=(rcx, rcy, d * 0.38, 20, 50), width=2))
        rec.add(Color(*self.label_colour))
        lab = d * 0.34
        rec.add(Ellipse(pos=(rcx - lab / 2, rcy - lab / 2), size=(lab, lab)))
        rec.add(Color(*rgb("#d3d1c7")))
        rec.add(Ellipse(pos=(rcx - 3, rcy - 3), size=(6, 6)))
        cov = self._cover
        cov.clear()
        cov.add(Color(*rgb("#1f1f24")))
        cov.add(RoundedRectangle(pos=(x0, y0), size=(side, side), radius=[8]))
        if self.texture is not None:
            cov.add(Color(1, 1, 1, 1))
            cov.add(Rectangle(texture=self.texture, pos=(x0, y0), size=(side, side)))
        else:                                       # nothing playing yet: a simple green record
            cov.add(Color(*SPOTIFY_GREEN))
            s = side * 0.3
            cov.add(Ellipse(pos=(x0 + side / 2 - s / 2, y0 + side / 2 - s / 2), size=(s, s)))
            cov.add(Color(*rgb("#1f1f24")))
            cov.add(Ellipse(pos=(x0 + side / 2 - 5, y0 + side / 2 - 5), size=(10, 10)))


class TrackProgress(Widget):
    fraction = NumericProperty(0)
    colour = ListProperty(SPOTIFY_GREEN)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self.draw, size=self.draw, fraction=self.draw, colour=self.draw)

    def draw(self, *args):
        self.canvas.clear()
        h = 6
        y = self.center_y - h / 2
        with self.canvas:
            Color(*rgb("#2e2e34"))
            RoundedRectangle(pos=(self.x, y), size=(self.width, h), radius=[3])
            Color(*self.colour)
            RoundedRectangle(pos=(self.x, y), size=(max(h, self.width * self.fraction), h),
                             radius=[3])


class SpotifyScreen(Screen):
    def __init__(self, hub, **kwargs):
        super().__init__(name="spotify", **kwargs)
        self.hub = hub
        self.cover_url = None
        with self.canvas.before:
            Color(*rgb("#141416"))
            self._bg = Rectangle()
        self.bind(size=lambda *a: setattr(self._bg, "size", self.size))
        link = hub.spotify

        row = BoxLayout(padding=[34, 26, 34, 26], spacing=36)

        # --- Left: back button and the album sleeve ---
        left = BoxLayout(orientation="vertical", size_hint_x=0.42, spacing=16)
        back_row = BoxLayout(size_hint_y=None, height=58, spacing=12)
        back_row.add_widget(BackButton(DAY_LOOK, size_hint=(None, None), size=(58, 58),
                                       pos_hint={"center_y": 0.5},
                                       on_press=lambda b: hub.close_spotify()))
        back_row.add_widget(left_label(text="Back to the clock", font_size="17sp",
                                       color=TEXT_DIM))
        left.add_widget(back_row)
        self.sleeve = CoverSleeve()
        left.add_widget(self.sleeve)
        row.add_widget(left)

        # --- Right: details, controls, up next ---
        side = BoxLayout(orientation="vertical", spacing=10)
        top = BoxLayout(size_hint_y=None, height=40)
        top.add_widget(left_label(text="[b]SPOTIFY[/b]  ·  MUSIC HUB", markup=True,
                                  font_size="15sp", color=SPOTIFY_GREEN))
        self.clock_label = Label(font_size="17sp", color=TEXT_DIM, halign="right",
                                 valign="middle", size_hint_x=0.6)
        self.clock_label.bind(size=self.clock_label.setter("text_size"))
        top.add_widget(self.clock_label)
        top.add_widget(Widget(size_hint_x=None, width=8))
        search = SearchPill(text="Search", font_size="15sp", color=rgb("#d3d1c7"),
                            size_hint=(None, None), size=(124, 40), padding=[30, 0, 0, 0],
                            pos_hint={"center_y": 0.5}, on_press=lambda b: hub.open_search())
        top.add_widget(search)
        top.add_widget(Widget(size_hint_x=None, width=4))
        top.add_widget(IconButton(icon="dots", size_hint=(None, None), size=(44, 40),
                                  bg=(0, 0, 0, 0), fg=TEXT, pos_hint={"center_y": 0.5},
                                  on_press=lambda b: hub.open_settings()))
        side.add_widget(top)
        side.add_widget(Widget(size_hint_y=0.25))

        title_row = BoxLayout(size_hint_y=None, height=58, spacing=12)
        self.title_label = left_label(font_size="40sp", bold=True, color=TEXT, shorten=True,
                                      shorten_from="right")
        self.add_button = IconButton(icon="plus", size_hint=(None, None), size=(54, 54),
                                     pos_hint={"center_y": 0.5},
                                     on_press=lambda b: hub.open_add())
        title_row.add_widget(self.title_label)
        title_row.add_widget(self.add_button)
        self.artist_label = left_label(font_size="21sp", color=rgb("#b4b2a9"), shorten=True,
                                       shorten_from="right", size_hint_y=None, height=32)
        side.add_widget(title_row)
        side.add_widget(self.artist_label)

        progress = BoxLayout(size_hint_y=None, height=34, spacing=12)
        self.pos_label = Label(font_size="15sp", color=TEXT_DIM, size_hint_x=None, width=56)
        self.bar = TrackProgress()
        self.dur_label = Label(font_size="15sp", color=TEXT_DIM, size_hint_x=None, width=56)
        for widget in (self.pos_label, self.bar, self.dur_label):
            progress.add_widget(widget)
        side.add_widget(progress)

        controls = BoxLayout(size_hint_y=None, height=100, spacing=16)
        self.shuffle_button = IconButton(icon="shuffle", size_hint=(None, None), size=(64, 64),
                                         bg=(0, 0, 0, 0), pos_hint={"center_y": 0.5},
                                         on_press=lambda b: hub.cycle_shuffle())
        self.prev_button = IconButton(icon="prev", size_hint=(None, None), size=(72, 72),
                                      pos_hint={"center_y": 0.5},
                                      on_press=lambda b: link.previous())
        self.play_button = IconButton(icon="play", size_hint=(None, None), size=(94, 94),
                                      bg=SPOTIFY_GREEN, pos_hint={"center_y": 0.5},
                                      on_press=lambda b: hub.toggle_spotify())
        self.next_button = IconButton(icon="next", size_hint=(None, None), size=(72, 72),
                                      pos_hint={"center_y": 0.5},
                                      on_press=lambda b: link.next())
        self.repeat_button = IconButton(icon="repeat", size_hint=(None, None), size=(64, 64),
                                        bg=(0, 0, 0, 0), pos_hint={"center_y": 0.5},
                                        on_press=lambda b: link.cycle_repeat())
        self.volume = Slider(min=0, max=100, step=1, value=link.volume, value_track=True,
                             value_track_color=SPOTIFY_GREEN, cursor_size=(34, 34))
        self._volume_from_user = True
        self.volume.bind(value=self._volume_moved)
        for widget in (self.shuffle_button, self.prev_button, self.play_button,
                       self.next_button, self.repeat_button, self.volume):
            controls.add_widget(widget)
        side.add_widget(controls)

        side.add_widget(left_label(text="UP NEXT", font_size="14sp", color=TEXT_DIM,
                                   size_hint_y=None, height=26))
        self.next_labels = []
        for _ in range(2):
            label = left_label(font_size="17sp", color=TEXT, markup=True, shorten=True,
                               shorten_from="right", size_hint_y=None, height=30)
            self.next_labels.append(label)
            side.add_widget(label)

        header = BoxLayout(size_hint_y=None, height=40, spacing=10)
        self.playlist_title = left_label(text="YOUR PLAYLISTS", font_size="14sp", color=TEXT_DIM)
        header.add_widget(self.playlist_title)
        self.account_pill = Pill(text="Sign in", font_size="15sp", size_hint_x=None, width=170,
                                 bg=SPOTIFY_GREEN, color=TEXT,
                                 on_press=lambda b: hub.spotify_account_button())
        header.add_widget(self.account_pill)
        side.add_widget(header)
        self.playlist_scroll = ScrollView(do_scroll_y=False, bar_width=0, size_hint_y=None,
                                          height=132)
        self.playlist_row = BoxLayout(size_hint_x=None, spacing=14)
        self.playlist_row.bind(minimum_width=self.playlist_row.setter("width"))
        self.playlist_scroll.add_widget(self.playlist_row)
        side.add_widget(self.playlist_scroll)
        self.playlist_note = left_label(font_size="15sp", color=TEXT_DIM, size_hint_y=None,
                                        height=0, opacity=0)
        side.add_widget(self.playlist_note)
        self.shown_playlists = None
        row.add_widget(side)
        self.add_widget(row)

    def _volume_moved(self, slider, value):
        if self._volume_from_user:
            self.hub.spotify.set_volume(value)

    def _cover_ready(self, path, url):
        if url != self.cover_url:
            return                                  # the song changed while downloading
        try:
            self.sleeve.set_cover(CoreImage(path).texture)
        except Exception as error:
            print("Couldn't show album art:", error)

    def refresh(self, hub, now):
        link = hub.spotify
        self.clock_label.text = now.strftime("%H:%M")      # just the time (no alarm here)
        t = link.track
        if not link.connected:
            self.title_label.text = "Spotify isn't running"
            self.artist_label.text = "It should start by itself in a moment"
        elif not link.logged_in:
            self.title_label.text = "Not connected to Spotify yet"
            self.artist_label.text = "On a phone, open Spotify and choose Music Hub"
        elif not t["title"]:
            self.title_label.text = "Nothing playing"
            self.artist_label.text = "On your phone, open Spotify and choose Music Hub"
        else:
            self.title_label.text = t["title"]
            extra = link.context or t["album"]
            self.artist_label.text = t["artists"] + ("  ·  " + extra if extra else "")
            if hub.is_enhanced_pick():
                self.artist_label.text += "  ·  added by enhanced shuffle"
        duration = t["duration"]
        pos = link.position_ms()
        self.pos_label.text = ms_text(pos) if duration else ""
        self.dur_label.text = ms_text(duration) if duration else ""
        self.bar.fraction = pos / duration if duration else 0
        playing = link.playing()
        self.play_button.icon = "pause" if playing else "play"
        self.sleeve.spinning = playing
        # off: grey; on: green with a dot; enhanced shuffle adds a sparkle, repeat-one a "1"
        # Design A: off = dim grey; on = bright with a small green dot underneath;
        # enhanced shuffle = soft green with a little sparkle; repeat one = a tiny 1
        enhanced = bool(link.shuffle and hub.enhanced_shuffle)
        sh = self.shuffle_button
        sh.fg = SHUFFLE_ENHANCED if enhanced else (TEXT if link.shuffle else SHUFFLE_OFF)
        sh.dot = bool(link.shuffle)
        sh.mark = "sparkle" if enhanced else None
        rp = self.repeat_button
        rp.fg = TEXT if link.repeat != "off" else SHUFFLE_OFF
        rp.dot = link.repeat != "off"
        rp.mark = "one" if link.repeat == "track" else None
        for button in (sh, rp):
            button.dot_colour = SPOTIFY_GREEN
            button.draw()
        if abs(self.volume.value - link.volume) > 1:
            self._volume_from_user = False
            self.volume.value = link.volume
            self._volume_from_user = True
        for label, item in zip(self.next_labels, link.upcoming + [None] * 3):
            if item and item["title"]:
                label.text = "[b]{}[/b]  [color=8a8a90]· {}[/color]".format(
                    escape_markup(item["title"]), escape_markup(item["artists"]))
            else:
                label.text = ""
        web = hub.spotify_web
        if link.logged_in and web.message.startswith("First choose Music Hub"):
            web.message = ""
        if web.signing_in:
            self.account_pill.text = "Signing in..."
            self.account_pill.bg = PANEL
        else:
            self.account_pill.text = "Sign in"
            self.account_pill.bg = SPOTIFY_GREEN
        hide = web.signed_in() and not web.signing_in     # changing account is in the gear now
        self.account_pill.opacity = 0 if hide else 1
        self.account_pill.disabled = hide
        # The + button: hidden when the song is already in the playlist that's playing;
        # green when it isn't (e.g. one slipped in on shuffle).
        uri = t.get("uri") or ""
        there = hub.song_in_playing_playlist()
        show = bool(uri and link.logged_in) and there is not True
        self.add_button.opacity = 1 if show else 0
        self.add_button.disabled = not show
        self.add_button.icon = "plus"
        self.add_button.bg = SPOTIFY_GREEN if there is False else PANEL
        self.add_button.fg = TEXT
        self.playlist_title.text = ("YOUR PLAYLISTS  ·  " + web.account.upper()) if web.account else "YOUR PLAYLISTS"
        note = web.message
        if not note and not web.signed_in():
            note = "Sign in to see your playlists here"
        elif not note and web.signed_in() and not web.playlists:
            note = "Fetching your playlists..."
        self.playlist_note.text = note
        self.playlist_note.opacity = 1 if note else 0
        self.playlist_note.height = 30 if note else 0
        uris = tuple(p["uri"] for p in web.playlists)
        if uris != self.shown_playlists:
            self.shown_playlists = uris
            self.playlist_row.clear_widgets()
            for playlist in web.playlists:
                self.playlist_row.add_widget(PlaylistTile(
                    playlist, size_hint=(None, None), size=(104, 130),
                    on_press=lambda tile: hub.open_playlist(tile.playlist)))
        url = t["cover"]
        if url != self.cover_url:
            self.cover_url = url
            if url:
                fetch_cover(url, lambda path, u=url: self._cover_ready(path, u))
            else:
                self.sleeve.set_cover(None)


# --- Spotify Web API: your playlists on the screen ---
SPOTIFY_APP_FILE = os.path.expanduser("~/.config/music-hub/spotify.json")
REDIRECT_URI = "http://127.0.0.1:8888/callback"
SPOTIFY_SCOPES = ("playlist-read-private playlist-read-collaborative "
                  "playlist-modify-private playlist-modify-public "
                  "user-read-playback-state user-modify-playback-state")
PLAYLIST_MINUTES = 30


def _b64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _post_form(url, fields):
    body = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(request, timeout=15) as reply:
        return json.loads(reply.read().decode())


def pick_image(images, want=300):
    """Chooses the picture closest to the size we need."""
    best, url = None, ""
    for image in images or []:
        if not image.get("url"):
            continue
        width = image.get("width") or want * 2
        score = abs(width - want)
        if best is None or score < best:
            best, url = score, image["url"]
    return url


class SpotifyWeb:
    """Signs in to Spotify once (in a browser on the Pi) and fetches the playlists."""

    def __init__(self):
        self.config = self._load()
        self.access_token = None
        self.expires = 0
        self.playlists = []
        self.account = ""
        self.user_id = ""
        self.songs = {}                    # playlist uri -> set of song uris in it
        self._loading_songs = set()
        self.message = ""
        self.signing_in = False
        self._browser = None
        self._server = None
        self._lock = threading.Lock()
        threading.Thread(target=self._keep_fresh, daemon=True).start()

    # --- Saved details ---
    def _load(self):
        try:
            with open(SPOTIFY_APP_FILE) as file:
                return json.load(file)
        except (OSError, ValueError):
            return {}

    def _save(self):
        os.makedirs(os.path.dirname(SPOTIFY_APP_FILE), exist_ok=True)
        descriptor = os.open(SPOTIFY_APP_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as file:
            json.dump(self.config, file, indent=2)
        os.chmod(SPOTIFY_APP_FILE, 0o600)              # private: only you can read it

    def has_app(self):
        if not self.config.get("client_id"):
            self.config = self._load()             # it may have been added since
        return bool(self.config.get("client_id"))

    def signed_in(self):
        return bool(self.config.get("refresh_token"))

    # --- Signing in ---
    def start_sign_in(self):
        if self.signing_in:
            return
        if not self.has_app():
            self.message = "The Spotify app isn't set up on the Pi yet"
            return
        browser = shutil.which("chromium") or shutil.which("chromium-browser")
        if not browser:
            self.message = "No web browser found on the Pi"
            return
        verifier = _b64url(secrets.token_bytes(64))
        challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
        state = secrets.token_urlsafe(16)
        url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
            "client_id": self.config["client_id"], "response_type": "code",
            "redirect_uri": REDIRECT_URI, "code_challenge_method": "S256",
            "code_challenge": challenge, "scope": SPOTIFY_SCOPES, "state": state,
            "show_dialog": "true"})
        web = self

        class Callback(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if not self.path.startswith("/callback"):
                    self.send_response(404)
                    self.end_headers()
                    return
                ok = query.get("state", [""])[0] == state and "code" in query
                page = ("<h2 style='font-family:sans-serif'>Signed in. Going back to the hub...</h2>"
                        if ok else "<h2 style='font-family:sans-serif'>Sign-in didn't finish. "
                        "Tap Sign in on the hub to try again.</h2>")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(page.encode())
                if ok:
                    threading.Thread(target=web._finish_sign_in,
                                     args=(query["code"][0], verifier), daemon=True).start()
                else:
                    web.message = "Sign-in was cancelled"
                    threading.Thread(target=web._stop_sign_in, daemon=True).start()

            def log_message(self, *args):
                pass

        try:
            self._server = http.server.HTTPServer(("127.0.0.1", 8888), Callback)
        except OSError as error:
            self.message = "Couldn't start sign-in: {}".format(error)
            return
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        profile = tempfile.mkdtemp(prefix="hub-signin-")     # a fresh browser, no old logins
        try:
            self._browser = subprocess.Popen(
                [browser, "--app=" + url, "--start-maximized", "--no-first-run",
                 "--password-store=basic", "--user-data-dir=" + profile],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            self.message = "Couldn't open the browser: {}".format(error)
            self._stop_sign_in()
            return
        self._profile = profile
        self.signing_in = True
        self.message = "Sign in on the screen"
        threading.Thread(target=self._sign_in_timeout, daemon=True).start()

    def _sign_in_timeout(self):
        for _ in range(600):                          # give up after 10 minutes
            time_module.sleep(1)
            if not self.signing_in:
                return
            if self._browser is not None and self._browser.poll() is not None:
                self.message = "Sign-in was closed"
                self._stop_sign_in()
                return
        self.message = "Sign-in timed out"
        self._stop_sign_in()

    def _stop_sign_in(self):
        self.signing_in = False
        if self._server is not None:
            server, self._server = self._server, None
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
        if self._browser is not None:
            browser, self._browser = self._browser, None
            try:
                browser.terminate()
            except Exception:
                pass
        profile = getattr(self, "_profile", None)
        if profile:
            shutil.rmtree(profile, ignore_errors=True)
            self._profile = None

    def _finish_sign_in(self, code, verifier):
        time_module.sleep(1.5)                       # let the "signed in" page show
        try:
            reply = _post_form("https://accounts.spotify.com/api/token", {
                "grant_type": "authorization_code", "code": code,
                "redirect_uri": REDIRECT_URI, "client_id": self.config["client_id"],
                "code_verifier": verifier})
            with self._lock:
                self.access_token = reply["access_token"]
                self.expires = time_module.time() + int(reply.get("expires_in", 3600))
                self.config["refresh_token"] = reply["refresh_token"]
                self.config["scope"] = reply.get("scope") or ""
                self._save()
            self.message = ""
        except Exception as error:
            print("Spotify sign-in failed:", error)
            self.message = "Sign-in didn't work - try again"
        self._stop_sign_in()
        self.refresh_playlists()

    def sign_out(self):
        with self._lock:
            self.config.pop("refresh_token", None)
            self.config.pop("scope", None)
            self._save()
            self.access_token = None
            self.playlists = []
            self.account = ""
            self.user_id = ""
            self.songs = {}

    # --- Talking to the Web API ---
    def _token(self):
        with self._lock:
            if self.access_token and time_module.time() < self.expires - 60:
                return self.access_token
            refresh = self.config.get("refresh_token")
        if not refresh:
            return None
        try:
            reply = _post_form("https://accounts.spotify.com/api/token", {
                "grant_type": "refresh_token", "refresh_token": refresh,
                "client_id": self.config["client_id"]})
        except urllib.error.HTTPError as error:
            if error.code in (400, 401):               # the sign-in was withdrawn
                self.sign_out()
                self.message = "Please sign in to Spotify again"
            return None
        except Exception:
            return None
        with self._lock:
            self.access_token = reply["access_token"]
            self.expires = time_module.time() + int(reply.get("expires_in", 3600))
            if reply.get("refresh_token"):
                self.config["refresh_token"] = reply["refresh_token"]
                self._save()
            return self.access_token

    def api(self, path, method="GET", body=None):
        token = self._token()
        if not token:
            return None
        headers = {"Authorization": "Bearer " + token}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        for attempt in range(3):
            request = urllib.request.Request("https://api.spotify.com/v1" + path, data=data,
                                             headers=headers, method=method)
            try:
                with urllib.request.urlopen(request, timeout=15) as reply:
                    text = reply.read().decode()
                return json.loads(text) if text.strip() else {}
            except urllib.error.HTTPError as error:
                # 429 = "slow down": wait as long as Spotify asks (up to 5 s) and try again
                if error.code != 429 or attempt == 2:
                    raise
                try:
                    wait = float(error.headers.get("Retry-After") or 1)
                except ValueError:
                    wait = 1
                time_module.sleep(min(5, max(0.5, wait)))

    def playlist_tracks(self, playlist_uri, most=500):
        """The songs in a playlist, or None if Spotify won't list them (not her playlist)."""
        playlist_id = playlist_uri.split(":")[-1]
        tracks, offset = [], 0
        while offset < most:
            data = self.api("/playlists/{}/items?limit=50&offset={}".format(playlist_id, offset))
            if not data or "items" not in data:
                return None if offset == 0 else tracks
            for entry in data["items"] or []:
                song = (entry or {}).get("item") or (entry or {}).get("track") or {}
                if not song.get("uri"):
                    continue
                tracks.append({"title": song.get("name") or "",
                               "artists": ", ".join(a.get("name", "") for a in song.get("artists") or []),
                               "duration": int(song.get("duration_ms") or 0),
                               "uri": song["uri"]})
            if not data.get("next"):
                break
            offset += 50
        return tracks

    # --- Searching the Spotify catalogue ---
    @staticmethod
    def _song(song, album=None):
        album = album or song.get("album") or {}
        return {"title": song.get("name") or "",
                "artists": ", ".join(a.get("name", "") for a in song.get("artists") or []),
                "duration": int(song.get("duration_ms") or 0),
                "uri": song.get("uri") or "",
                "album": album.get("name") or "",
                "image": pick_image(album.get("images"), 64)}

    def search(self, query, kind, offset=0):
        """kind is 'track', 'artist' or 'album'. Returns (results, more_to_come).
        Spotify gives developer apps at most 10 results per request."""
        data = self.api("/search?" + urllib.parse.urlencode(
            {"q": query, "type": kind, "limit": 10, "offset": offset}))
        if data is None:
            raise RuntimeError("not signed in")
        block = data.get(kind + "s") or {}
        found = []
        for item in block.get("items") or []:
            if not item or not item.get("uri"):
                continue
            if kind == "track":
                found.append(self._song(item))
            elif kind == "artist":
                found.append({"name": item.get("name") or "", "uri": item["uri"],
                              "image": pick_image(item.get("images"), 64),
                              "big_image": pick_image(item.get("images"), 300)})
            else:
                year = (item.get("release_date") or "")[:4]
                found.append({"name": item.get("name") or "", "uri": item["uri"],
                              "artists": ", ".join(a.get("name", "") for a in item.get("artists") or []),
                              "year": year, "image": pick_image(item.get("images"), 64),
                              "big_image": pick_image(item.get("images"), 300)})
        return found, bool(block.get("next"))

    def find_song(self, title, artist):
        """Finds a song heard on the radio. Returns the best match, or None."""
        def clean(text):
            text = re.sub(r"\s*[\(\[].*?[\)\]]", "", text)       # (Radio Edit), [Live]...
            return re.split(r"\s+(?:feat\.?|ft\.?|featuring|&|x|with)\s+", text,
                            flags=re.I)[0].strip().replace('"', "")
        song, who = clean(title), clean(artist)
        for query in ('track:"{}" artist:"{}"'.format(song, who), "{} {}".format(song, who)):
            found, _ = self.search(query, "track")
            if found:
                low = who.lower()
                for item in found:                 # prefer one with the right artist
                    if low and low in item["artists"].lower():
                        return item
                return found[0]
        return None

    def album_tracks(self, album_uri, most=200):
        album_id = album_uri.split(":")[-1]
        album = self.api("/albums/{}".format(album_id)) or {}
        tracks, offset, limit = [], 0, 50
        while offset < most:
            try:
                data = self.api("/albums/{}/tracks?limit={}&offset={}".format(album_id, limit, offset))
            except urllib.error.HTTPError as error:
                if error.code == 400 and limit > 10:   # in case Spotify lowered the limit
                    limit = 10
                    continue
                raise
            if not data:
                break
            for song in data.get("items") or []:
                if song and song.get("uri"):
                    tracks.append(self._song(song, album))
            if not data.get("next"):
                break
            offset += limit
        return tracks

    def artist_albums(self, artist_uri):
        artist_id = artist_uri.split(":")[-1]
        data = self.api("/artists/{}/albums?include_groups=album,single&limit=10".format(artist_id))
        albums = []
        for item in (data or {}).get("items") or []:
            if item and item.get("uri"):
                albums.append({"name": item.get("name") or "", "uri": item["uri"],
                               "image": pick_image(item.get("images"))})
        return albums

    def play_in_context(self, context_uri, track_uri=None):
        """Starts a playlist on Music Hub, from a chosen song. Returns False if it can't."""
        try:
            devices = (self.api("/me/player/devices") or {}).get("devices") or []
            device = next((d for d in devices if d.get("name") == "Music Hub"), None)
            if device is None:
                return False
            body = {"context_uri": context_uri}
            if track_uri:
                body["offset"] = {"uri": track_uri}
            self.api("/me/player/play?device_id=" + urllib.parse.quote(device["id"]), "PUT", body)
            return True
        except Exception as error:
            print("Web API play didn't work, using Soloist instead:", error)
            return False

    def refresh_playlists(self):
        if not self.signed_in():
            return
        try:
            me = self.api("/me")
            if me:
                self.account = me.get("display_name") or me.get("id") or ""
                self.user_id = me.get("id") or ""
        except Exception:
            pass
        items = []
        try:
            offset = 0
            while offset < 500:                    # 50 at a time, so none are left out
                data = self.api("/me/playlists?limit=50&offset={}".format(offset))
                if not data:
                    break
                items += data.get("items") or []
                if not data.get("next"):
                    break
                offset += 50
        except Exception as error:
            print("Couldn't fetch playlists:", error)
            if not items:
                return
        if not items:
            return
        found = []
        for item in items:
            if item and item.get("uri"):
                owner = (item.get("owner") or {}).get("id") or ""
                found.append({"name": item.get("name") or "Playlist", "uri": item["uri"],
                              "image": pick_image(item.get("images")),
                              "mine": bool(item.get("collaborative"))
                                      or (bool(owner) and owner == self.user_id)})
        self.playlists = found
        self.songs = {}                            # look again when they're next needed

    # --- Adding the song that's playing to a playlist ---
    def can_add(self):
        """Older sign-ins didn't ask Spotify for permission to change playlists."""
        return "playlist-modify" in (self.config.get("scope") or "")

    def own_playlists(self):
        return [p for p in self.playlists if p.get("mine")]

    def has_song(self, playlist_uri, track_uri):
        """True / False, or None if we haven't looked inside that playlist yet."""
        songs = self.songs.get(playlist_uri)
        if songs is None:
            self.load_songs(playlist_uri)
            return None
        return track_uri in songs

    def load_songs(self, playlist_uri):
        if playlist_uri in self._loading_songs or not self.signed_in():
            return
        tried = getattr(self, "_songs_tried", {})
        self._songs_tried = tried
        if time_module.time() - tried.get(playlist_uri, 0) < 60:
            return                                 # tried a moment ago - don't keep asking
        tried[playlist_uri] = time_module.time()
        self._loading_songs.add(playlist_uri)

        def work():
            try:
                tracks = self.playlist_tracks(playlist_uri, most=2000)
                if tracks is not None:
                    self.songs[playlist_uri] = set(t["uri"] for t in tracks)
            except Exception as error:
                print("Couldn't look inside a playlist:", error)
            finally:
                self._loading_songs.discard(playlist_uri)
        threading.Thread(target=work, daemon=True).start()

    def add_song(self, playlist_uri, track_uri):
        """Adds a song. Returns 'added', 'already', 'permission' or 'failed'."""
        if not self.can_add():
            return "permission"
        if track_uri in self.songs.get(playlist_uri, ()):
            return "already"
        playlist_id = playlist_uri.split(":")[-1]
        try:
            self.api("/playlists/{}/items".format(playlist_id), "POST", {"uris": [track_uri]})
        except urllib.error.HTTPError as error:
            print("Couldn't add the song:", error)
            return "permission" if error.code in (401, 403) else "failed"
        except Exception as error:
            print("Couldn't add the song:", error)
            return "failed"
        if playlist_uri in self.songs:
            self.songs[playlist_uri].add(track_uri)
        return "added"

    def _keep_fresh(self):
        while True:
            if self.signed_in():
                self.refresh_playlists()
            time_module.sleep(PLAYLIST_MINUTES * 60)


class PlaylistTile(ButtonBehavior, BoxLayout):
    """A playlist cover with its name underneath."""

    def __init__(self, playlist, **kwargs):
        super().__init__(orientation="vertical", spacing=4, **kwargs)
        self.playlist = playlist
        self.texture = None
        self.art = Widget(size_hint_y=None, height=self.width)
        self.add_widget(self.art)
        name = Label(text=playlist["name"], font_size="13sp", color=TEXT_DIM, shorten=True,
                     shorten_from="right", halign="center", valign="top",
                     size_hint_y=None, height=22)
        name.bind(size=name.setter("text_size"))
        self.add_widget(name)
        self.art.bind(pos=self.draw, size=self.draw)
        self.bind(state=self.draw)
        if playlist["image"]:
            fetch_cover(playlist["image"], self._loaded)

    def _loaded(self, path):
        try:
            self.texture = CoreImage(path).texture
        except Exception:
            self.texture = None
        self.draw()

    def draw(self, *args):
        a = self.art
        side = min(a.width, a.height)
        x, y = a.center_x - side / 2, a.center_y - side / 2
        shade = 0.75 if self.state == "down" else 1.0
        a.canvas.clear()
        with a.canvas:
            Color(0.15 * shade, 0.15 * shade, 0.17 * shade, 1)
            RoundedRectangle(pos=(x, y), size=(side, side), radius=[6])
            if self.texture is not None:
                Color(shade, shade, shade, 1)
                Rectangle(texture=self.texture, pos=(x, y), size=(side, side))
            else:
                Color(*SPOTIFY_GREEN)
                s = side * 0.3
                Ellipse(pos=(x + side / 2 - s / 2, y + side / 2 - s / 2), size=(s, s))


class TrackRow(ButtonBehavior, BoxLayout):
    """One song in a playlist list (used by the scrolling list)."""
    number = StringProperty("")
    title = StringProperty("")
    artists = StringProperty("")
    length = StringProperty("")
    playing = BooleanProperty(False)
    row = NumericProperty(0)
    page = ObjectProperty(None, allownone=True)

    def __init__(self, **kwargs):
        super().__init__(orientation="horizontal", padding=[14, 6], spacing=14, **kwargs)
        self.number_label = Label(font_size="15sp", color=TEXT_DIM, size_hint_x=None, width=40)
        words = BoxLayout(orientation="vertical")
        self.title_label = left_label(font_size="19sp", bold=True, color=TEXT, shorten=True,
                                      shorten_from="right")
        self.artist_label = left_label(font_size="15sp", color=TEXT_DIM, shorten=True,
                                       shorten_from="right")
        words.add_widget(self.title_label)
        words.add_widget(self.artist_label)
        self.length_label = Label(font_size="15sp", color=TEXT_DIM, size_hint_x=None, width=60)
        for widget in (self.number_label, words, self.length_label):
            self.add_widget(widget)
        self.bind(number=self._show, title=self._show, artists=self._show, length=self._show,
                  playing=self._show, pos=self._draw, size=self._draw, state=self._draw)

    def _show(self, *args):
        self.number_label.text = self.number
        self.title_label.text = self.title
        self.artist_label.text = self.artists
        self.length_label.text = self.length
        self.title_label.color = SPOTIFY_GREEN if self.playing else TEXT
        self._draw()

    def _draw(self, *args):
        self.canvas.before.clear()
        with self.canvas.before:
            if self.state == "down":
                Color(*rgb("#2c2c31"))
            elif self.playing:
                Color(*rgb("#1d2a25"))
            else:
                Color(*rgb("#1c1c20"))
            RoundedRectangle(pos=self.pos, size=self.size, radius=[10])

    def on_release(self):
        if self.page is not None:
            self.page.pick(self.row)


class FullPage(FloatLayout):
    """A page that covers the whole screen. Taps never fall through to what's underneath."""

    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True


class PlaylistPage(FullPage):
    """A playlist opened up: cover, Play and Shuffle, and every song to choose from."""

    def __init__(self, hub, playlist, **kwargs):
        super().__init__(**kwargs)
        self.hub = hub
        self.playlist = playlist
        self.tracks = None                         # None = still loading
        self.unavailable = False
        self.highlight = None
        with self.canvas.before:
            Color(*rgb("#141416"))
            self._bg = Rectangle()
        self.bind(pos=self._fill, size=self._fill)

        page = BoxLayout(orientation="vertical", padding=[30, 22, 30, 22], spacing=16)
        top = BoxLayout(size_hint_y=None, height=58, spacing=16)
        top.add_widget(BackButton(DAY_LOOK, size_hint=(None, None), size=(58, 58),
                                  pos_hint={"center_y": 0.5},
                                  on_press=lambda b: hub.close_playlist()))
        top.add_widget(left_label(text=playlist["name"], font_size="28sp", bold=True,
                                  color=TEXT, shorten=True, shorten_from="right"))
        page.add_widget(top)

        middle = BoxLayout(spacing=30)
        left = BoxLayout(orientation="vertical", size_hint_x=None, width=300, spacing=16)
        self.cover = Widget(size_hint_y=None, height=300)
        self.cover_texture = None
        self.cover.bind(pos=self._draw_cover, size=self._draw_cover)
        left.add_widget(self.cover)
        left.add_widget(Pill(text="Play", font_size="20sp", size_hint_y=None, height=64,
                             bg=SPOTIFY_GREEN, color=TEXT,
                             on_press=lambda b: hub.play_playlist_from(playlist, None)))
        left.add_widget(Pill(text="Shuffle", font_size="20sp", size_hint_y=None, height=64,
                             on_press=lambda b: hub.play_playlist_from(playlist, None,
                                                                       shuffle=True)))
        self.count_label = left_label(font_size="15sp", color=TEXT_DIM, size_hint_y=None,
                                      height=30)
        left.add_widget(self.count_label)
        left.add_widget(Widget())
        middle.add_widget(left)

        right = FloatLayout()
        self.list = RecycleView(do_scroll_x=False, bar_width=6,
                                bar_color=list(TEXT_DIM[:3]) + [0.5],
                                size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        rows = RecycleBoxLayout(default_size=(None, 72), default_size_hint=(1, None),
                                size_hint_y=None, orientation="vertical", spacing=6)
        rows.bind(minimum_height=rows.setter("height"))
        self.list.add_widget(rows)
        self.list.viewclass = TrackRow
        right.add_widget(self.list)
        self.note = Label(text="Loading songs...", font_size="19sp", color=TEXT_DIM,
                          halign="center", valign="middle",
                          size_hint=(0.9, 0.5), pos_hint={"center_x": 0.5, "center_y": 0.5})
        self.note.bind(size=self.note.setter("text_size"))
        right.add_widget(self.note)
        middle.add_widget(right)
        page.add_widget(middle)
        self.add_widget(page)
        if playlist.get("image"):
            fetch_cover(playlist["image"], self._cover_loaded)

    def _fill(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size

    def _cover_loaded(self, path):
        try:
            self.cover_texture = CoreImage(path).texture
        except Exception:
            self.cover_texture = None
        self._draw_cover()

    def _draw_cover(self, *args):
        c = self.cover
        side = min(c.width, c.height)
        c.canvas.clear()
        with c.canvas:
            Color(*rgb("#1f1f24"))
            RoundedRectangle(pos=c.pos, size=(side, side), radius=[10])
            if self.cover_texture is not None:
                Color(1, 1, 1, 1)
                Rectangle(texture=self.cover_texture, pos=c.pos, size=(side, side))
            else:
                Color(*SPOTIFY_GREEN)
                s = side * 0.3
                Ellipse(pos=(c.x + side / 2 - s / 2, c.y + side / 2 - s / 2), size=(s, s))

    # Touches never reach the screens behind this page
    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True

    def set_tracks(self, tracks):
        if tracks is None:
            self.unavailable = True
            self.tracks = []
            if self.playlist["uri"].startswith("spotify:album:"):
                self.note.text = "Couldn't load this album's songs. Tap Play to play it."
            else:
                self.note.text = ("Spotify only lets the hub list the songs in playlists you made. "
                                  "Tap Play to play this one.")
            self.count_label.text = ""
            return
        self.tracks = tracks
        self.note.text = "" if tracks else "This playlist is empty"
        self.count_label.text = "{} songs".format(len(tracks))
        self._fill_rows()

    def _fill_rows(self):
        self.list.data = [{"number": str(i + 1), "title": t["title"], "artists": t["artists"],
                           "length": ms_text(t["duration"]) if t["duration"] else "",
                           "playing": i == self.highlight, "row": i, "page": self}
                          for i, t in enumerate(self.tracks or [])]

    def pick(self, index):
        if self.tracks and 0 <= index < len(self.tracks):
            self.hub.play_playlist_from(self.playlist, index)

    def refresh(self):
        """Highlights the song that's playing."""
        if not self.tracks:
            return
        playing = self.hub.spotify.track
        found = None
        for i, t in enumerate(self.tracks):
            if t["title"] == playing["title"] and (not playing["artists"]
                                                   or t["artists"].split(",")[0] in playing["artists"]):
                found = i
                break
        if found != self.highlight:
            self.highlight = found
            self._fill_rows()


# ============================================================
#  Searching Spotify: keyboard, search page, artist page
# ============================================================
_THUMBS = {}


def load_thumb(url, done):
    """Small pictures for the result rows, kept so scrolling back doesn't reload them."""
    if not url:
        done(None)
    elif url in _THUMBS:
        done(_THUMBS[url])
    else:
        def loaded(path):
            try:
                _THUMBS[url] = CoreImage(path).texture
            except Exception:
                _THUMBS[url] = None
            done(_THUMBS[url])
        fetch_cover(url, loaded)


class KeyButton(ButtonBehavior, Label):
    """One key on the on-screen keyboard."""

    def __init__(self, value, bg=None, **kwargs):
        kwargs.setdefault("font_size", "22sp")
        super().__init__(**kwargs)
        self.value = value
        self.bg = bg or rgb("#2c2c31")
        with self.canvas.before:
            self._colour = Color(*self.bg)
            self._shape = RoundedRectangle(radius=[10])
        self.bind(pos=self._draw, size=self._draw, state=self._draw)

    def _draw(self, *args):
        self._shape.pos = self.pos
        self._shape.size = self.size
        shade = 1.45 if self.state == "down" else 1.0
        r, g, b, a = self.bg
        self._colour.rgba = (min(1, r * shade), min(1, g * shade), min(1, b * shade), a)


KEY_LETTERS = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
KEY_NUMBERS = ["1234567890", "-'&!?.,/:", "()@#+$="]
KEY_SYMBOLS = ["[]{}%^*+=~", "_\\|<>€£;\"", ".,?!'`"]


class OnScreenKeyboard(BoxLayout):
    """A big touch keyboard. Calls typed(text), back(), search()."""

    def __init__(self, typed, back, search, action_text="Search", symbols=False, **kwargs):
        super().__init__(orientation="vertical", spacing=8, **kwargs)
        self.typed, self.back, self.search = typed, back, search
        self.action_text = action_text
        self.allow_symbols = symbols               # an extra page of symbols (passwords)
        self.shift = False
        self.numbers = False
        self.symbols = False
        self.build()

    def build(self):
        self.clear_widgets()
        rows = KEY_SYMBOLS if self.symbols else (KEY_NUMBERS if self.numbers else KEY_LETTERS)
        for i, keys in enumerate(rows):
            row = BoxLayout(spacing=8)
            if i == 1:
                row.add_widget(Widget(size_hint_x=0.5))
            if i == 2:
                if self.numbers and self.allow_symbols:
                    row.add_widget(KeyButton("sym", text="123" if self.symbols else "#+=",
                                             font_size="17sp", size_hint_x=1.5,
                                             bg=rgb("#3a3a40"), color=TEXT,
                                             on_press=lambda k: self.toggle_symbols()))
                elif self.numbers:
                    row.add_widget(Widget(size_hint_x=1.5))
                else:
                    row.add_widget(KeyButton("shift", text="Shift", font_size="17sp", size_hint_x=1.5,
                                             bg=SPOTIFY_GREEN if self.shift else rgb("#3a3a40"),
                                             color=rgb("#04342c") if self.shift else TEXT,
                                             on_press=lambda k: self.toggle_shift()))
            for key in keys:
                text = key.upper() if self.shift else key
                row.add_widget(KeyButton(text, text=text, color=TEXT,
                                         on_press=lambda k: self.press(k.value)))
            if i == 1:
                row.add_widget(Widget(size_hint_x=0.5))
            if i == 2:
                row.add_widget(KeyButton("back", text="Delete", font_size="17sp", size_hint_x=1.5,
                                         bg=rgb("#3a3a40"), color=TEXT,
                                         on_press=lambda k: self.back()))
            self.add_widget(row)
        bottom = BoxLayout(spacing=8)
        bottom.add_widget(KeyButton("mode", text="ABC" if self.numbers else "123",
                                    font_size="17sp", size_hint_x=1.5, bg=rgb("#3a3a40"),
                                    color=TEXT, on_press=lambda k: self.toggle_numbers()))
        bottom.add_widget(KeyButton(" ", text="space", font_size="17sp", size_hint_x=6,
                                    color=TEXT, on_press=lambda k: self.press(" ")))
        bottom.add_widget(KeyButton("search", text=self.action_text, font_size="19sp", bold=True,
                                    size_hint_x=2.5, bg=SPOTIFY_GREEN, color=rgb("#04342c"),
                                    on_press=lambda k: self.search()))
        self.add_widget(bottom)

    def press(self, text):
        self.typed(text)
        if self.shift:                             # capital for one letter, like a phone
            self.shift = False
            self.build()

    def toggle_shift(self):
        self.shift = not self.shift
        self.build()

    def toggle_numbers(self):
        self.numbers = not self.numbers
        self.symbols = False
        self.shift = False
        self.build()

    def toggle_symbols(self):
        self.symbols = not self.symbols
        self.build()


class SearchField(ButtonBehavior, BoxLayout):
    """The search bar. Shows what's typed, with a cursor while the keyboard is up."""

    def __init__(self, **kwargs):
        super().__init__(padding=[18, 0, 18, 0], spacing=12, **kwargs)
        self.icon = IconButton(icon="search", size_hint=(None, None), size=(36, 36),
                               bg=(0, 0, 0, 0), fg=TEXT_DIM, pos_hint={"center_y": 0.5})
        self.add_widget(self.icon)
        self.label = left_label(font_size="22sp", color=TEXT, markup=True, shorten=True,
                                shorten_from="left")
        self.add_widget(self.label)
        with self.canvas.before:
            Color(*PANEL)
            self._shape = RoundedRectangle(radius=[28])
        self.bind(pos=self._draw, size=self._draw)

    def _draw(self, *args):
        self._shape.pos = self.pos
        self._shape.size = self.size

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):         # the whole bar is one button
            self.dispatch("on_press")
            return True
        return False

    def show(self, text, typing):
        if text:
            self.label.text = escape_markup(text) + ("[color=1db954]|[/color]" if typing else "")
        else:
            self.label.text = ("[color=1db954]|[/color]" if typing else "") + \
                "[color=8a8a90]Songs, artists or albums[/color]"


class SearchRow(ButtonBehavior, BoxLayout):
    """One search result (song, artist or album), or the 'More' row at the bottom."""
    title = StringProperty("")
    subtitle = StringProperty("")
    length = StringProperty("")
    image = StringProperty("")
    kind = StringProperty("track")
    index = NumericProperty(0)
    page = ObjectProperty(None, allownone=True)

    def __init__(self, **kwargs):
        super().__init__(orientation="horizontal", padding=[12, 6, 12, 6], spacing=14, **kwargs)
        self.texture = None
        self.thumb = Widget(size_hint_x=None, width=60)
        self.thumb.bind(pos=self._draw, size=self._draw)
        words = BoxLayout(orientation="vertical")
        self.title_label = left_label(font_size="19sp", bold=True, color=TEXT, shorten=True,
                                      shorten_from="right")
        self.sub_label = left_label(font_size="15sp", color=TEXT_DIM, shorten=True,
                                    shorten_from="right")
        words.add_widget(self.title_label)
        words.add_widget(self.sub_label)
        self.length_label = Label(font_size="15sp", color=TEXT_DIM, size_hint_x=None, width=60)
        self.plus = IconButton(icon="plus", size_hint=(None, None), size=(50, 50),
                               pos_hint={"center_y": 0.5}, on_press=lambda b: self._plus())
        for widget in (self.thumb, words, self.length_label, self.plus):
            self.add_widget(widget)
        self.bind(title=self._show, subtitle=self._show, length=self._show, kind=self._show,
                  image=self._new_image, pos=self._draw, size=self._draw, state=self._draw)

    def _show(self, *args):
        more = self.kind == "more"
        self.title_label.text = self.title
        self.title_label.halign = "center" if more else "left"
        self.title_label.color = SPOTIFY_GREEN if more else TEXT
        self.sub_label.text = self.subtitle
        self.length_label.text = self.length
        self.plus.opacity = 1 if self.kind == "track" else 0
        self.plus.disabled = self.kind != "track"
        self.thumb.width = 0 if more else 60
        self._draw()

    def _new_image(self, *args):
        self.texture = None
        self._draw()
        url = self.image
        load_thumb(url, lambda texture: self._loaded(url, texture))

    def _loaded(self, url, texture):
        if url == self.image:                      # rows get reused while scrolling
            self.texture = texture
            self._draw()

    def _draw(self, *args):
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*rgb("#2c2c31" if self.state == "down" else "#1c1c20"))
            RoundedRectangle(pos=self.pos, size=self.size, radius=[10])
            if self.kind != "more":
                t = self.thumb
                side = min(t.width, t.height)
                x, y = t.center_x - side / 2, t.center_y - side / 2
                if self.texture is not None:
                    Color(1, 1, 1, 1)
                else:
                    Color(*rgb("#3a3a3f"))
                if self.kind == "artist":           # artists get round pictures
                    Ellipse(pos=(x, y), size=(side, side), texture=self.texture)
                else:
                    RoundedRectangle(pos=(x, y), size=(side, side), radius=[6],
                                     texture=self.texture)

    def _plus(self):
        if self.page is not None:
            self.page.add_to_playlist(self.index)

    def on_release(self):
        if self.page is not None:
            self.page.pick(self.index)


def result_list():
    """A scrolling list of SearchRows."""
    view = RecycleView(do_scroll_x=False, bar_width=6, bar_color=list(TEXT_DIM[:3]) + [0.5])
    rows = RecycleBoxLayout(default_size=(None, 76), default_size_hint=(1, None),
                            size_hint_y=None, orientation="vertical", spacing=6)
    rows.bind(minimum_height=rows.setter("height"))
    view.add_widget(rows)
    view.viewclass = SearchRow
    return view


def song_rows(songs, page, more=False):
    data = [{"kind": "track", "title": t["title"],
             "subtitle": t["artists"] + ("  ·  " + t["album"] if t.get("album") else ""),
             "length": ms_text(t["duration"]) if t["duration"] else "",
             "image": t.get("image") or "", "index": i, "page": page}
            for i, t in enumerate(songs)]
    if more:
        data.append({"kind": "more", "title": "More", "subtitle": "", "length": "",
                     "image": "", "index": len(songs), "page": page})
    return data


SEARCH_KINDS = (("track", "Songs"), ("artist", "Artists"), ("album", "Albums"))
SEARCH_LETTERS = 60


class SearchPage(FullPage):
    """Type with the on-screen keyboard; results as Songs, Artists or Albums."""

    def __init__(self, hub, **kwargs):
        super().__init__(**kwargs)
        self.hub = hub
        self.query = ""
        self.searched = ""                         # the words the results are for
        self.kind = "track"
        self.results = {k: [] for k, _ in SEARCH_KINDS}
        self.more = {k: False for k, _ in SEARCH_KINDS}
        self.done = {k: False for k, _ in SEARCH_KINDS}   # searched this tab yet?
        self.request = 0
        self.typing = True
        with self.canvas.before:
            Color(*rgb("#141416"))
            self._bg = Rectangle()
        self.bind(pos=self._fill, size=self._fill)

        page = BoxLayout(orientation="vertical", padding=[30, 20, 30, 20], spacing=12)
        top = BoxLayout(size_hint_y=None, height=58, spacing=14)
        top.add_widget(BackButton(DAY_LOOK, size_hint=(None, None), size=(58, 58),
                                  pos_hint={"center_y": 0.5},
                                  on_press=lambda b: hub.close_search()))
        self.field = SearchField(on_press=lambda f: self.show_keyboard(True))
        top.add_widget(self.field)
        top.add_widget(IconButton(icon="cross", size_hint=(None, None), size=(58, 58),
                                  pos_hint={"center_y": 0.5}, on_press=lambda b: self.clear()))
        page.add_widget(top)

        self.tabs_row = BoxLayout(size_hint_y=None, height=48, spacing=10)
        self.tabs = {}
        for kind, name in SEARCH_KINDS:
            tab = Pill(text=name, font_size="17sp", size_hint_x=None, width=140,
                       on_press=lambda b, k=kind: self.choose_tab(k))
            self.tabs[kind] = tab
            self.tabs_row.add_widget(tab)
        self.tabs_row.add_widget(Widget())
        page.add_widget(self.tabs_row)

        body = FloatLayout()
        self.list = result_list()
        self.list.size_hint = (1, 1)
        self.list.pos_hint = {"x": 0, "y": 0}
        body.add_widget(self.list)
        self.note = Label(font_size="19sp", color=TEXT_DIM, halign="center", valign="middle",
                          size_hint=(0.9, 0.8), pos_hint={"center_x": 0.5, "center_y": 0.5})
        self.note.bind(size=self.note.setter("text_size"))
        body.add_widget(self.note)
        page.add_widget(body)

        self.keyboard = OnScreenKeyboard(self.type_text, self.delete, self.run_search,
                                         size_hint_y=None, height=330)
        page.add_widget(self.keyboard)
        self.add_widget(page)
        self.show_keyboard(True)
        self.update()

    def _fill(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size

    # --- Typing ---
    def type_text(self, text):
        if len(self.query) < SEARCH_LETTERS:
            self.query += text
            self.update()

    def delete(self):
        self.query = self.query[:-1]
        self.update()

    def clear(self):
        self.query = ""
        self.show_keyboard(True)

    def show_keyboard(self, show):
        self.typing = show
        self.keyboard.height = 330 if show else 0
        self.keyboard.opacity = 1 if show else 0
        self.keyboard.disabled = not show
        self.update()

    # --- Searching ---
    def run_search(self):
        words = self.query.strip()
        if not words:
            return
        self.searched = words
        for k, _ in SEARCH_KINDS:
            self.results[k], self.more[k], self.done[k] = [], False, False
        self.show_keyboard(False)
        self.fetch(self.kind)

    def choose_tab(self, kind):
        self.kind = kind
        if self.searched and not self.done[kind]:
            self.fetch(kind)
        self.update()

    def fetch(self, kind, offset=0):
        if not self.hub.spotify_web.signed_in():
            self.note.text = "Sign in from the gear first (step 2) to search Spotify."
            return
        self.request += 1
        ticket, words = self.request, self.searched
        if offset == 0:
            self.note.text = "Searching..."
            self.list.data = []

        def work():
            try:
                found, more = self.hub.spotify_web.search(words, kind, offset)
                error = None
            except Exception as problem:
                print("Search didn't work:", problem)
                found, more, error = [], False, problem
            Clock.schedule_once(lambda dt: self._arrived(ticket, kind, offset, found, more, error))
        threading.Thread(target=work, daemon=True).start()

    def _arrived(self, ticket, kind, offset, found, more, error):
        if ticket != self.request:
            return                                 # a newer search has started
        if error is not None:
            self.note.text = "Search didn't work. Check the internet and try again."
            self.list.data = []
            return
        self.results[kind] = (self.results[kind] if offset else []) + found
        self.more[kind] = more
        self.done[kind] = True
        self.update()

    # --- Showing ---
    def update(self):
        self.field.show(self.query, self.typing)
        for kind, tab in self.tabs.items():
            on = kind == self.kind
            tab.bg = SPOTIFY_GREEN if on else PANEL
            tab.color = rgb("#04342c") if on else TEXT
        show_tabs = bool(self.searched)
        self.tabs_row.opacity = 1 if show_tabs else 0
        self.tabs_row.disabled = not show_tabs
        items = self.results[self.kind]
        more = self.more[self.kind]
        if self.kind == "track":
            data = song_rows(items, self, more)
        else:
            data = []
            for i, item in enumerate(items):
                if self.kind == "artist":
                    sub = "Artist"
                else:
                    sub = item["artists"] + ("  ·  " + item["year"] if item["year"] else "")
                data.append({"kind": self.kind, "title": item["name"], "subtitle": sub,
                             "length": "", "image": item["image"], "index": i, "page": self})
            if more:
                data.append({"kind": "more", "title": "More", "subtitle": "", "length": "",
                             "image": "", "index": len(items), "page": self})
        self.list.data = data
        if not self.searched:
            self.note.text = "" if self.typing else "Tap the bar to type"
        elif self.done[self.kind] and not items:
            self.note.text = "Nothing found for \u201c{}\u201d".format(self.searched)
        elif self.done[self.kind]:
            self.note.text = ""

    def pick(self, index):
        items = self.results[self.kind]
        if index >= len(items):                    # the More row
            self.fetch(self.kind, offset=len(items))
            return
        item = items[index]
        if self.kind == "track":
            self.hub.search_play(item)
        elif self.kind == "artist":
            self.hub.open_artist(item)
        else:
            self.hub.open_playlist({"name": item["name"], "uri": item["uri"],
                                    "image": item.get("big_image") or item["image"]})

    def add_to_playlist(self, index):
        items = self.results["track"]
        if self.kind == "track" and index < len(items):
            self.hub.open_add(items[index])


class ArtistPage(FullPage):
    """An artist: songs by them (from a search) and their albums."""

    def __init__(self, hub, artist, **kwargs):
        super().__init__(**kwargs)
        self.hub = hub
        self.artist = artist
        self.songs = []
        with self.canvas.before:
            Color(*rgb("#141416"))
            self._bg = Rectangle()
        self.bind(pos=self._fill, size=self._fill)
        page = BoxLayout(orientation="vertical", padding=[30, 20, 30, 20], spacing=10)
        top = BoxLayout(size_hint_y=None, height=58, spacing=16)
        top.add_widget(BackButton(DAY_LOOK, size_hint=(None, None), size=(58, 58),
                                  pos_hint={"center_y": 0.5},
                                  on_press=lambda b: hub.close_artist()))
        top.add_widget(left_label(text=artist["name"], font_size="28sp", bold=True, color=TEXT,
                                  shorten=True, shorten_from="right"))
        page.add_widget(top)
        page.add_widget(left_label(text="SONGS", font_size="14sp", color=TEXT_DIM,
                                   size_hint_y=None, height=24))
        body = FloatLayout()
        self.list = result_list()
        self.list.size_hint = (1, 1)
        self.list.pos_hint = {"x": 0, "y": 0}
        body.add_widget(self.list)
        self.note = Label(text="Loading...", font_size="18sp", color=TEXT_DIM,
                          size_hint=(0.9, 0.6), pos_hint={"center_x": 0.5, "center_y": 0.5})
        body.add_widget(self.note)
        page.add_widget(body)
        page.add_widget(left_label(text="ALBUMS", font_size="14sp", color=TEXT_DIM,
                                   size_hint_y=None, height=24))
        scroll = ScrollView(do_scroll_y=False, bar_width=0, size_hint_y=None, height=136)
        self.album_row = BoxLayout(size_hint_x=None, spacing=14)
        self.album_row.bind(minimum_width=self.album_row.setter("width"))
        scroll.add_widget(self.album_row)
        page.add_widget(scroll)
        self.add_widget(page)

    def _fill(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size

    def set_results(self, songs, albums):
        self.songs = songs or []
        self.list.data = song_rows(self.songs, self)
        self.note.text = "" if self.songs else "No songs found"
        self.album_row.clear_widgets()
        for album in albums or []:
            self.album_row.add_widget(PlaylistTile(
                album, size_hint=(None, None), size=(104, 132),
                on_press=lambda tile: self.hub.open_playlist(tile.playlist)))

    def pick(self, index):
        if index < len(self.songs):
            self.hub.search_play(self.songs[index])

    def add_to_playlist(self, index):
        if index < len(self.songs):
            self.hub.open_add(self.songs[index])


# ============================================================
#  Pop-up panels on the Spotify screen
# ============================================================
class ModalPanel(FloatLayout):
    """A dark see-through layer with a rounded card in the middle.
    Taps outside the card do nothing (so nothing underneath gets pressed)."""

    def __init__(self, card_size=(660, 470), **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(0, 0, 0, 0.65)
            self._shade = Rectangle()
        self.card = BoxLayout(orientation="vertical", size_hint=(None, None), size=card_size,
                              pos_hint={"center_x": 0.5, "center_y": 0.5},
                              padding=[28, 22, 28, 22], spacing=10)
        with self.card.canvas.before:
            Color(*rgb("#1e1e21"))
            self._card_bg = RoundedRectangle(radius=[18])
        self.card.bind(pos=self._draw_card, size=self._draw_card)
        self.bind(pos=self._fill, size=self._fill)
        self.add_widget(self.card)

    def _fill(self, *args):
        self._shade.pos = self.pos
        self._shade.size = self.size

    def _draw_card(self, *args):
        self._card_bg.pos = self.card.pos
        self._card_bg.size = self.card.size

    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True                                # swallow every tap

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True


class StepDot(Widget):
    """A numbered circle: outlined while waiting, green when it's the current step,
    green with a tick when it's done."""
    number = StringProperty("1")
    look = StringProperty("waiting")       # waiting, current, done

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.label = Label(bold=True, font_size="16sp")
        self.add_widget(self.label)
        self.bind(pos=self.draw, size=self.draw, number=self.draw, look=self.draw)

    def draw(self, *args):
        self.canvas.before.clear()
        d = min(self.width, self.height)
        cx, cy = self.center
        with self.canvas.before:
            if self.look == "waiting":
                Color(*rgb("#5f5e5a"))
                Line(circle=(cx, cy, d / 2 - 1.5), width=1.5)
            else:
                Color(*SPOTIFY_GREEN)
                Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d))
            if self.look == "done":
                Color(*rgb("#04342c"))
                s = d * 0.2
                Line(points=[cx - s * 1.1, cy, cx - s * 0.3, cy - s * 0.8, cx + s * 1.2, cy + s * 0.8],
                     width=max(2, d * 0.07), cap="round", joint="round")
        self.label.text = "" if self.look == "done" else self.number
        self.label.color = TEXT_DIM if self.look == "waiting" else rgb("#04342c")
        self.label.center = self.center


class SetupStep(BoxLayout):
    """One step: number, title and explanation, and a button on the right."""

    def __init__(self, number, title, on_button, **kwargs):
        super().__init__(spacing=16, size_hint_y=None, height=104, **kwargs)
        self.dot = StepDot(number=number, size_hint=(None, None), size=(40, 40),
                           pos_hint={"center_y": 0.5})
        self.add_widget(self.dot)
        words = BoxLayout(orientation="vertical", spacing=2)
        self.title = left_label(text=title, font_size="19sp", bold=True, color=TEXT,
                                size_hint_y=None, height=30)
        self.detail = Label(font_size="15sp", color=rgb("#b4b2a9"), halign="left",
                            valign="top")
        self.detail.bind(size=self.detail.setter("text_size"))
        words.add_widget(self.title)
        words.add_widget(self.detail)
        self.add_widget(words)
        self.button = Pill(font_size="16sp", size_hint=(None, None), size=(150, 56),
                           pos_hint={"center_y": 0.5}, on_press=lambda b: on_button())
        self.add_widget(self.button)

    def show(self, look, detail, button, green=False):
        self.dot.look = look
        self.detail.text = detail
        self.title.color = TEXT if look != "waiting" else rgb("#b4b2a9")
        self.button.text = button
        self.button.bg = SPOTIFY_GREEN if green else PANEL
        self.button.opacity = 1 if button else 0
        self.button.disabled = not button


class SetupPanel(ModalPanel):
    """The gear: link the hub to a new Spotify account in two steps."""

    def __init__(self, hub, **kwargs):
        super().__init__(card_size=(700, 470), **kwargs)
        self.hub = hub
        c = self.card
        c.add_widget(left_label(text="Set up Spotify", font_size="24sp", bold=True, color=TEXT,
                                size_hint_y=None, height=38))
        c.add_widget(left_label(text="Use this to switch the hub to a new Spotify account.",
                                font_size="15sp", color=TEXT_DIM, size_hint_y=None, height=26))
        self.pair_step = SetupStep("1", "Pair your phone", hub.pair_button)
        self.sign_step = SetupStep("2", "Sign in for playlists", hub.setup_sign_in_button)
        for step in (self.pair_step, self.sign_step):
            c.add_widget(Widget(size_hint_y=None, height=1))
            c.add_widget(step)
        c.add_widget(Widget())
        bottom = BoxLayout(size_hint_y=None, height=56)
        bottom.add_widget(Widget())
        self.close_pill = Pill(text="Done", font_size="17sp", size_hint_x=None, width=150,
                               on_press=lambda b: hub.close_setup())
        bottom.add_widget(self.close_pill)
        c.add_widget(bottom)
        self.refresh()

    def refresh(self):
        pairer, web = self.hub.pairer, self.hub.spotify_web
        if pairer.state == "waiting":
            left = pairer.seconds_left()
            self.pair_step.show("current", "On the phone (same Wi-Fi), open Spotify, tap the "
                                "devices icon and choose Music Hub.   {}:{:02d} left".format(
                                    left // 60, left % 60), "Cancel")
        elif pairer.state == "starting":
            self.pair_step.show("current", "Getting ready...", "")
        elif pairer.state == "done":
            self.pair_step.show("done", "Paired. Music Hub now plays from that phone's "
                                "Spotify account.", "Pair again")
        elif pairer.state == "failed":
            self.pair_step.show("current", pairer.message, "Try again", green=True)
        else:
            self.pair_step.show("current", "Links the hub to the Spotify account on a phone. "
                                "The phone needs to be on the same Wi-Fi.", "Start", green=True)

        paired_first = pairer.state == "done"
        if web.signing_in:
            self.sign_step.show("current", "Sign in on the screen...", "")
        elif web.signed_in():
            name = web.account or "your account"
            detail = "Signed in as {}.".format(name)
            if not web.can_add():
                detail += " Sign in again to let the hub add songs to playlists."
            if web.message:
                detail = web.message
            self.sign_step.show("done" if web.can_add() else "current", detail,
                                "Change", green=paired_first or not web.can_add())
        else:
            detail = web.message or ("Shows your playlists and lets you add songs. "
                                     "Your email must be on the app's user list first.")
            self.sign_step.show("current" if paired_first else "waiting", detail, "Sign in",
                                green=paired_first)
        self.close_pill.disabled = pairer.busy()
        self.close_pill.opacity = 0.4 if pairer.busy() else 1


class PlaylistChoice(ButtonBehavior, BoxLayout):
    """One row in the 'add to playlist' list."""

    def __init__(self, playlist, **kwargs):
        super().__init__(spacing=12, padding=[16, 0, 16, 0], size_hint_y=None, height=62,
                         **kwargs)
        self.playlist = playlist
        with self.canvas.before:
            self._colour = Color(*PANEL)
            self._shape = RoundedRectangle(radius=[14])
        self.bind(pos=self._draw, size=self._draw, state=self._draw)
        self.add_widget(left_label(text=playlist["name"], font_size="18sp", color=TEXT,
                                   shorten=True, shorten_from="right"))
        self.status = Label(font_size="15sp", color=TEXT_DIM, size_hint_x=None, width=150,
                            halign="right", valign="middle")
        self.status.bind(size=self.status.setter("text_size"))
        self.add_widget(self.status)

    def _draw(self, *args):
        self._shape.pos = self.pos
        self._shape.size = self.size
        shade = 0.7 if self.state == "down" else 1.0
        self._colour.rgba = [PANEL[0] * shade, PANEL[1] * shade, PANEL[2] * shade, 1]


class AddToPlaylistPanel(ModalPanel):
    """Choose one of her own playlists to add the song that's playing to."""

    def __init__(self, hub, song, heading="Add to a playlist", note="", **kwargs):
        super().__init__(card_size=(700, 540 if note else 520), **kwargs)
        self.hub = hub
        self.song = song
        self.rows = []
        self.shown = None
        c = self.card
        c.add_widget(left_label(text=heading, font_size="24sp", bold=True,
                                color=TEXT, size_hint_y=None, height=38))
        line = BoxLayout(size_hint_y=None, height=60 if song.get("image") else 28, spacing=14)
        if song.get("image"):
            self.cover = Widget(size_hint=(None, None), size=(56, 56), pos_hint={"center_y": 0.5})
            self.cover_texture = None
            self.cover.bind(pos=lambda *a: self._show_cover(self.cover_texture))
            line.add_widget(self.cover)
            load_thumb(song["image"], lambda texture: self._show_cover(texture))
        words = song["title"] + "  ·  " + song["artists"]
        if song.get("album"):
            words += "  ·  " + song["album"]
        line.add_widget(left_label(text=words, font_size="17sp", color=TEXT, shorten=True,
                                   shorten_from="right"))
        c.add_widget(line)
        if note:
            c.add_widget(left_label(text=note, font_size="15sp", color=TEXT_DIM,
                                    size_hint_y=None, height=24))
        self.scroll = ScrollView(do_scroll_x=False, bar_width=5)
        self.list = BoxLayout(orientation="vertical", spacing=8, size_hint_y=None)
        self.list.bind(minimum_height=self.list.setter("height"))
        self.scroll.add_widget(self.list)
        c.add_widget(self.scroll)
        self.message = Label(font_size="16sp", color=SPOTIFY_GREEN, halign="left",
                             valign="middle", size_hint_y=None, height=34)
        self.message.bind(size=self.message.setter("text_size"))
        c.add_widget(self.message)
        bottom = BoxLayout(size_hint_y=None, height=56)
        bottom.add_widget(Widget())
        bottom.add_widget(Pill(text="Close", font_size="17sp", size_hint_x=None, width=150,
                               on_press=lambda b: hub.close_add()))
        c.add_widget(bottom)
        self.note = ""
        self.refresh()

    def say(self, text):
        self.note = text
        self.refresh()

    def _show_cover(self, texture):
        self.cover_texture = texture
        spot = self.cover
        spot.canvas.clear()
        with spot.canvas:
            Color(*(rgb("#3a3a3f") if texture is None else (1, 1, 1, 1)))
            RoundedRectangle(pos=spot.pos, size=spot.size, radius=[6], texture=texture)

    def refresh(self):
        web = self.hub.spotify_web
        if not web.signed_in():
            text = "Sign in from the gear first (step 2) to choose a playlist."
            mine = []
        elif not web.can_add():
            text = "Sign in again from the gear (step 2) to let the hub add songs."
            mine = []
        else:
            mine = web.own_playlists()
            text = "" if mine else "There aren't any playlists of your own to add to yet."
        self.message.text = self.note or text
        uris = tuple(p["uri"] for p in mine)
        if uris != self.shown:
            self.shown = uris
            self.list.clear_widgets()
            self.rows = []
            for playlist in mine:
                row = PlaylistChoice(playlist,
                                     on_press=lambda r: self.hub.add_song_to(r.playlist, self.song))
                self.rows.append(row)
                self.list.add_widget(row)
        for row in self.rows:
            there = web.has_song(row.playlist["uri"], self.song["uri"])
            if there:
                row.status.text = "Already in it"
                row.status.color = TEXT_DIM
            else:
                row.status.text = "Add  +"
                row.status.color = SPOTIFY_GREEN


class SpotifyAlarmChooser(ModalPanel):
    """Pick a playlist to wake up to."""

    def __init__(self, hub, page, **kwargs):
        super().__init__(card_size=(700, 520), **kwargs)
        self.hub = hub
        self.page = page
        web = hub.spotify_web
        c = self.card
        c.add_widget(left_label(text="Wake up to a playlist", font_size="24sp", bold=True,
                                color=TEXT, size_hint_y=None, height=38))
        current = page.tone
        backup = hub.settings.get("backup_tone") or TONES[0][0]
        if not is_spotify_tone(current):
            backup = current                       # the tone she had becomes the backup
        self.backup = backup
        c.add_widget(left_label(
            text="Plays from the first song. If Spotify can't start within {} seconds, "
                 "{} plays instead.".format(SPOTIFY_ALARM_WAIT, tone_name(backup)),
            font_size="15sp", color=TEXT_DIM, size_hint_y=None, height=48))
        scroll = ScrollView(do_scroll_x=False, bar_width=5)
        rows = BoxLayout(orientation="vertical", spacing=8, size_hint_y=None)
        rows.bind(minimum_height=rows.setter("height"))
        scroll.add_widget(rows)
        c.add_widget(scroll)
        self.rows = []
        for playlist in web.playlists:
            row = PlaylistChoice(playlist, on_press=lambda r: self.choose(r.playlist))
            if playlist["uri"] == current:
                row.status.text = "Chosen"
                row.status.color = SPOTIFY_GREEN
            self.rows.append(row)
            rows.add_widget(row)
        note = ""
        if not web.signed_in():
            note = "Sign in from the gear on the Spotify screen first (step 2)."
        elif not web.playlists:
            note = "No playlists found yet - try again in a moment."
        self.note = Label(text=note, font_size="16sp", color=SPOTIFY_GREEN, halign="left",
                          valign="middle", size_hint_y=None, height=34 if note else 0)
        self.note.bind(size=self.note.setter("text_size"))
        c.add_widget(self.note)
        bottom = BoxLayout(size_hint_y=None, height=56)
        bottom.add_widget(Widget())
        bottom.add_widget(Pill(text="Close", font_size="17sp", size_hint_x=None, width=150,
                               on_press=lambda b: hub.close_alarm_spotify()))
        c.add_widget(bottom)

    def choose(self, playlist):
        self.hub.choose_alarm_playlist(self.page, playlist, self.backup)


class ConfirmPanel(ModalPanel):
    """Are you sure? A message with Cancel and a button to go ahead."""

    def __init__(self, title, message, confirm_text, on_confirm, on_cancel,
                 danger=False, **kwargs):
        super().__init__(card_size=(600, 250), **kwargs)
        c = self.card
        c.add_widget(left_label(text=title, font_size="24sp", bold=True,
                                color=TEXT, size_hint_y=None, height=40))
        self.message = Label(text=message, font_size="17sp", color=TEXT_DIM,
                             halign="left", valign="top")
        self.message.bind(size=self.message.setter("text_size"))
        c.add_widget(self.message)
        bottom = BoxLayout(size_hint_y=None, height=56, spacing=12)
        bottom.add_widget(Widget())
        bottom.add_widget(Pill(text="Cancel", font_size="17sp", size_hint_x=None, width=150,
                               on_press=lambda b: on_cancel()))
        bottom.add_widget(Pill(text=confirm_text, font_size="17sp", size_hint_x=None,
                               width=170, bg=rgb("#993c1d") if danger else GREEN,
                               color=TEXT, on_press=lambda b: on_confirm()))
        c.add_widget(bottom)


class LookupPanel(ModalPanel):
    """'Looking for this song on Spotify...' while the hub searches."""

    def __init__(self, hub, title, artist, **kwargs):
        super().__init__(card_size=(640, 250), **kwargs)
        c = self.card
        c.add_widget(left_label(text="Finding it on Spotify", font_size="24sp", bold=True,
                                color=TEXT, size_hint_y=None, height=40))
        self.message = Label(text="Looking for \u201c{}\u201d by {}...".format(title, artist),
                             font_size="17sp", color=TEXT_DIM, halign="left", valign="top")
        self.message.bind(size=self.message.setter("text_size"))
        c.add_widget(self.message)
        bottom = BoxLayout(size_hint_y=None, height=56)
        bottom.add_widget(Widget())
        bottom.add_widget(Pill(text="Close", font_size="17sp", size_hint_x=None, width=150,
                               on_press=lambda b: hub.close_lookup()))
        c.add_widget(bottom)


class SettingRow(BoxLayout):
    """One rounded row on the settings page."""

    def __init__(self, look, title, title_width=150, **kwargs):
        super().__init__(size_hint_y=None, height=84, spacing=16, padding=[24, 0, 24, 0],
                         **kwargs)
        with self.canvas.before:
            Color(*look["panel"])
            self._bg = RoundedRectangle(radius=[18])
        self.bind(pos=lambda w, v: setattr(self._bg, "pos", w.pos),
                  size=lambda w, v: setattr(self._bg, "size", w.size))
        self.add_widget(left_label(text=title, font_size="20sp", color=look["text"],
                                   size_hint_x=None, width=title_width))


def setting_note(look, text):
    return left_label(text=text, font_size="15sp", color=look["dim"],
                      size_hint_y=None, height=20)


def row_button(look, text, action, width=150, bg=None, colour=None):
    return Pill(text=text, font_size="18sp", size_hint=(None, None), size=(width, 56),
                pos_hint={"center_y": 0.5}, bg=bg or look["panel2"],
                color=colour or look["text"], on_press=lambda b: action())


class SettingsPage(FullPage):
    """The three dots: alarm volume, brightness, Wi-Fi, Bluetooth, Spotify and the hub,
    in two columns so it all fits on one screen."""

    def __init__(self, hub, look, **kwargs):
        super().__init__(**kwargs)
        self.hub = hub
        self.look = look
        s = hub.settings
        with self.canvas.before:
            Color(*look["bg"])
            self._bg = Rectangle()
        self.bind(pos=lambda w, v: setattr(self._bg, "pos", w.pos),
                  size=lambda w, v: setattr(self._bg, "size", w.size))
        page = BoxLayout(orientation="vertical", padding=[40, 24, 40, 30], spacing=18)
        top = BoxLayout(size_hint_y=None, height=58, spacing=16)
        top.add_widget(BackButton(look, size_hint=(None, None), size=(58, 58),
                                  pos_hint={"center_y": 0.5},
                                  on_press=lambda b: hub.close_settings()))
        top.add_widget(left_label(text="Settings", font_size="28sp", bold=True,
                                  color=look["text"]))
        page.add_widget(top)

        def pair(left, right, height):
            line = BoxLayout(spacing=16, size_hint_y=None, height=height)
            line.add_widget(left)
            line.add_widget(right)
            page.add_widget(line)

        def with_note(row, note):
            cell = BoxLayout(orientation="vertical", spacing=6)
            cell.add_widget(row)
            cell.add_widget(setting_note(look, note))
            return cell

        # Alarm volume | Brightness
        loud = SettingRow(look, "Alarm volume")
        self.volume_slider = ReleaseSlider(min=10, max=100, step=1,
                                           value=s.get("alarm_volume", 75), value_track=True,
                                           value_track_color=look["accent"], cursor_size=(34, 34),
                                           released=lambda v: hub.set_alarm_volume(
                                               int(v), hub.settings["alarm_tone"]))
        self.volume_label = Label(text="{}%".format(int(s.get("alarm_volume", 75))),
                                  font_size="20sp", bold=True, color=look["text"],
                                  size_hint_x=None, width=64)
        self.volume_slider.bind(value=lambda w, v: setattr(self.volume_label, "text",
                                                           "{}%".format(int(v))))
        loud.add_widget(self.volume_slider)
        loud.add_widget(self.volume_label)

        bright = SettingRow(look, "Brightness")
        self.bright_slider = ReleaseSlider(min=20, max=100, step=1,
                                           value=s.get("brightness", 100), value_track=True,
                                           value_track_color=look["accent"], cursor_size=(34, 34),
                                           released=lambda v: hub.set_brightness(v))
        self.bright_label = Label(text="{}%".format(int(s.get("brightness", 100))),
                                  font_size="20sp", bold=True, color=look["text"],
                                  size_hint_x=None, width=64)
        self.bright_slider.bind(value=self._brightness_moved)
        bright.add_widget(self.bright_slider)
        bright.add_widget(self.bright_label)
        pair(with_note(loud, "Plays 3 seconds of the alarm sound when you let go."),
             with_note(bright, "The screen still dims from 22:00 to 07:00."), 110)

        # Wi-Fi | Bluetooth
        wifi = SettingRow(look, "Wi-Fi")
        self.wifi_label = left_label(text="Checking...", font_size="18sp", color=look["dim"],
                                     shorten=True, shorten_from="right")
        wifi.add_widget(self.wifi_label)
        wifi.add_widget(row_button(look, "Change", hub.open_wifi, width=130))
        bt = SettingRow(look, "Bluetooth")
        self.bt_label = left_label(text="Checking...", font_size="18sp", color=look["dim"],
                                   shorten=True, shorten_from="right")
        bt.add_widget(self.bt_label)
        bt.add_widget(row_button(look, "Devices", hub.open_bluetooth, width=130))
        pair(wifi, bt, 84)

        # Spotify | Hub
        account = SettingRow(look, "Spotify")
        self.account_label = left_label(font_size="18sp", color=look["dim"], shorten=True,
                                        shorten_from="right")
        account.add_widget(self.account_label)
        account.add_widget(row_button(look, "Set up", hub.open_setup, width=130))
        power = SettingRow(look, "Hub")
        power.add_widget(Widget())
        power.add_widget(row_button(look, "Close hub", hub.ask_close_hub))
        power.add_widget(row_button(look, "Power off", hub.ask_power_off,
                                    bg=rgb("#4a1b0c"), colour=TEXT))
        pair(account, power, 84)
        page.add_widget(setting_note(look, "Power off shuts the Pi down safely. To turn it "
                                           "back on, unplug the power and plug it in again."))
        page.add_widget(Widget())
        self.add_widget(page)
        self.refresh()

    def _brightness_moved(self, slider, value):
        self.bright_label.text = "{}%".format(int(value))
        self.hub.preview_brightness(value)

    def refresh(self):
        web = self.hub.spotify_web
        self.account_label.text = ("Signed in as " + web.account) if web.account else "Not signed in"

        def work():                                # asking the Pi takes a moment: not on screen time
            wifi = wifi_current()
            names = [d["name"] for d in bt_paired() if d["connected"]]
            Clock.schedule_once(lambda dt: self._show_links(wifi, names))
        threading.Thread(target=work, daemon=True).start()

    def _show_links(self, wifi, names):
        self.wifi_label.text = ("Connected · " + wifi) if wifi else "Not connected"
        self.wifi_label.color = rgb("#5dcaa5") if wifi else self.look["dim"]
        self.bt_label.text = ", ".join(names) if names else "Not connected"


# ============================================================
#  Wi-Fi (NetworkManager, through the nmcli program)
# ============================================================
def _run(command, timeout=20):
    """Runs a program and returns (worked, what it printed, its error text)."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        return done.returncode == 0, done.stdout, done.stderr
    except (OSError, subprocess.SubprocessError) as error:
        return False, "", str(error)


def _terse(line):
    """Splits a line of 'nmcli -t' output at its colons (a backslash-colon is a colon inside a name)."""
    parts, word, escaped = [], "", False
    for ch in line:
        if escaped:
            word += ch
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == ":":
            parts.append(word)
            word = ""
        else:
            word += ch
    parts.append(word)
    return parts


def wifi_networks(rescan=True):
    """Nearby networks, the connected one first, then strongest first."""
    worked, out, _ = _run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device",
                           "wifi", "list", "--rescan", "yes" if rescan else "no"], timeout=30)
    found = {}
    for line in out.splitlines():
        parts = _terse(line)
        if len(parts) < 4 or not parts[1]:
            continue                               # hidden networks have no name
        try:
            signal = int(parts[2])
        except ValueError:
            signal = 0
        security = parts[3].strip()
        net = found.setdefault(parts[1], {"ssid": parts[1], "signal": 0, "secure": False,
                                          "connected": False})
        net["signal"] = max(net["signal"], signal)
        net["secure"] = net["secure"] or (security not in ("", "--"))
        net["connected"] = net["connected"] or parts[0] == "*"
    return sorted(found.values(), key=lambda n: (not n["connected"], -n["signal"]))


def wifi_current():
    worked, out, _ = _run(["nmcli", "-t", "-f", "ACTIVE,SSID", "device", "wifi", "list",
                           "--rescan", "no"])
    for line in out.splitlines():
        parts = _terse(line)
        if len(parts) >= 2 and parts[0] == "yes" and parts[1]:
            return parts[1]
    return ""


def wifi_saved():
    """Names of the Wi-Fi networks the Pi already knows the password for."""
    worked, out, _ = _run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])
    names = set()
    for line in out.splitlines():
        parts = _terse(line)
        if len(parts) >= 2 and parts[1] == "802-11-wireless":
            names.add(parts[0])
    return names


def wifi_connect(ssid, password=None):
    """Joins a network. Returns (worked, message). With no password it uses the saved one."""
    known = ssid in wifi_saved()
    if known and password is None:
        worked, _, error = _run(["nmcli", "connection", "up", "id", ssid], timeout=45)
        if worked:
            return True, "Connected to " + ssid
        return False, "needs password"
    if known:                                      # a new password: start afresh
        _run(["nmcli", "connection", "delete", "id", ssid])
    command = ["nmcli", "device", "wifi", "connect", ssid]
    if password:
        command += ["password", password]
    worked, _, error = _run(command, timeout=45)
    if worked:
        return True, "Connected to " + ssid
    _run(["nmcli", "connection", "delete", "id", ssid])   # don't keep a wrong password
    if "secrets" in error.lower() or "password" in error.lower():
        return False, "That password didn't work. Try again."
    return False, "Couldn't join {}. Move closer to the router and try again.".format(ssid)


class SignalBars(Widget):
    """Three little bars showing how strong a Wi-Fi network is."""

    def __init__(self, strength, colour, **kwargs):
        super().__init__(size_hint=(None, None), size=(22, 18), pos_hint={"center_y": 0.5},
                         **kwargs)
        self.strength, self.colour = strength, colour
        self.bind(pos=self.draw, size=self.draw)

    def draw(self, *args):
        self.canvas.clear()
        lit = 3 if self.strength >= 67 else (2 if self.strength >= 34 else 1)
        with self.canvas:
            for i in range(3):
                h = self.height * (0.4 + 0.3 * i)
                if i < lit:
                    Color(*self.colour)
                else:
                    Color(1, 1, 1, 0.18)
                RoundedRectangle(pos=(self.x + i * 8, self.y), size=(4, h), radius=[1.5])


class Padlock(Widget):
    def __init__(self, colour, **kwargs):
        super().__init__(size_hint=(None, None), size=(18, 20), pos_hint={"center_y": 0.5},
                         **kwargs)
        self.colour = colour
        self.bind(pos=self.draw, size=self.draw)

    def draw(self, *args):
        self.canvas.clear()
        with self.canvas:
            Color(*self.colour)
            Line(rounded_rectangle=(self.x + 1, self.y + 1, 16, 11, 2), width=1.2)
            Line(circle=(self.center_x, self.y + 12, 5, -90, 90), width=1.2)


class ListRow(ButtonBehavior, BoxLayout):
    """A rounded row in a list (a network or a Bluetooth device)."""

    def __init__(self, look, **kwargs):
        super().__init__(size_hint_y=None, height=68, spacing=16, padding=[22, 0, 18, 0],
                         **kwargs)
        self.look = look
        with self.canvas.before:
            self._colour = Color(*look["panel"])
            self._shape = RoundedRectangle(radius=[16])
        self.bind(pos=self._draw, size=self._draw, state=self._draw)

    def _draw(self, *args):
        self._shape.pos, self._shape.size = self.pos, self.size
        r, g, b, a = self.look["panel"]
        k = 1.3 if self.state == "down" else 1.0
        self._colour.rgba = (min(1, r * k), min(1, g * k), min(1, b * k), a)


class ListPage(FullPage):
    """A page with a back button, a title, a status line and a list that scrolls."""

    def __init__(self, hub, look, title, **kwargs):
        super().__init__(**kwargs)
        self.hub, self.look = hub, look
        with self.canvas.before:
            Color(*look["bg"])
            self._bg = Rectangle()
        self.bind(pos=lambda w, v: setattr(self._bg, "pos", w.pos),
                  size=lambda w, v: setattr(self._bg, "size", w.size))
        page = BoxLayout(orientation="vertical", padding=[40, 24, 40, 24], spacing=14)
        self.header = BoxLayout(size_hint_y=None, height=58, spacing=16)
        self.header.add_widget(BackButton(look, size_hint=(None, None), size=(58, 58),
                                       pos_hint={"center_y": 0.5},
                                       on_press=lambda b: self.close()))
        self.header.add_widget(left_label(text=title, font_size="28sp", bold=True,
                                       color=look["text"], size_hint_x=None, width=220))
        self.status = left_label(font_size="17sp", color=look["dim"], shorten=True,
                                 shorten_from="right")
        self.header.add_widget(self.status)
        page.add_widget(self.header)
        scroll = ScrollView(do_scroll_x=False, bar_width=4)
        self.list = BoxLayout(orientation="vertical", spacing=8, size_hint_y=None)
        self.list.bind(minimum_height=self.list.setter("height"))
        scroll.add_widget(self.list)
        page.add_widget(scroll)
        self.add_widget(page)

    def heading(self, text):
        self.list.add_widget(left_label(text=spaced(text), font_size="13sp",
                                        color=self.look["dim"], size_hint_y=None, height=30))

    def close(self):
        self.hub.close_page(self)


class WifiPage(ListPage):
    """Nearby Wi-Fi networks: tap one to join it."""

    def __init__(self, hub, look, **kwargs):
        super().__init__(hub, look, "Wi-Fi", **kwargs)
        self.header.add_widget(row_button(look, "Scan again", self.scan, width=150))
        self.busy = False
        self.scan()

    def scan(self):
        if self.busy:
            return
        self.busy = True
        self.status.text = "Looking for networks..."

        def work():
            networks = wifi_networks(rescan=True)
            Clock.schedule_once(lambda dt: self._show(networks))
        threading.Thread(target=work, daemon=True).start()

    def _show(self, networks):
        self.busy = False
        self.list.clear_widgets()
        self.status.text = "" if networks else "No networks found. Tap Scan again."
        green = rgb("#5dcaa5")
        for net in networks:
            row = ListRow(self.look, on_press=lambda r, n=net: self.choose(n))
            row.add_widget(SignalBars(net["signal"], self.look["text"]))
            row.add_widget(left_label(text=net["ssid"], font_size="20sp",
                                      color=self.look["text"], shorten=True,
                                      shorten_from="right"))
            if net["connected"]:
                row.add_widget(Label(text="Connected", font_size="17sp", color=green,
                                     size_hint_x=None, width=110))
            elif net["secure"]:
                row.add_widget(Padlock(self.look["dim"]))
            self.list.add_widget(row)

    def choose(self, net):
        if net["connected"] or self.busy:
            return
        self.busy = True
        self.status.text = "Joining {}...".format(net["ssid"])

        def work():
            worked, message = wifi_connect(net["ssid"]) if (
                not net["secure"] or net["ssid"] in wifi_saved()) else (False, "needs password")
            Clock.schedule_once(lambda dt: self._joined(net, worked, message))
        threading.Thread(target=work, daemon=True).start()

    def _joined(self, net, worked, message):
        self.busy = False
        if message == "needs password":
            self.status.text = ""
            self.hub.open_page(WifiPasswordPage(self.hub, self.look, net["ssid"], self))
            return
        self.status.text = message
        if worked:
            self.scan()
            self.hub.refresh_settings()


class WifiPasswordPage(FullPage):
    """Type the password for a Wi-Fi network on the hub's own keyboard."""

    def __init__(self, hub, look, ssid, wifi_page, **kwargs):
        super().__init__(**kwargs)
        self.hub, self.look, self.ssid, self.wifi_page = hub, look, ssid, wifi_page
        self.text = ""
        self.visible = False
        self.busy = False
        with self.canvas.before:
            Color(*look["bg"])
            self._bg = Rectangle()
        self.bind(pos=lambda w, v: setattr(self._bg, "pos", w.pos),
                  size=lambda w, v: setattr(self._bg, "size", w.size))
        page = BoxLayout(orientation="vertical", padding=[40, 20, 40, 20], spacing=12)
        top = BoxLayout(size_hint_y=None, height=58, spacing=16)
        top.add_widget(BackButton(look, size_hint=(None, None), size=(58, 58),
                                  pos_hint={"center_y": 0.5},
                                  on_press=lambda b: hub.close_page(self)))
        top.add_widget(left_label(text="Password for " + ssid, font_size="24sp", bold=True,
                                  color=look["text"], shorten=True, shorten_from="right"))
        self.show_button = row_button(look, "Show", self.toggle_show, width=120)
        top.add_widget(self.show_button)
        page.add_widget(top)
        field = BoxLayout(size_hint_y=None, height=64, padding=[22, 0, 22, 0])
        with field.canvas.before:
            Color(*look["panel"])
            shape = RoundedRectangle(radius=[30])
        field.bind(pos=lambda w, v: setattr(shape, "pos", w.pos),
                   size=lambda w, v: setattr(shape, "size", w.size))
        self.field = left_label(font_size="24sp", color=look["text"], markup=True,
                                shorten=True, shorten_from="left")
        field.add_widget(self.field)
        page.add_widget(field)
        self.message = left_label(font_size="17sp", color=look["dim"],
                                  size_hint_y=None, height=26)
        page.add_widget(self.message)
        page.add_widget(OnScreenKeyboard(self.typed, self.delete, self.join,
                                         action_text="Join", symbols=True,
                                         size_hint_y=None, height=330))
        self.add_widget(page)
        self.show_text()

    def show_text(self):
        shown = self.text if self.visible else "•" * len(self.text)
        cursor = "[color=1db954]|[/color]"
        self.field.text = (escape_markup(shown) + cursor) if self.text else \
            cursor + "[color=8a8a90]Type the Wi-Fi password[/color]"

    def typed(self, text):
        self.text += text
        self.message.text = ""
        self.show_text()

    def delete(self):
        self.text = self.text[:-1]
        self.show_text()

    def toggle_show(self):
        self.visible = not self.visible
        self.show_button.text = "Hide" if self.visible else "Show"
        self.show_text()

    def join(self):
        if self.busy or not self.text:
            return
        self.busy = True
        self.message.text = "Joining {}...".format(self.ssid)
        password = self.text

        def work():
            worked, message = wifi_connect(self.ssid, password)
            Clock.schedule_once(lambda dt: self._joined(worked, message))
        threading.Thread(target=work, daemon=True).start()

    def _joined(self, worked, message):
        self.busy = False
        if worked:
            self.hub.close_page(self)
            self.wifi_page.status.text = message
            self.wifi_page.scan()
            self.hub.refresh_settings()
        else:
            self.message.text = message


# ============================================================
#  Bluetooth (BlueZ, through the bluetoothctl program)
# ============================================================
MAC_PATTERN = re.compile(r"([0-9A-F]{2}(?::[0-9A-F]{2}){5})", re.I)


def bt_kind(icon):
    if icon.startswith("phone"):
        return "phone"
    if "headset" in icon or "headphone" in icon:
        return "headphones"
    if icon.startswith("audio"):
        return "speaker"
    return "other"


def bt_info(mac):
    worked, out, _ = _run(["bluetoothctl", "info", mac], timeout=8)
    info = {"mac": mac, "name": mac, "paired": False, "connected": False, "kind": "other"}
    for line in out.splitlines():
        key, _, value = line.strip().partition(": ")
        if key == "Alias" or (key == "Name" and info["name"] == mac):
            info["name"] = value
        elif key == "Paired":
            info["paired"] = value == "yes"
        elif key == "Connected":
            info["connected"] = value == "yes"
        elif key == "Icon":
            info["kind"] = bt_kind(value)
    return info


def bt_list(which=None):
    """Devices bluetoothctl knows about ('Paired' for paired ones only)."""
    command = ["bluetoothctl", "devices"] + ([which] if which else [])
    worked, out, _ = _run(command, timeout=8)
    macs = []
    for line in out.splitlines():
        found = MAC_PATTERN.search(line)
        if line.startswith("Device") and found and found.group(1) not in macs:
            macs.append(found.group(1))
    return macs


def bt_paired():
    return [info for info in (bt_info(mac) for mac in bt_list("Paired")) if info["paired"]]


class BluetoothHelper:
    """Keeps one bluetoothctl running while the Bluetooth page is open. It says yes to
    pairing on the hub's side (there's no PIN to type) and trusts new devices so they
    reconnect by themselves."""

    def __init__(self):
        self.proc = None
        self.buffer = ""
        self.recent = []
        self.lock = threading.Lock()

    def start(self):
        if self.proc is not None and self.proc.poll() is None:
            return True
        try:
            self.proc = subprocess.Popen(["bluetoothctl"], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except OSError:
            self.proc = None
            return False
        threading.Thread(target=self._read, daemon=True).start()
        for command in ("power on", "agent NoInputNoOutput", "default-agent",
                        "system-alias Music Hub", "pairable on"):
            self.send(command)
        return True

    def _read(self):
        fd = self.proc.stdout.fileno()
        while True:
            try:
                chunk = os.read(fd, 1024)
            except OSError:
                break
            if not chunk:
                break
            text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]|\x01|\x02", "", chunk.decode("utf-8", "replace"))
            self.buffer += text
            if "(yes/no)" in self.buffer:          # a pairing or "allow music?" question
                self.send("yes")
                self.buffer = self.buffer.replace("(yes/no)", "")
            *lines, self.buffer = self.buffer.split("\n")
            with self.lock:
                for line in lines:
                    line = line.strip()
                    self.recent.append(line)
                    if "Paired: yes" in line or "Bonded: yes" in line:
                        found = MAC_PATTERN.search(line)
                        if found:
                            self.send("trust " + found.group(1))
                del self.recent[:-200]

    def send(self, command):
        try:
            self.proc.stdin.write((command + "\n").encode())
            self.proc.stdin.flush()
        except (OSError, AttributeError, ValueError):
            pass

    def run(self, command, good, bad, timeout):
        """Sends a command and waits for a line saying it worked (True) or not (False)."""
        with self.lock:
            self.recent = []
        self.send(command)
        end = time_module.time() + timeout
        while time_module.time() < end:
            with self.lock:
                seen = list(self.recent)
            for line in seen:
                if any(word in line for word in bad):
                    return False
                if any(word in line for word in good):
                    return True
            time_module.sleep(0.2)
        return False

    def pair(self, mac):
        if not self.run("pair " + mac, ["Pairing successful", "AlreadyExists"],
                        ["Failed to pair", "not available"], 30):
            return False
        self.send("trust " + mac)
        return self.connect(mac)

    def connect(self, mac):
        return self.run("connect " + mac, ["Connection successful"],
                        ["Failed to connect", "not available"], 25)

    def disconnect(self, mac):
        return self.run("disconnect " + mac, ["Successful disconnected", "Disconnection successful"],
                        ["Failed to disconnect", "not available"], 15)

    def forget(self, mac):
        return self.run("remove " + mac, ["has been removed"], ["not available", "Failed"], 10)

    def scan(self, seconds=12):
        self.send("scan on")
        time_module.sleep(seconds)
        self.send("scan off")

    def visible(self, on):
        if on:
            self.send("discoverable-timeout 120")
        self.send("discoverable " + ("on" if on else "off"))

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.send("discoverable off")
            self.send("scan off")
            self.send("quit")
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


class BluetoothPage(ListPage):
    """Speakers and headphones to play through, and phones that play through the hub."""

    def __init__(self, hub, look, **kwargs):
        super().__init__(hub, look, "Bluetooth", **kwargs)
        self.helper = BluetoothHelper()
        self.busy = False
        self.found = []                            # new devices from the last search
        self.visible_until = None
        self._tick = Clock.schedule_interval(self._countdown, 1)
        self.status.text = "Starting Bluetooth..."

        def work():
            started = self.helper.start()
            Clock.schedule_once(lambda dt: self._started(started))
        threading.Thread(target=work, daemon=True).start()

    def _started(self, started):
        if not started:
            self.status.text = "Bluetooth isn't available on this Pi."
            return
        self.reload("")

    def reload(self, message):
        def work():
            paired = bt_paired()
            Clock.schedule_once(lambda dt: self._show(paired, message))
        threading.Thread(target=work, daemon=True).start()

    def _icon_word(self, kind):
        return {"speaker": "Speaker", "headphones": "Headphones", "phone": "Phone"}.get(kind, "Device")

    def _device_row(self, device, buttons):
        look = self.look
        row = ListRow(look)
        words = BoxLayout(orientation="vertical", padding=[0, 10, 0, 10])
        words.add_widget(left_label(text=device["name"], font_size="20sp", color=look["text"],
                                    shorten=True, shorten_from="right"))
        state = self._icon_word(device["kind"])
        if device.get("connected"):
            state += "  ·  connected" + ("" if device["kind"] == "phone" else ", playing here")
        words.add_widget(left_label(text=state, font_size="15sp",
                                    color=rgb("#5dcaa5") if device.get("connected") else look["dim"]))
        row.add_widget(words)
        for text, action, width in buttons:
            row.add_widget(row_button(look, text, action, width=width))
        return row

    def _show(self, paired, message):
        self.busy = False
        self.status.text = message
        self.list.clear_widgets()
        play_through = [d for d in paired if d["kind"] != "phone"]
        phones = [d for d in paired if d["kind"] == "phone"]
        self.heading("Play through")
        for d in play_through:
            if d["connected"]:
                buttons = [("Disconnect", lambda d=d: self.act("disconnect", d), 150)]
            else:
                buttons = [("Connect", lambda d=d: self.act("connect", d), 130),
                           ("Forget", lambda d=d: self.act("forget", d), 110)]
            self.list.add_widget(self._device_row(d, buttons))
        add = ListRow(self.look, on_press=lambda r: self.search())
        add.add_widget(left_label(text="+   Add a speaker or headphones", font_size="20sp",
                                  color=self.look["text"]))
        self.list.add_widget(add)
        if self.found:
            self.heading("Found nearby")
            for d in self.found:
                self.list.add_widget(self._device_row(
                    d, [("Pair", lambda d=d: self.act("pair", d), 110)]))
        self.heading("Play from your phone")
        for d in phones:
            buttons = [("Forget", lambda d=d: self.act("forget", d), 110)]
            self.list.add_widget(self._device_row(d, buttons))
        phone = ListRow(self.look, on_press=lambda r: self.let_phone_find())
        self.phone_label = left_label(font_size="20sp", color=self.look["text"])
        phone.add_widget(self.phone_label)
        self.list.add_widget(phone)
        self._countdown(0)

    def search(self):
        if self.busy:
            return
        self.busy = True
        self.status.text = "Searching... put the speaker or headphones in pairing mode"
        known = set(bt_list("Paired"))

        def work():
            self.helper.scan(12)
            found = []
            for mac in bt_list():
                if mac in known:
                    continue
                info = bt_info(mac)
                named = info["name"] != mac and info["name"].replace("-", ":") != mac
                if named and info["kind"] in ("speaker", "headphones", "other"):
                    found.append(info)
            self.found = found
            message = "" if found else "Nothing found. Check it's in pairing mode and try again."
            Clock.schedule_once(lambda dt: self.reload(message))
        threading.Thread(target=work, daemon=True).start()

    def act(self, what, device):
        if self.busy:
            return
        self.busy = True
        words = {"connect": "Connecting to", "disconnect": "Disconnecting", "pair": "Pairing with",
                 "forget": "Forgetting"}[what]
        self.status.text = "{} {}...".format(words, device["name"])

        def work():
            worked = getattr(self.helper, what)(device["mac"])
            if what == "pair" and worked:
                self.found = [d for d in self.found if d["mac"] != device["mac"]]
            done = {"connect": "Playing through " + device["name"],
                    "disconnect": "Back to the hub's own speaker",
                    "pair": "Paired. Playing through " + device["name"],
                    "forget": "Forgot " + device["name"]}[what]
            failed = {"connect": "Couldn't connect. Is {} switched on and nearby?",
                      "disconnect": "Couldn't disconnect {}. Try again.",
                      "pair": "Couldn't pair. Put {} in pairing mode and try again.",
                      "forget": "Couldn't forget {}. Try again."}[what].format(device["name"])
            Clock.schedule_once(lambda dt: (self.reload(done if worked else failed),
                                            self.hub.refresh_settings()))
        threading.Thread(target=work, daemon=True).start()

    def let_phone_find(self):
        if self.visible_until is not None:
            return
        self.helper.visible(True)
        self.visible_until = time_module.time() + 120
        self.status.text = "On her phone: Settings, Bluetooth, then tap Music Hub"
        self._countdown(0)

    def _countdown(self, dt):
        label = getattr(self, "phone_label", None)
        if self.visible_until is not None:
            left = int(self.visible_until - time_module.time())
            if left <= 0:
                self.visible_until = None
                self.helper.visible(False)
                self.reload("")                    # show any phone that paired
            elif label is not None:
                label.text = "Music Hub is visible to phones for {}:{:02d}".format(left // 60, left % 60)
                return
        if label is not None:
            label.text = "Let a phone find “Music Hub” (2 minutes)"

    def close(self):
        self._tick.cancel()
        threading.Thread(target=self.helper.stop, daemon=True).start()
        super().close()


class HubRoot(FloatLayout):
    """The whole screen. At night the first tap just brightens it."""
    hub = None

    def on_touch_down(self, touch):
        if self.hub is not None:
            woke = self.hub.wake_from_touch()       # night: brighten first
            shown = self.hub.wake_controls()        # faded controls: bring them back first
            if woke or shown:
                return True
        return super().on_touch_down(touch)


class HubApp(App):
    title = "Music Hub"

    def build(self):
        root = HubRoot()
        self.hub = Hub(root)
        root.hub = self.hub
        return root

    def on_stop(self):
        self.hub.shut_down()


if __name__ == "__main__":
    HubApp().run()
