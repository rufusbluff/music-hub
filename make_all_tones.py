"""Creates all 11 alarm tones for the music hub, using only built-in Python.

Run once:  python3 make_all_tones.py
The tones are saved in the "tones" folder next to this script.
"""
import math
import os
import random
import struct
import wave

RATE = 44100
FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tones")
TAU = 2 * math.pi


# --- Shared helpers ---
def blank(seconds):
    return [0.0] * int(RATE * seconds)


def add(track, samples, start, gain=1.0):
    offset = int(RATE * start)
    for i, s in enumerate(samples):
        if offset + i >= len(track):
            break
        track[offset + i] += s * gain


def pluck(freq, length, volume=0.5, softness=3, ring=0.9994):
    """Plucked string (Karplus-Strong): noise circling a loop, smoothed each pass."""
    period = RATE / freq
    size = int(period)
    frac = period - size
    loop = [random.uniform(-1, 1) for _ in range(size)]
    for _ in range(softness):
        loop = [(loop[i - 1] + loop[i]) / 2 for i in range(size)]
    keep = ring - 0.0000005 * freq
    out, pos, last = [], 0, 0.0
    for _ in range(int(RATE * length)):
        a = loop[pos]
        b = loop[(pos + 1) % size]
        value = keep * ((1 - frac) * a + frac * b + a) / 2
        value = 0.85 * value + 0.15 * last
        last = value
        loop[pos] = value
        out.append(a * volume)
        pos = (pos + 1) % size
    return out


def room(samples, amount=0.22, feedback=0.72):
    """Simple room echo: four blended, softened echoes."""
    delays = (1557, 1617, 1491, 1422)
    wet = [0.0] * len(samples)
    for d in delays:
        buf, idx, smooth = [0.0] * d, 0, 0.0
        for i, x in enumerate(samples):
            y = buf[idx]
            smooth = 0.8 * y + 0.2 * smooth
            buf[idx] = x + feedback * smooth
            idx = (idx + 1) % d
            wet[i] += y / len(delays)
    return [x + amount * w for x, w in zip(samples, wet)]


def fade_ends(samples, start=0.01, end=0.5):
    a, b = int(RATE * start), int(RATE * end)
    for i in range(min(a, len(samples))):
        samples[i] *= i / a
    for i in range(min(b, len(samples))):
        samples[-1 - i] *= i / b
    return samples


def save(name, samples):
    os.makedirs(FOLDER, exist_ok=True)
    peak = max(abs(s) for s in samples) or 1.0
    scale = 0.9 / peak
    with wave.open(os.path.join(FOLDER, name), "w") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(b"".join(
            struct.pack("<h", int(max(-1, min(1, s * scale)) * 32767)) for s in samples))
    print("Made", name)



def note(freq, length, volume=0.5, decay=4.0, harmonics=((1, 1.0),)):
    """A single electronic note that fades away."""
    samples = []
    attack = int(RATE * 0.005)
    for i in range(int(RATE * length)):
        t = i / RATE
        env = math.exp(-decay * t) * min(1.0, i / attack)
        samples.append(volume * env * sum(a * math.sin(TAU * freq * m * t)
                                          for m, a in harmonics))
    return samples


def beep(freq, length, volume=0.45):
    samples = []
    edge = int(RATE * 0.008)
    n = int(RATE * length)
    for i in range(n):
        env = min(1.0, i / edge, (n - i) / edge)
        samples.append(volume * env * math.sin(TAU * freq * i / RATE))
    return samples


BELL = ((1, 1.0), (2.0, 0.35), (3.0, 0.15), (4.2, 0.08))
MARIMBA = ((1, 1.0), (4.0, 0.25), (10.0, 0.05))


# ================= NATURAL =================

def guitar():
    """Fingerpicked acoustic guitar: a C chord then a G chord."""
    random.seed(3)
    track = blank(6.0)
    c_chord = [130.81, 196.00, 261.63, 329.63, 261.63, 196.00]    # C  G  C  E  C  G
    g_chord = [98.00, 196.00, 246.94, 293.66, 246.94, 196.00]     # G  G  B  D  B  G
    t = 0.0
    for chord in (c_chord, g_chord):
        for i, f in enumerate(chord):
            add(track, pluck(f, 6.0 - t, 0.4 if i == 0 else 0.3, softness=1, ring=0.9992), t)
            t += 0.24
    add(track, pluck(130.81, 6.0 - t, 0.35, softness=1), t)       # land back on C
    add(track, pluck(329.63, 6.0 - t, 0.25, softness=1), t + 0.01)
    return fade_ends(room(track, 0.18))


def singing_bowl():
    """A struck singing bowl: uneven overtones that shimmer and ring for a long time."""
    length = 8.0
    base = 196.0
    # (overtone ratio, loudness, fade speed, shimmer speed)
    partials = [(1.0, 1.0, 0.35, 1.2), (2.71, 0.55, 0.6, 2.1),
                (5.15, 0.28, 1.0, 3.3), (8.17, 0.12, 1.6, 4.1)]
    out = []
    for i in range(int(RATE * length)):
        t = i / RATE
        strike = min(1.0, t / 0.004)
        v = 0.0
        for ratio, amp, fade, beat in partials:
            f = base * ratio
            # two very slightly different pitches make the bowl's wobbling shimmer
            v += amp * math.exp(-fade * t) * (math.sin(TAU * f * t) +
                                             math.sin(TAU * (f + beat) * t)) / 2
        out.append(0.5 * strike * v)
    return fade_ends(room(out, 0.25), end=1.0)


def ocean():
    """Gentle waves rolling in and drawing back."""
    random.seed(9)
    length = 9.0
    out, low, lower = [], 0.0, 0.0
    for i in range(int(RATE * length)):
        t = i / RATE
        phase = (t % 4.5) / 4.5                     # one wave every 4.5 seconds
        swell = math.sin(math.pi * phase) ** 2       # rises, peaks, recedes
        swell = 0.15 + 0.85 * swell
        brightness = 0.02 + 0.10 * swell             # brighter hiss as the wave breaks
        noise = random.uniform(-1, 1)
        low += brightness * (noise - low)
        lower += 0.5 * (low - lower)
        out.append(0.9 * swell * lower)
    return fade_ends(out, start=0.3, end=0.3)


# ================= SCI-FI =================

def bridge_alert():
    """A starship-style alert: three rising 'whoop' sweeps, then a pause."""
    track = blank(3.2)
    for n in range(3):
        sweep, phase = [], 0.0
        steps = int(RATE * 0.55)
        for i in range(steps):
            x = i / steps
            f = 420 + 520 * x * x
            phase += TAU * f / RATE
            tone = (math.sin(phase) + 0.33 * math.sin(3 * phase) +
                    0.2 * math.sin(5 * phase)) * (1 + 0.15 * math.sin(TAU * 30 * i / RATE))
            env = min(1.0, x / 0.05, (1 - x) / 0.08)
            sweep.append(0.35 * env * tone)
        add(track, sweep, n * 0.75)
    return room(track, 0.15, 0.55)


def teleporter():
    """A shimmering, rising energy beam with sparkles."""
    random.seed(21)
    length = 4.0
    out, phase, mod_phase = [], 0.0, 0.0
    for i in range(int(RATE * length)):
        t = i / RATE
        x = t / 3.0
        rise = min(1.0, x)
        f = 300 + 900 * rise                          # pitch climbs
        phase += TAU * f / RATE
        mod_phase += TAU * f * 3.5 / RATE             # FM: a second wave bends the first
        index = 2.5 * (1 - rise) + 0.5               # starts buzzy, ends pure
        shimmer = 0.6 + 0.4 * math.sin(TAU * 18 * t)  # fast flutter
        env = min(1.0, t / 0.4) * (1.0 if t < 3.0 else max(0.0, 1 - (t - 3.0) / 0.6))
        out.append(0.3 * env * shimmer * math.sin(phase + index * math.sin(mod_phase)))
    for _ in range(40):                               # sparkles
        start = random.uniform(0.3, 3.2)
        f = random.uniform(2500, 5000)
        ping = [0.12 * math.exp(-30 * j / RATE) * math.sin(TAU * f * j / RATE)
                for j in range(int(RATE * 0.15))]
        offset = int(RATE * start)
        for j, s in enumerate(ping):
            if offset + j < len(out):
                out[offset + j] += s
    return room(out, 0.3, 0.6)


def computer():
    """A ship's computer waking up: quick data blips, then a descending chirp."""
    random.seed(5)
    track = blank(3.0)
    notes = [880, 1046.5, 1174.66, 1318.51, 1567.98, 1760, 2093, 2349.3]
    t = 0.0
    for _ in range(14):
        f = random.choice(notes)
        n = int(RATE * 0.06)
        blip = []
        for i in range(n):
            square = 1.0 if math.sin(TAU * f * i / RATE) >= 0 else -1.0
            soft = 0.6 * square + 0.4 * math.sin(TAU * f * i / RATE)
            env = min(1.0, i / 80, (n - i) / 200)
            blip.append(0.22 * env * soft)
        add(track, blip, t)
        t += 0.085
    chirp, phase = [], 0.0
    steps = int(RATE * 0.5)
    for i in range(steps):
        x = i / steps
        f = 2400 - 1900 * x
        phase += TAU * f / RATE
        chirp.append(0.25 * math.sin(math.pi * x) * math.sin(phase))
    add(track, chirp, t + 0.1)
    return room(track, 0.12, 0.5)


# ================= FIRST FOUR =================

def chime():
    """A soft bell playing four rising notes, then a pause."""
    track = blank(4.0)
    for f, t in ((1046.5, 0.0), (1318.5, 0.35), (1568.0, 0.7), (2093.0, 1.05)):
        add(track, note(f, 2.5, 0.35, 2.2, BELL), t)
    return track


def classic():
    """Four quick beeps and a pause, like a traditional alarm clock."""
    out = []
    for _ in range(4):
        out += beep(1000, 0.09) + blank(0.07)
    return out + blank(0.6)


def marimba():
    """A cheerful five-note tune."""
    track = blank(3.2)
    for f, t in ((783.99, 0.0), (987.77, 0.25), (1174.66, 0.5), (987.77, 0.75), (1318.51, 1.0)):
        add(track, note(f, 1.4, 0.4, 6.0, MARIMBA), t)
    return track


def rise():
    """A pulsing tone that climbs in pitch, then starts again."""
    out = []
    for step in range(8):
        freq = 440 * (2 ** (step / 8))
        out += note(freq, 0.45, 0.4, 3.5, BELL) + blank(0.05)
    return out + blank(0.5)


def harp():
    """A plucked-string harp sweeping up two octaves, then a soft chord."""
    random.seed(11)
    total = 6.0
    track = blank(total)
    c_major = [261.63, 293.66, 329.63, 349.23, 392.00, 440.00, 493.88,
               523.25, 587.33, 659.25, 698.46, 783.99, 880.00, 987.77, 1046.50]
    times = [i * 0.085 for i in range(len(c_major))]
    notes = list(zip(times, c_major))
    end = times[-1] + 0.35
    notes += [(end, 261.63), (end + 0.02, 392.00), (end + 0.04, 523.25), (end + 0.06, 659.25)]
    for start, freq in notes:
        add(track, pluck(freq, total - start, 0.32 if freq < 600 else 0.26), start)
    fade = int(RATE * 0.6)
    for i in range(fade):
        track[-fade + i] *= 1 - i / fade
    return room(track)


TONES = {
    "chime.wav": chime, "classic.wav": classic, "marimba.wav": marimba, "rise.wav": rise,
    "harp.wav": harp, "guitar.wav": guitar, "singing_bowl.wav": singing_bowl,
    "ocean.wav": ocean, "bridge_alert.wav": bridge_alert, "teleporter.wav": teleporter,
    "computer.wav": computer,
}

for name, make in TONES.items():
    save(name, make())
print(len(TONES), "tones saved in", FOLDER)
