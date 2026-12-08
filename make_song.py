#!/usr/bin/env python3
"""Generate 'Prompt Rich, Cash Poor' — MIDI + rendered WAV demo.
Original composition: E minor, 112 BPM, 4/4, 60 bars (~2:09).
"""
import math, struct, wave
import numpy as np

SR = 44100
BPM = 112
BEAT = 60.0 / BPM
BAR = 4 * BEAT

# MIDI note numbers
E4, F4, G4, A4, B4, C5, D5, E5, G5 = 64, 65, 67, 69, 71, 72, 74, 76, 79
D4 = 62

# --- melody: per vocal line, list of (midi, dur_beats) summing to 8 beats ---
VERSE_L1 = [(E4,1),(G4,1),(A4,1),(B4,1),(A4,1),(G4,1),(E4,1),(D4,1)]
VERSE_L2 = [(E4,1),(G4,1),(B4,1),(D5,1),(B4,1),(A4,1),(G4,1),(E4,1)]
VERSE_L3 = [(G4,1),(A4,1),(B4,1),(A4,1),(G4,1),(E4,1),(D4,1),(E4,1)]
VERSE_L4 = [(E4,1),(D4,1),(E4,1),(G4,1),(A4,1),(B4,1),(A4,1),(E4,1)]
CHORUS_L1 = [(B4,1),(D5,1),(E5,1),(D5,1),(B4,1),(A4,1),(G4,1),(E4,1)]
CHORUS_L2 = [(B4,1),(D5,1),(E5,1),(G5,1),(E5,1),(D5,1),(B4,1),(A4,1)]
CHORUS_L3 = [(G4,1),(A4,1),(B4,1),(D5,1),(B4,1),(A4,1),(G4,1),(E4,1)]
CHORUS_L4 = [(B4,1),(A4,1),(G4,1),(E4,1),(D4,1),(E4,2)]
BRIDGE_L1 = [(E4,1),(G4,1),(A4,1),(G4,1),(E4,1),(D4,1),(E4,2)]
BRIDGE_L2 = [(G4,1),(A4,1),(B4,1),(A4,1),(G4,1),(E4,1),(D4,1),(E4,1)]
BRIDGE_L3 = [(E4,1),(G4,1),(B4,1),(D5,1),(B4,1),(A4,1),(G4,1),(E4,1)]
BRIDGE_L4 = [(D4,1),(E4,1),(G4,1),(A4,1),(B4,1),(A4,1),(G4,2)]
MOTIF = [(E4,1),(G4,1),(A4,1),(B4,1),(A4,1),(G4,1),(E4,1),(D4,1),
         (E4,1),(G4,1),(B4,1),(D5,1),(B4,1),(A4,1),(G4,1),(E4,1)]

VERSE = [VERSE_L1, VERSE_L2, VERSE_L3, VERSE_L4]
CHORUS = [CHORUS_L1, CHORUS_L2, CHORUS_L3, CHORUS_L4]
BRIDGE = [BRIDGE_L1, BRIDGE_L2, BRIDGE_L3, BRIDGE_L4]

# chords per bar (root midi, quality): root in octave 2
CH = {'Em': (40, 'min'), 'C': (36, 'maj'), 'G': (43, 'maj'), 'D': (38, 'maj'),
      'Am': (45, 'min'), 'F': (41, 'maj'), 'Bm': (47, 'min')}
CHORD_SEQ = {
    'intro': ['Em', 'C', 'G', 'D'],
    'verse': ['Em', 'C', 'G', 'D'] * 2,
    'chorus': ['Am', 'F', 'C', 'G'] * 2,
    'bridge': ['Bm', 'C', 'D', 'Em'] * 2,
    'outro': ['Em', 'C', 'G', 'Em'],
}
# sections: (kind, bars, chord_key, melody_lines or None)
SECTIONS = [
    ('intro', 4, 'intro', None),
    ('verse', 8, 'verse', VERSE),
    ('chorus', 8, 'chorus', CHORUS),
    ('verse', 8, 'verse', VERSE),
    ('interlude', 4, 'intro', None),
    ('chorus', 8, 'chorus', CHORUS),
    ('bridge', 8, 'bridge', BRIDGE),
    ('chorus', 8, 'chorus', CHORUS),
    ('outro', 4, 'outro', None),
]

# ---------- build event lists (times in beats) ----------
melody = []   # (start_beat, dur_beats, midi)
guitar = []   # (start_beat, dur_beats, [midis])
bass = []     # (start_beat, dur_beats, midi)
bar = 0
for kind, nbars, ckey, lines in SECTIONS:
    chords = CHORD_SEQ[ckey]
    for i in range(nbars):
        b0 = bar + i
        root, qual = CH[chords[i]]
        third = root + (3 if qual == 'min' else 4)
        guitar.append((b0, 4, [root + 12, root + 19, root + 24]))  # power chord
        bass.append((b0, 4, root))
    if lines is not None:
        for li, line in enumerate(lines):
            t = bar + li * 2
            for midi, d in line:
                melody.append((t, d, midi))
                t += d
    elif kind in ('intro', 'interlude', 'outro'):
        # motif over 4 bars = 16 quarter notes
        t = bar
        for midi, d in MOTIF:
            melody.append((t, d, midi))
            t += d
        if kind == 'outro':
            # final bar: hold E4 whole bar (replace last motif notes is fine; add hold)
            melody.append((bar + 12, 4, E4))
    bar += nbars
TOTAL_BARS = bar
TOTAL_BEATS = TOTAL_BARS * 4
DUR = TOTAL_BEATS * BEAT

# ---------- MIDI writer (format 1, 480 ticks/beat) ----------
def vlq(n):
    b = [n & 0x7F]
    n >>= 7
    while n:
        b.append(0x80 | (n & 0x7F))
        n >>= 7
    return bytes(reversed(b))

def midi_track(events):
    # events: (tick, type, data bytes) sorted; type 'on'/'off'
    out = bytearray()
    last = 0
    for tick, kind, ch, note, vel in sorted(events, key=lambda e: (e[0], 0 if e[1] == 'off' else 1)):
        out += vlq(tick - last)
        last = tick
        status = (0x90 if kind == 'on' else 0x80) | ch
        out += bytes([status, note, vel])
    out += vlq(0) + b'\xff\x2f\x00'
    return b'MTrk' + struct.pack('>I', len(out)) + bytes(out)

def ev_list(notes, ch):
    evs = []
    for s, d, m in notes:
        t0 = int(round(s * 480))
        t1 = int(round((s + d) * 480))
        evs.append((t0, 'on', ch, m, 90))
        evs.append((t1, 'off', ch, m, 0))
    return evs

def ev_chords(chords_ev, ch):
    evs = []
    for s, d, midis in chords_ev:
        t0 = int(round(s * 480))
        t1 = int(round((s + d) * 480))
        for m in midis:
            evs.append((t0, 'on', ch, m, 70))
            evs.append((t1, 'off', ch, m, 0))
    return evs

# drums: kick 1&3, snare 2&4, hats 8ths, crash at section starts
drums = []
bar = 0
for kind, nbars, ckey, lines in SECTIONS:
    for i in range(nbars):
        b0 = (bar + i) * 4
        drums.append((b0, 0.5, 36))      # kick beat 1
        drums.append((b0 + 2, 0.5, 36))  # kick beat 3
        drums.append((b0 + 1, 0.5, 38))  # snare beat 2
        drums.append((b0 + 3, 0.5, 38))  # snare beat 4
        for h in range(8):
            drums.append((b0 + h * 0.5, 0.25, 42))
    drums.append((bar * 4, 2, 49))  # crash at section start
    bar += nbars

tracks = [midi_track(ev_list(melody, 0)),
          midi_track(ev_chords(guitar, 1)),
          midi_track(ev_list(bass, 2)),
          midi_track(ev_list(drums, 9))]
hdr = b'MThd' + struct.pack('>IHHH', 6, 1, len(tracks), 480)
with open('song.mid', 'wb') as f:
    f.write(hdr + b''.join(tracks))
print('song.mid written, bars:', TOTAL_BARS, 'duration s:', round(DUR, 2))

# ---------- audio render ----------
def freq(midi):
    return 440.0 * 2 ** ((midi - 69) / 12.0)

def saw_note(f, t, dur, vib=5.0, vib_rate=5.5):
    ph = 2 * np.pi * (f * t + (vib / vib_rate) * np.sin(2 * np.pi * vib_rate * t))
    y = np.zeros_like(t)
    for h in range(1, 9):
        y += np.sin(h * ph) / h
    env = np.minimum(1.0, t / 0.01) * np.exp(-1.2 * t / max(dur, 0.05))
    return y * env

def render_notes(notes, wave_fn, gain):
    n = int(DUR * SR) + SR
    out = np.zeros(n)
    for s, d, m in notes:
        t0 = int(s * BEAT * SR)
        ns = int(d * BEAT * SR)
        if ns <= 0:
            continue
        t = np.arange(ns) / SR
        out[t0:t0 + ns] += gain * wave_fn(freq(m), t, d * BEAT)
    return out

def lead_wave(f, t, dur):
    return saw_note(f, t, dur)

def guitar_wave(f, t, dur):
    # detuned pair of saws, quick decay (palm-muted feel)
    y = np.zeros_like(t)
    for det in (0.997, 1.003):
        ph = 2 * np.pi * f * det * t
        s = np.zeros_like(t)
        for h in range(1, 6):
            s += np.sin(h * ph) / (h * h)
        y += s
    env = np.minimum(1.0, t / 0.008) * np.exp(-2.0 * t / max(dur, 0.05))
    return y * env * 0.5

def bass_wave(f, t, dur):
    return (np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * 2 * f * t)) * \
        np.minimum(1.0, t / 0.01) * np.exp(-0.8 * t / max(dur, 0.05))

# drums as audio
def drum_audio():
    n = int(DUR * SR) + SR
    out = np.zeros(n)
    rng = np.random.default_rng(7)
    for s, d, note in drums:
        t0 = int(s * BEAT * SR)
        ns = int(d * BEAT * SR)
        t = np.arange(ns) / SR
        if note == 36:  # kick
            f = 150 - 100 * np.minimum(1, t / 0.08)
            y = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 18)
        elif note == 38:  # snare
            y = (rng.standard_normal(ns) * 0.6 + np.sin(2 * np.pi * 180 * t) * 0.5) * np.exp(-t * 22)
        elif note == 42:  # hat
            y = rng.standard_normal(ns) * np.exp(-t * 90) * 0.5
        else:  # crash
            y = rng.standard_normal(ns) * np.exp(-t * 1.2) * 0.4
        out[t0:t0 + ns] += y
    return out

guitar_notes = [(s, d, m) for s, d, midis in guitar for m in midis]

mix = (render_notes(melody, lead_wave, 0.30)
       + render_notes(guitar_notes, guitar_wave, 0.35)
       + render_notes(bass, bass_wave, 0.45)
       + drum_audio() * 0.5)
peak = np.max(np.abs(mix))
mix = mix / peak * 0.89
pcm = (mix * 32767).astype(np.int16)
with wave.open('demo.wav', 'wb') as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print('demo.wav written, peak was', round(float(peak), 3))
