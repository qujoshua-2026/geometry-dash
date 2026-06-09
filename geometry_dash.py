#!/usr/bin/env python3
"""Geometry Dash — multiple levels with menu, high scores, and 6 game modes."""

import array
import json
import math
import os
import random
import struct
import sys
import pygame

# ── Procedural Music ─────────────────────────────────────────────────────────

SAMPLE_RATE = 44100
MAX_AMP = 20000


def _wave_sample(phase, waveform):
    """Return a sample in [-1, 1] for the given phase (0-1) and waveform."""
    if waveform == "square":
        return 1.0 if phase < 0.5 else -1.0
    elif waveform == "sawtooth":
        return 2.0 * phase - 1.0
    elif waveform == "triangle":
        if phase < 0.25:
            return 4.0 * phase
        elif phase < 0.75:
            return 2.0 - 4.0 * phase
        else:
            return -4.0 + 4.0 * phase
    elif waveform == "noise":
        # Deterministic noise based on phase quantized to steps
        step = int(phase * 20) % 20
        return ((step * 7 + 3) % 13) / 6.0 - 1.0
    elif waveform == "pulse25":
        return 1.0 if phase < 0.25 else -1.0
    return 0.0


# Note frequency lookup (built once)
_NOTE_FREQS = {}
_NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
for _oct in range(1, 8):
    for _idx, _nm in enumerate(_NOTE_NAMES):
        _midi = (_oct + 1) * 12 + _idx
        _NOTE_FREQS[f"{_nm}{_oct}"] = 440.0 * (2.0 ** ((_midi - 69) / 12.0))


def _render_track(notes, bpm, waveform, volume):
    """Render a single track (melody/bass/arp) to a list of float samples."""
    beat_dur = 60.0 / bpm
    out = []
    for note_name, beats in notes:
        dur = beat_dur * beats
        n = int(SAMPLE_RATE * dur)
        if note_name == "R" or n == 0:
            out.extend([0.0] * n)
        else:
            freq = _NOTE_FREQS.get(note_name, 440.0)
            for i in range(n):
                phase = (i * freq / SAMPLE_RATE) % 1.0
                val = _wave_sample(phase, waveform) * volume
                # Envelope: attack 2%, decay to 70% sustain, release last 10%
                pos = i / n
                if pos < 0.02:
                    val *= pos / 0.02
                elif pos < 0.1:
                    val *= 1.0 - 0.3 * ((pos - 0.02) / 0.08)
                elif pos > 0.9:
                    val *= (1.0 - pos) / 0.1
                else:
                    val *= 0.7
                out.append(val)
    return out


def _render_drum_track(pattern, bpm, beats_total):
    """Render a percussion track. pattern: list of (beat_offset, drum_type) within a bar.
    drum_type: 'kick', 'snare', 'hat'."""
    beat_dur = 60.0 / bpm
    total_samples = int(SAMPLE_RATE * beat_dur * beats_total)
    out = [0.0] * total_samples
    bar_beats = max(b for b, _ in pattern) + 1 if pattern else 4
    # Determine bar length
    bar_len = 4  # 4-beat bars

    for bar_start_beat in range(0, beats_total, bar_len):
        for beat_off, dtype in pattern:
            hit_beat = bar_start_beat + beat_off
            if hit_beat >= beats_total:
                break
            hit_sample = int(hit_beat * beat_dur * SAMPLE_RATE)
            if dtype == "kick":
                dur_s = int(0.08 * SAMPLE_RATE)
                for i in range(min(dur_s, total_samples - hit_sample)):
                    t = i / dur_s
                    freq = 150 * (1.0 - t * 0.7)
                    phase = (i * freq / SAMPLE_RATE) % 1.0
                    val = _wave_sample(phase, "triangle") * 0.35 * (1.0 - t)
                    out[hit_sample + i] += val
            elif dtype == "snare":
                dur_s = int(0.06 * SAMPLE_RATE)
                for i in range(min(dur_s, total_samples - hit_sample)):
                    t = i / dur_s
                    val = _wave_sample((i * 200 / SAMPLE_RATE) % 1.0, "noise") * 0.2 * (1.0 - t)
                    val += _wave_sample((i * 180 / SAMPLE_RATE) % 1.0, "triangle") * 0.1 * (1.0 - t)
                    out[hit_sample + i] += val
            elif dtype == "hat":
                dur_s = int(0.025 * SAMPLE_RATE)
                for i in range(min(dur_s, total_samples - hit_sample)):
                    t = i / dur_s
                    val = _wave_sample((i * 800 / SAMPLE_RATE) % 1.0, "noise") * 0.1 * (1.0 - t * t)
                    out[hit_sample + i] += val
    return out


def _mix_to_sound(tracks, total_samples):
    """Mix multiple float-sample tracks into a pygame Sound."""
    samples = array.array("h")
    for i in range(total_samples):
        val = 0.0
        for t in tracks:
            if i < len(t):
                val += t[i]
        val = max(-1.0, min(1.0, val)) * MAX_AMP
        samples.append(int(val))
    return pygame.mixer.Sound(buffer=samples)


def _count_beats(notes):
    return sum(b for _, b in notes)


def build_full_song(lead_notes, bass_notes, arp_notes, drum_pattern,
                    bpm, lead_wf="square", bass_wf="triangle", arp_wf="pulse25",
                    lead_vol=0.28, bass_vol=0.22, arp_vol=0.12):
    """Build a multi-track chiptune song."""
    beats = max(_count_beats(lead_notes), _count_beats(bass_notes), _count_beats(arp_notes))
    beat_dur = 60.0 / bpm
    total_samples = int(SAMPLE_RATE * beat_dur * beats)

    lead_track = _render_track(lead_notes, bpm, lead_wf, lead_vol)
    bass_track = _render_track(bass_notes, bpm, bass_wf, bass_vol)
    arp_track = _render_track(arp_notes, bpm, arp_wf, arp_vol)
    drum_track = _render_drum_track(drum_pattern, bpm, int(beats))

    return _mix_to_sound([lead_track, bass_track, arp_track, drum_track], total_samples)


def build_sfx_jump():
    """Short rising blip for jump."""
    samples = array.array("h")
    dur = 0.08
    n = int(SAMPLE_RATE * dur)
    for i in range(n):
        t = i / n
        freq = 400 + t * 600
        phase = (i * freq / SAMPLE_RATE) % 1.0
        val = _wave_sample(phase, "square") * 0.2 * MAX_AMP * (1.0 - t)
        samples.append(int(max(-32767, min(32767, val))))
    return pygame.mixer.Sound(buffer=samples)


def build_sfx_death():
    """Descending buzz for death."""
    samples = array.array("h")
    dur = 0.3
    n = int(SAMPLE_RATE * dur)
    for i in range(n):
        t = i / n
        freq = 500 - t * 350
        phase = (i * freq / SAMPLE_RATE) % 1.0
        val = _wave_sample(phase, "sawtooth") * 0.25 * MAX_AMP * (1.0 - t)
        samples.append(int(max(-32767, min(32767, val))))
    return pygame.mixer.Sound(buffer=samples)


# ── Song Definitions (multi-track) ──────────────────────────────────────────

# Standard drum patterns
_DRUMS_4ON = [(0, "kick"), (0.5, "hat"), (1, "snare"), (1.5, "hat"),
              (2, "kick"), (2.5, "hat"), (3, "snare"), (3.5, "hat")]
_DRUMS_DRIVING = [(0, "kick"), (0.5, "kick"), (1, "snare"), (1.5, "hat"),
                  (2, "kick"), (2.5, "hat"), (3, "snare"), (3.5, "kick")]
_DRUMS_FAST = [(0, "kick"), (0.5, "hat"), (1, "snare"), (1.5, "hat"),
               (2, "kick"), (2.5, "kick"), (3, "snare"), (3.5, "hat")]
_DRUMS_DEMON = [(0, "kick"), (0.25, "hat"), (0.5, "kick"), (0.75, "hat"),
                (1, "snare"), (1.25, "hat"), (1.5, "kick"), (1.75, "hat"),
                (2, "kick"), (2.25, "hat"), (2.5, "kick"), (2.75, "hat"),
                (3, "snare"), (3.25, "hat"), (3.5, "kick"), (3.75, "hat")]


def _song_stereo_dash():
    """Level 1: Upbeat C major pop — 130 BPM. Catchy and simple."""
    lead = [
        # Verse (8 bars = 32 beats)
        ("E5", 0.5), ("E5", 0.5), ("R", 0.5), ("E5", 0.5), ("R", 0.5), ("C5", 0.5), ("E5", 1),
        ("G5", 2), ("R", 1), ("G4", 1),
        ("C5", 1.5), ("R", 0.5), ("G4", 1), ("R", 1),
        ("E4", 1.5), ("R", 0.5), ("A4", 1), ("B4", 1),
        ("A#4", 0.5), ("A4", 1.5), ("G4", 0.5), ("E5", 0.5), ("G5", 0.5), ("A5", 1),
        ("F5", 0.5), ("G5", 0.5), ("R", 0.5), ("E5", 0.5), ("C5", 0.5), ("D5", 0.5), ("B4", 1),
        # Chorus
        ("C5", 1), ("R", 0.5), ("G4", 0.5), ("E4", 2),
        ("A4", 1), ("B4", 0.5), ("A4", 0.5), ("G4", 2),
    ]
    bass = [
        ("C3", 1), ("C3", 1), ("G3", 1), ("G3", 1),
        ("C3", 1), ("C3", 1), ("G3", 1), ("G3", 1),
        ("A2", 1), ("A2", 1), ("E3", 1), ("E3", 1),
        ("A2", 1), ("A2", 1), ("E3", 1), ("E3", 1),
        ("F2", 1), ("F2", 1), ("C3", 1), ("C3", 1),
        ("F2", 1), ("F2", 1), ("G2", 1), ("G2", 1),
        ("C3", 1), ("C3", 1), ("G3", 1), ("G3", 1),
        ("F2", 1), ("G2", 1), ("C3", 1), ("G2", 1),
    ]
    arp = [
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("C4", 0.5), ("A3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("C4", 0.5), ("A3", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("C4", 0.5), ("A3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("G3", 0.5), ("B3", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_4ON, 130, "square", "triangle", "pulse25")


def _song_easy_rider():
    """Level 2: Laid-back G major groove — 128 BPM."""
    lead = [
        ("D5", 1), ("B4", 0.5), ("G4", 0.5), ("A4", 1), ("B4", 1),
        ("D5", 1), ("E5", 0.5), ("D5", 0.5), ("B4", 1), ("A4", 1),
        ("G4", 1), ("A4", 0.5), ("B4", 0.5), ("D5", 1), ("B4", 1),
        ("A4", 1.5), ("G4", 0.5), ("F#4", 1), ("G4", 1),
        ("B4", 1), ("D5", 0.5), ("B4", 0.5), ("A4", 1), ("G4", 1),
        ("E4", 1), ("G4", 0.5), ("A4", 0.5), ("B4", 1), ("D5", 1),
        ("E5", 1), ("D5", 0.5), ("B4", 0.5), ("A4", 1), ("G4", 1),
        ("G4", 2), ("R", 2),
    ]
    bass = [
        ("G2", 1), ("G2", 1), ("D3", 1), ("D3", 1),
        ("G2", 1), ("G2", 1), ("D3", 1), ("D3", 1),
        ("E2", 1), ("E2", 1), ("B2", 1), ("B2", 1),
        ("C3", 1), ("C3", 1), ("D3", 1), ("D3", 1),
        ("G2", 1), ("G2", 1), ("D3", 1), ("D3", 1),
        ("E2", 1), ("E2", 1), ("B2", 1), ("B2", 1),
        ("C3", 1), ("C3", 1), ("D3", 1), ("D3", 1),
        ("G2", 2), ("D3", 1), ("G2", 1),
    ]
    arp = [
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("C3", 0.5), ("E3", 0.5), ("G3", 0.5), ("E3", 0.5),
        ("D3", 0.5), ("F#3", 0.5), ("A3", 0.5), ("F#3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("C3", 0.5), ("E3", 0.5), ("G3", 0.5), ("E3", 0.5),
        ("D3", 0.5), ("F#3", 0.5), ("A3", 0.5), ("F#3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_4ON, 128, "triangle", "triangle", "pulse25")


def _song_fingerdash():
    """Level 3: Energetic E minor — 145 BPM."""
    lead = [
        ("E5", 0.5), ("R", 0.5), ("E5", 0.5), ("R", 0.5), ("G5", 1), ("F#5", 0.5), ("E5", 0.5),
        ("D5", 0.5), ("E5", 0.5), ("G5", 1), ("A5", 1), ("G5", 1),
        ("F#5", 0.5), ("E5", 0.5), ("D5", 0.5), ("E5", 0.5), ("B4", 1), ("D5", 1),
        ("E5", 2), ("R", 1), ("D5", 1),
        ("E5", 0.5), ("G5", 0.5), ("A5", 1), ("B5", 1), ("A5", 0.5), ("G5", 0.5),
        ("F#5", 0.5), ("E5", 0.5), ("D5", 0.5), ("C5", 0.5), ("B4", 1), ("D5", 1),
        ("E5", 1), ("G5", 0.5), ("E5", 0.5), ("D5", 1), ("B4", 1),
        ("E5", 2), ("R", 2),
    ]
    bass = [
        ("E2", 1), ("E2", 1), ("B2", 1), ("B2", 1),
        ("C3", 1), ("C3", 1), ("D3", 1), ("D3", 1),
        ("E2", 1), ("E2", 1), ("B2", 1), ("B2", 1),
        ("A2", 1), ("A2", 1), ("B2", 1), ("B2", 1),
        ("E2", 1), ("E2", 1), ("G2", 1), ("G2", 1),
        ("A2", 1), ("A2", 1), ("B2", 1), ("B2", 1),
        ("C3", 1), ("C3", 1), ("D3", 1), ("D3", 1),
        ("E2", 1), ("E2", 1), ("E2", 1), ("E2", 1),
    ]
    arp = [
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("C3", 0.5), ("E3", 0.5), ("G3", 0.5), ("E3", 0.5),
        ("D3", 0.5), ("F#3", 0.5), ("A3", 0.5), ("F#3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("D4", 0.5), ("F#4", 0.5), ("A4", 0.5), ("F#4", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_DRIVING, 145, "sawtooth", "triangle", "pulse25")


def _song_gravity_flip():
    """Level 4: Mysterious A minor — 142 BPM."""
    lead = [
        ("A4", 1), ("R", 0.5), ("C5", 0.5), ("E5", 1), ("D5", 1),
        ("C5", 0.5), ("B4", 0.5), ("A4", 1), ("G4", 0.5), ("A4", 0.5), ("B4", 1),
        ("C5", 1), ("E5", 0.5), ("D5", 0.5), ("C5", 0.5), ("B4", 0.5), ("A4", 1),
        ("G4", 1), ("A4", 1), ("R", 2),
        ("E5", 0.5), ("F5", 0.5), ("E5", 0.5), ("D5", 0.5), ("C5", 1), ("B4", 1),
        ("A4", 0.5), ("G4", 0.5), ("F4", 0.5), ("G4", 0.5), ("A4", 1), ("C5", 1),
        ("B4", 0.5), ("A4", 0.5), ("G4", 0.5), ("F4", 0.5), ("E4", 2),
        ("A4", 2), ("R", 2),
    ]
    bass = [
        ("A2", 1), ("A2", 1), ("E3", 1), ("E3", 1),
        ("F2", 1), ("F2", 1), ("G2", 1), ("G2", 1),
        ("A2", 1), ("A2", 1), ("E3", 1), ("E3", 1),
        ("D3", 1), ("D3", 1), ("E3", 1), ("E3", 1),
        ("A2", 1), ("A2", 1), ("G2", 1), ("G2", 1),
        ("F2", 1), ("F2", 1), ("E2", 1), ("E2", 1),
        ("D2", 1), ("D2", 1), ("E2", 1), ("E2", 1),
        ("A2", 2), ("E2", 1), ("A2", 1),
    ]
    arp = [
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("C4", 0.5), ("A3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("F3", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("C4", 0.5), ("A3", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("F3", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_DRIVING, 142,
                           "sawtooth", "triangle", "pulse25")


def _song_neon_rush():
    """Level 5: Driving D minor — 150 BPM."""
    lead = [
        ("D5", 0.5), ("F5", 0.5), ("A5", 1), ("G5", 0.5), ("F5", 0.5), ("E5", 1),
        ("D5", 0.5), ("E5", 0.5), ("F5", 1), ("A5", 1), ("G5", 1),
        ("F5", 0.5), ("E5", 0.5), ("D5", 1), ("C5", 0.5), ("D5", 0.5), ("E5", 1),
        ("F5", 1), ("E5", 0.5), ("D5", 0.5), ("C5", 2),
        ("D5", 0.5), ("R", 0.5), ("D5", 0.5), ("F5", 0.5), ("G5", 1), ("A5", 1),
        ("G5", 0.5), ("F5", 0.5), ("E5", 0.5), ("D5", 0.5), ("C5", 1), ("D5", 1),
        ("A5", 1), ("G5", 0.5), ("F5", 0.5), ("E5", 1), ("D5", 1),
        ("D5", 2), ("R", 2),
    ]
    bass = [
        ("D2", 1), ("D2", 1), ("A2", 1), ("A2", 1),
        ("B2", 1), ("B2", 1), ("F2", 1), ("F2", 1),
        ("G2", 1), ("G2", 1), ("A2", 1), ("A2", 1),
        ("B2", 1), ("B2", 1), ("C3", 1), ("C3", 1),
        ("D2", 1), ("D2", 1), ("A2", 1), ("A2", 1),
        ("B2", 1), ("B2", 1), ("G2", 1), ("G2", 1),
        ("F2", 1), ("F2", 1), ("A2", 1), ("A2", 1),
        ("D2", 2), ("A2", 1), ("D2", 1),
    ]
    arp = [
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("F3", 0.5),
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("F3", 0.5),
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("F3", 0.5),
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("F3", 0.5),
        ("B2", 0.5), ("D3", 0.5), ("F3", 0.5), ("D3", 0.5),
        ("C3", 0.5), ("E3", 0.5), ("G3", 0.5), ("E3", 0.5),
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("F3", 0.5),
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("F3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F4", 0.5), ("D4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("F3", 0.5),
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("F3", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("A3", 0.5), ("C4", 0.5),
        ("D3", 0.5), ("F3", 0.5), ("A3", 0.5), ("D3", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_DRIVING, 150,
                           "sawtooth", "triangle", "pulse25")


def _song_neon_voltage():
    """Level 6: Intense E minor shred — 160 BPM."""
    lead = [
        ("E5", 0.5), ("F#5", 0.5), ("G5", 0.5), ("A5", 0.5), ("B5", 1), ("A5", 0.5), ("G5", 0.5),
        ("F#5", 0.5), ("E5", 0.5), ("D5", 0.5), ("E5", 0.5), ("F#5", 1), ("E5", 1),
        ("G5", 0.5), ("A5", 0.5), ("B5", 1), ("A5", 0.5), ("G5", 0.5), ("F#5", 1),
        ("E5", 1), ("D5", 0.5), ("E5", 0.5), ("F#5", 2),
        ("B5", 0.5), ("A5", 0.5), ("G5", 0.5), ("F#5", 0.5), ("E5", 1), ("D5", 1),
        ("E5", 0.5), ("G5", 0.5), ("F#5", 0.5), ("E5", 0.5), ("D5", 1), ("B4", 1),
        ("E5", 1), ("D5", 0.5), ("B4", 0.5), ("A4", 1), ("B4", 1),
        ("E5", 2), ("R", 2),
    ]
    bass = [
        ("E2", 1), ("E2", 1), ("B2", 1), ("B2", 1),
        ("A2", 1), ("A2", 1), ("B2", 1), ("B2", 1),
        ("E2", 1), ("E2", 1), ("C3", 1), ("C3", 1),
        ("D3", 1), ("D3", 1), ("B2", 1), ("B2", 1),
        ("E2", 1), ("E2", 1), ("G2", 1), ("G2", 1),
        ("A2", 1), ("A2", 1), ("B2", 1), ("B2", 1),
        ("C3", 1), ("C3", 1), ("D3", 1), ("D3", 1),
        ("E2", 1), ("E2", 1), ("E2", 1), ("E2", 1),
    ]
    arp = [
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("D4", 0.5), ("F#4", 0.5), ("A4", 0.5), ("F#4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("D4", 0.5), ("F#4", 0.5), ("A4", 0.5), ("F#4", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_FAST, 160,
                           "sawtooth", "triangle", "pulse25")


def _song_wavebreaker():
    """Level 7: Aggressive A minor — 165 BPM."""
    lead = [
        ("A4", 0.5), ("R", 0.5), ("A4", 0.5), ("C5", 0.5), ("E5", 1), ("D5", 0.5), ("C5", 0.5),
        ("B4", 0.5), ("C5", 0.5), ("D5", 1), ("E5", 1), ("C5", 1),
        ("A4", 0.5), ("B4", 0.5), ("C5", 0.5), ("D5", 0.5), ("E5", 1), ("G5", 1),
        ("F5", 0.5), ("E5", 0.5), ("D5", 0.5), ("C5", 0.5), ("B4", 2),
        ("E5", 0.5), ("R", 0.5), ("E5", 0.5), ("D5", 0.5), ("C5", 1), ("B4", 1),
        ("A4", 0.5), ("B4", 0.5), ("C5", 1), ("D5", 1), ("E5", 1),
        ("C5", 0.5), ("B4", 0.5), ("A4", 1), ("G4", 0.5), ("A4", 0.5), ("B4", 1),
        ("A4", 2), ("R", 2),
    ]
    bass = [
        ("A2", 1), ("A2", 1), ("E3", 1), ("E3", 1),
        ("F2", 1), ("F2", 1), ("G2", 1), ("G2", 1),
        ("A2", 1), ("A2", 1), ("C3", 1), ("C3", 1),
        ("D3", 1), ("D3", 1), ("E3", 1), ("E3", 1),
        ("A2", 1), ("A2", 1), ("G2", 1), ("G2", 1),
        ("F2", 1), ("F2", 1), ("E2", 1), ("E2", 1),
        ("F2", 1), ("F2", 1), ("G2", 1), ("G2", 1),
        ("A2", 2), ("E2", 1), ("A2", 1),
    ]
    arp = [
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("C4", 0.5), ("A3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("D4", 0.5), ("F4", 0.5), ("A4", 0.5), ("F4", 0.5),
        ("E4", 0.5), ("G#4", 0.5), ("B4", 0.5), ("G#4", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("C4", 0.5), ("A3", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("C4", 0.5), ("A3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("A3", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_FAST, 165,
                           "square", "triangle", "pulse25")


def _song_cosmic_storm():
    """Level 8: Frantic F# minor — 170 BPM."""
    lead = [
        ("F#5", 0.5), ("G#5", 0.5), ("A5", 0.5), ("B5", 0.5),
        ("C#6", 1), ("B5", 0.5), ("A5", 0.5),
        ("G#5", 0.5), ("F#5", 0.5), ("E5", 0.5), ("F#5", 0.5), ("G#5", 1), ("F#5", 1),
        ("A5", 0.5), ("B5", 0.5), ("C#6", 1), ("B5", 0.5), ("A5", 0.5), ("G#5", 1),
        ("F#5", 1), ("E5", 0.5), ("D5", 0.5), ("C#5", 2),
        ("F#5", 0.5), ("R", 0.5), ("F#5", 0.5), ("A5", 0.5), ("B5", 1), ("C#6", 1),
        ("B5", 0.5), ("A5", 0.5), ("G#5", 0.5), ("F#5", 0.5), ("E5", 1), ("F#5", 1),
        ("A5", 0.5), ("G#5", 0.5), ("F#5", 1), ("E5", 0.5), ("D5", 0.5), ("C#5", 1),
        ("F#5", 2), ("R", 2),
    ]
    bass = [
        ("F#2", 1), ("F#2", 1), ("C#3", 1), ("C#3", 1),
        ("D3", 1), ("D3", 1), ("E3", 1), ("E3", 1),
        ("F#2", 1), ("F#2", 1), ("A2", 1), ("A2", 1),
        ("B2", 1), ("B2", 1), ("C#3", 1), ("C#3", 1),
        ("F#2", 1), ("F#2", 1), ("E2", 1), ("E2", 1),
        ("D2", 1), ("D2", 1), ("C#2", 1), ("C#2", 1),
        ("D2", 1), ("D2", 1), ("E2", 1), ("E2", 1),
        ("F#2", 2), ("C#2", 1), ("F#2", 1),
    ]
    arp = [
        ("F#3", 0.5), ("A3", 0.5), ("C#4", 0.5), ("A3", 0.5),
        ("F#3", 0.5), ("A3", 0.5), ("C#4", 0.5), ("A3", 0.5),
        ("D3", 0.5), ("F#3", 0.5), ("A3", 0.5), ("F#3", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("F#3", 0.5), ("A3", 0.5), ("C#4", 0.5), ("A3", 0.5),
        ("A3", 0.5), ("C#4", 0.5), ("E4", 0.5), ("C#4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("C#4", 0.5), ("E#4", 0.5), ("G#4", 0.5), ("E#4", 0.5),
        ("F#3", 0.5), ("A3", 0.5), ("C#4", 0.5), ("A3", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("D3", 0.5), ("F#3", 0.5), ("A3", 0.5), ("F#3", 0.5),
        ("C#3", 0.5), ("E#3", 0.5), ("G#3", 0.5), ("E#3", 0.5),
        ("D3", 0.5), ("F#3", 0.5), ("A3", 0.5), ("F#3", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("F#3", 0.5), ("A3", 0.5), ("C#4", 0.5), ("A3", 0.5),
        ("F#3", 0.5), ("A3", 0.5), ("C#4", 0.5), ("F#3", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_FAST, 170,
                           "square", "sawtooth", "pulse25")


def _song_mode_madness():
    """Level 9: Chaotic B minor — 175 BPM."""
    lead = [
        ("B4", 0.5), ("D5", 0.5), ("F#5", 0.5), ("A5", 0.5),
        ("B5", 1), ("A5", 0.5), ("F#5", 0.5),
        ("G5", 0.5), ("F#5", 0.5), ("E5", 0.5), ("D5", 0.5), ("C#5", 1), ("D5", 1),
        ("F#5", 0.5), ("G5", 0.5), ("A5", 1), ("B5", 1), ("A5", 0.5), ("G5", 0.5),
        ("F#5", 0.5), ("E5", 0.5), ("D5", 0.5), ("C#5", 0.5), ("B4", 2),
        ("D5", 0.5), ("F#5", 0.5), ("A5", 0.5), ("B5", 0.5), ("A5", 1), ("G5", 1),
        ("F#5", 0.5), ("E5", 0.5), ("D5", 0.5), ("E5", 0.5), ("F#5", 1), ("A5", 1),
        ("G5", 0.5), ("F#5", 0.5), ("E5", 0.5), ("D5", 0.5), ("C#5", 1), ("B4", 1),
        ("B4", 2), ("R", 2),
    ]
    bass = [
        ("B1", 1), ("B1", 1), ("F#2", 1), ("F#2", 1),
        ("G2", 1), ("G2", 1), ("A2", 1), ("A2", 1),
        ("B1", 1), ("B1", 1), ("D2", 1), ("D2", 1),
        ("E2", 1), ("E2", 1), ("F#2", 1), ("F#2", 1),
        ("B1", 1), ("B1", 1), ("A2", 1), ("A2", 1),
        ("G2", 1), ("G2", 1), ("F#2", 1), ("F#2", 1),
        ("E2", 1), ("E2", 1), ("F#2", 1), ("F#2", 1),
        ("B1", 2), ("F#2", 1), ("B1", 1),
    ]
    arp = [
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("A3", 0.5), ("C#4", 0.5), ("E4", 0.5), ("C#4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("D4", 0.5), ("F#4", 0.5), ("A4", 0.5), ("F#4", 0.5),
        ("E4", 0.5), ("G4", 0.5), ("B4", 0.5), ("G4", 0.5),
        ("F#4", 0.5), ("A#4", 0.5), ("C#5", 0.5), ("A#4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("A3", 0.5), ("C#4", 0.5), ("E4", 0.5), ("C#4", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("F#3", 0.5), ("A#3", 0.5), ("C#4", 0.5), ("A#3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("F#3", 0.5), ("A#3", 0.5), ("C#4", 0.5), ("A#3", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("B3", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_FAST, 175,
                           "square", "sawtooth", "pulse25")


def _song_inferno():
    """Level 10: Relentless E minor thrash — 180 BPM."""
    lead = [
        ("E5", 0.5), ("G5", 0.5), ("B5", 0.5), ("E6", 0.5),
        ("D6", 0.5), ("B5", 0.5), ("G5", 0.5), ("F#5", 0.5),
        ("E5", 0.5), ("F#5", 0.5), ("G5", 0.5), ("A5", 0.5), ("B5", 1), ("A5", 1),
        ("G5", 0.5), ("A5", 0.5), ("B5", 1), ("D6", 1), ("B5", 0.5), ("A5", 0.5),
        ("G5", 0.5), ("F#5", 0.5), ("E5", 0.5), ("D5", 0.5), ("C5", 2),
        ("E5", 0.5), ("R", 0.5), ("G5", 0.5), ("B5", 0.5), ("D6", 1), ("C6", 1),
        ("B5", 0.5), ("A5", 0.5), ("G5", 0.5), ("F#5", 0.5), ("E5", 1), ("G5", 1),
        ("A5", 0.5), ("G5", 0.5), ("F#5", 0.5), ("E5", 0.5), ("D5", 1), ("E5", 1),
        ("E5", 2), ("R", 2),
    ]
    bass = [
        ("E2", 0.5), ("E2", 0.5), ("E2", 0.5), ("E2", 0.5),
        ("B2", 0.5), ("B2", 0.5), ("B2", 0.5), ("B2", 0.5),
        ("C3", 0.5), ("C3", 0.5), ("C3", 0.5), ("C3", 0.5),
        ("D3", 0.5), ("D3", 0.5), ("D3", 0.5), ("D3", 0.5),
        ("E2", 0.5), ("E2", 0.5), ("E2", 0.5), ("E2", 0.5),
        ("G2", 0.5), ("G2", 0.5), ("A2", 0.5), ("A2", 0.5),
        ("B2", 0.5), ("B2", 0.5), ("B2", 0.5), ("B2", 0.5),
        ("C3", 0.5), ("C3", 0.5), ("C3", 0.5), ("C3", 0.5),
        ("E2", 0.5), ("E2", 0.5), ("G2", 0.5), ("G2", 0.5),
        ("A2", 0.5), ("A2", 0.5), ("B2", 0.5), ("B2", 0.5),
        ("C3", 0.5), ("C3", 0.5), ("D3", 0.5), ("D3", 0.5),
        ("E2", 0.5), ("E2", 0.5), ("E2", 0.5), ("E2", 0.5),
    ]
    arp = [
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("C3", 0.5), ("E3", 0.5), ("G3", 0.5), ("E3", 0.5),
        ("D3", 0.5), ("F#3", 0.5), ("A3", 0.5), ("F#3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("G3", 0.5), ("B3", 0.5), ("D4", 0.5), ("B3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("B3", 0.5), ("D4", 0.5), ("F#4", 0.5), ("D4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G4", 0.5), ("E4", 0.5),
        ("D4", 0.5), ("F#4", 0.5), ("A4", 0.5), ("F#4", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("G3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("B3", 0.5), ("D4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("D4", 0.5), ("F#4", 0.5),
        ("E3", 0.5), ("G3", 0.5), ("B3", 0.5), ("E3", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_DEMON, 180,
                           "square", "sawtooth", "pulse25")


def _song_demon_flight():
    """Level 11: Chromatic demon nightmare — 190 BPM."""
    lead = [
        # Chromatic ascent + descent
        ("E5", 0.5), ("F5", 0.5), ("F#5", 0.5), ("G5", 0.5),
        ("G#5", 0.5), ("A5", 0.5), ("A#5", 0.5), ("B5", 0.5),
        ("C6", 1), ("B5", 0.5), ("A#5", 0.5), ("A5", 0.5), ("G#5", 0.5), ("G5", 1),
        ("F#5", 0.5), ("F5", 0.5), ("E5", 0.5), ("D#5", 0.5),
        ("D5", 0.5), ("C#5", 0.5), ("C5", 0.5), ("B4", 0.5),
        # Intense melody
        ("E5", 0.5), ("G#5", 0.5), ("B5", 1), ("A5", 0.5), ("G#5", 0.5),
        ("E5", 0.5), ("F5", 0.5), ("G#5", 1), ("A5", 1), ("G#5", 0.5), ("E5", 0.5),
        ("D5", 0.5), ("E5", 0.5), ("G#5", 0.5), ("B5", 0.5), ("A5", 1), ("G#5", 1),
        ("E5", 0.5), ("F5", 0.5), ("G#5", 0.5), ("A5", 0.5), ("B5", 1), ("E5", 1),
        ("E5", 2), ("R", 2),
    ]
    bass = [
        ("E2", 0.5), ("E2", 0.5), ("E2", 0.5), ("E2", 0.5),
        ("E2", 0.5), ("E2", 0.5), ("E2", 0.5), ("E2", 0.5),
        ("A2", 0.5), ("A2", 0.5), ("A2", 0.5), ("A2", 0.5),
        ("B2", 0.5), ("B2", 0.5), ("B2", 0.5), ("B2", 0.5),
        ("C3", 0.5), ("C3", 0.5), ("B2", 0.5), ("B2", 0.5),
        ("A2", 0.5), ("A2", 0.5), ("G#2", 0.5), ("G#2", 0.5),
        ("E2", 0.5), ("E2", 0.5), ("F2", 0.5), ("F2", 0.5),
        ("G#2", 0.5), ("G#2", 0.5), ("A2", 0.5), ("A2", 0.5),
        ("E2", 0.5), ("E2", 0.5), ("G#2", 0.5), ("G#2", 0.5),
        ("A2", 0.5), ("A2", 0.5), ("B2", 0.5), ("B2", 0.5),
        ("E2", 0.5), ("E2", 0.5), ("F2", 0.5), ("F2", 0.5),
        ("G#2", 0.5), ("G#2", 0.5), ("A2", 0.5), ("A2", 0.5),
        ("B2", 0.5), ("B2", 0.5), ("E2", 0.5), ("E2", 0.5),
        ("E2", 1), ("E2", 1), ("E2", 1), ("E2", 1),
    ]
    arp = [
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("B3", 0.5), ("D#4", 0.5), ("F#4", 0.5), ("D#4", 0.5),
        ("C4", 0.5), ("E4", 0.5), ("G#4", 0.5), ("E4", 0.5),
        ("B3", 0.5), ("D#4", 0.5), ("G#3", 0.5), ("B3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("G#3", 0.5), ("B3", 0.5), ("E4", 0.5), ("B3", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("G#3", 0.5), ("B3", 0.5), ("E4", 0.5), ("B3", 0.5),
        ("A3", 0.5), ("C4", 0.5), ("E4", 0.5), ("C4", 0.5),
        ("B3", 0.5), ("D#4", 0.5), ("F#4", 0.5), ("D#4", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("G#3", 0.5),
        ("F3", 0.5), ("A3", 0.5), ("G#3", 0.5), ("B3", 0.5),
        ("B3", 0.5), ("E4", 0.5), ("G#3", 0.5), ("B3", 0.5),
        ("E3", 0.5), ("G#3", 0.5), ("B3", 0.5), ("E3", 0.5),
    ]
    return build_full_song(lead, bass, arp, _DRUMS_DEMON, 190,
                           "square", "sawtooth", "pulse25")


SONG_BUILDERS = [
    _song_stereo_dash, _song_easy_rider, _song_fingerdash,
    _song_gravity_flip, _song_neon_rush, _song_neon_voltage,
    _song_wavebreaker, _song_cosmic_storm, _song_mode_madness,
    _song_inferno, _song_demon_flight,
]


# ── Constants ────────────────────────────────────────────────────────────────

SCREEN_WIDTH = 900
SCREEN_HEIGHT = 500
FPS = 60
TILE = 40
GROUND_Y = SCREEN_HEIGHT - 80
PLAYER_SIZE = 36
PLAYER_X = 120

# Colors
BG_COLOR = (10, 0, 30)
GROUND_COLOR = (80, 0, 160)
GROUND_LINE = (120, 40, 200)
PLAYER_CUBE = (0, 255, 130)
PLAYER_CUBE_OUT = (0, 180, 90)
PLAYER_SHIP = (0, 220, 255)
PLAYER_SHIP_OUT = (0, 160, 200)
PLAYER_WAVE = (255, 220, 0)
PLAYER_WAVE_OUT = (200, 170, 0)
PLAYER_BALL = (255, 100, 50)
PLAYER_BALL_OUT = (200, 70, 30)
PLAYER_UFO = (180, 50, 255)
PLAYER_UFO_OUT = (130, 30, 200)
PLAYER_SPIDER = (200, 200, 200)
PLAYER_SPIDER_OUT = (150, 150, 150)
SPIKE_COL = (255, 50, 80)
SPIKE_OUT = (200, 30, 60)
SPIKE_INNER = (255, 100, 120)
BLOCK_COL = (0, 120, 255)
BLOCK_OUT = (0, 80, 200)
BLOCK_IN = (0, 100, 220)
BLOCK_GRAD = (0, 90, 180)
ORB_YELLOW = (255, 220, 0)
ORB_PINK = (255, 50, 200)
PAD_YELLOW = (255, 220, 0)
PAD_PINK = (255, 50, 200)
PORTAL_CUBE = (0, 255, 130)
PORTAL_SHIP = (0, 220, 255)
PORTAL_WAVE = (255, 220, 0)
PORTAL_BALL = (255, 100, 50)
PORTAL_UFO = (180, 50, 255)
PORTAL_SPIDER = (200, 200, 200)
STAR_COL = (140, 100, 200)
SCORE_COL = (0, 255, 200)
TEXT_COL = (255, 255, 255)
GAMEOVER_COL = (255, 60, 60)

GRAVITY = 0.8
JUMP_VEL = -15
SHIP_GRAVITY = 0.35
SHIP_THRUST = 0.75
WAVE_SPEED = 5
UFO_GRAVITY = 0.5
UFO_BOOST = -9
BALL_GRAVITY = 0.7
BALL_JUMP = -12
SPIDER_GRAVITY = 0.8
SCROLL_SPEED = 6.5
PAD_Y_VEL = -15
PAD_P_VEL = -17
ORB_Y_VEL = -14
ORB_P_VEL = -17

SAVE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scores.json")


# ── Player ───────────────────────────────────────────────────────────────────

class Player:
    def __init__(self):
        self.x = PLAYER_X
        self.y = GROUND_Y - PLAYER_SIZE
        self.vy = 0.0
        self.on_ground = True
        self.rotation = 0.0
        self.dead = False
        self.mode = "cube"
        self.gravity_dir = 1  # 1 = down, -1 = up (for ball/spider)

    def jump(self):
        if self.mode == "cube" and self.on_ground:
            self.vy = JUMP_VEL
            self.on_ground = False
        elif self.mode == "ball" and self.on_ground:
            self.gravity_dir *= -1
            self.vy = BALL_JUMP * self.gravity_dir
            self.on_ground = False
        elif self.mode == "ufo":
            self.vy = UFO_BOOST
        elif self.mode == "spider" and self.on_ground:
            self.gravity_dir *= -1
            # Teleport to opposite surface
            if self.gravity_dir == -1:
                self.y = 2
            else:
                self.y = GROUND_Y - PLAYER_SIZE - 2
            self.vy = 0
            self.on_ground = False  # Lands next frame, prevents rapid re-flip

    def orb_jump(self, vel):
        self.vy = vel
        self.on_ground = False

    def update(self, holding, platforms):
        if self.mode == "cube":
            self.vy += GRAVITY
            self.y += self.vy
            self.on_ground = False
            if self.vy >= 0:
                if self.y + PLAYER_SIZE >= GROUND_Y:
                    self.y = GROUND_Y - PLAYER_SIZE
                    self.vy = 0
                    self.on_ground = True
                else:
                    for p in platforms:
                        if (self.y + PLAYER_SIZE >= p.y and
                            self.y + PLAYER_SIZE <= p.y + self.vy + 8 and
                            self.x + PLAYER_SIZE > p.x + 4 and
                            self.x < p.x + p.w - 4):
                            self.y = p.y - PLAYER_SIZE
                            self.vy = 0
                            self.on_ground = True
                            break
            if self.y < 0:
                self.y = 0
                self.vy = 0
            if self.on_ground:
                self.rotation = round(self.rotation / 90) * 90
                if holding:
                    self.jump()
            else:
                self.rotation -= 5

        elif self.mode == "ship":
            if holding:
                self.vy -= SHIP_THRUST
            self.vy += SHIP_GRAVITY
            self.vy = max(-8, min(8, self.vy))
            self.y += self.vy
            if self.y + PLAYER_SIZE >= GROUND_Y:
                self.y = GROUND_Y - PLAYER_SIZE
                self.vy = 0
            elif self.vy >= 0:
                for p in platforms:
                    if (self.y + PLAYER_SIZE >= p.y and
                        self.y + PLAYER_SIZE <= p.y + self.vy + 8 and
                        self.x + PLAYER_SIZE > p.x + 4 and
                        self.x < p.x + p.w - 4):
                        self.y = p.y - PLAYER_SIZE
                        self.vy = 0
                        break
            if self.y < 0:
                self.y = 0
                self.vy = 0
            self.rotation = max(-30, min(30, -self.vy * 3))

        elif self.mode == "wave":
            self.vy = -WAVE_SPEED if holding else WAVE_SPEED
            self.y += self.vy
            if self.y + PLAYER_SIZE >= GROUND_Y:
                self.y = GROUND_Y - PLAYER_SIZE
            if self.y < 0:
                self.y = 0
            self.rotation = -45 if holding else 45

        elif self.mode == "ball":
            self.vy += BALL_GRAVITY * self.gravity_dir
            self.y += self.vy
            self.on_ground = False
            if self.gravity_dir == 1:
                if self.y + PLAYER_SIZE >= GROUND_Y:
                    self.y = GROUND_Y - PLAYER_SIZE
                    self.vy = 0
                    self.on_ground = True
                elif self.vy >= 0:
                    for p in platforms:
                        if (self.y + PLAYER_SIZE >= p.y and
                            self.y + PLAYER_SIZE <= p.y + self.vy + 8 and
                            self.x + PLAYER_SIZE > p.x + 4 and
                            self.x < p.x + p.w - 4):
                            self.y = p.y - PLAYER_SIZE
                            self.vy = 0
                            self.on_ground = True
                            break
                if self.y < 0:
                    self.y = 0
                    self.vy = 0
            else:
                if self.y <= 0:
                    self.y = 0
                    self.vy = 0
                    self.on_ground = True
                elif self.vy <= 0:
                    for p in platforms:
                        if (self.y <= p.y + p.h and
                            self.y >= p.y + p.h + self.vy - 8 and
                            self.x + PLAYER_SIZE > p.x + 4 and
                            self.x < p.x + p.w - 4):
                            self.y = p.y + p.h
                            self.vy = 0
                            self.on_ground = True
                            break
                if self.y + PLAYER_SIZE >= GROUND_Y:
                    self.y = GROUND_Y - PLAYER_SIZE
                    self.vy = 0
            if self.on_ground and holding:
                self.jump()
            self.rotation += 4 * self.gravity_dir

        elif self.mode == "ufo":
            self.vy += UFO_GRAVITY
            self.vy = max(-10, min(10, self.vy))
            self.y += self.vy
            if self.y + PLAYER_SIZE >= GROUND_Y:
                self.y = GROUND_Y - PLAYER_SIZE
                self.vy = 0
            elif self.vy >= 0:
                for p in platforms:
                    if (self.y + PLAYER_SIZE >= p.y and
                        self.y + PLAYER_SIZE <= p.y + self.vy + 8 and
                        self.x + PLAYER_SIZE > p.x + 4 and
                        self.x < p.x + p.w - 4):
                        self.y = p.y - PLAYER_SIZE
                        self.vy = 0
                        break
            if self.y < 0:
                self.y = 0
                self.vy = 0
            self.rotation = max(-20, min(20, -self.vy * 2))

        elif self.mode == "spider":
            self.vy += SPIDER_GRAVITY * self.gravity_dir
            self.y += self.vy
            self.on_ground = False
            if self.gravity_dir == 1:
                if self.y + PLAYER_SIZE >= GROUND_Y:
                    self.y = GROUND_Y - PLAYER_SIZE
                    self.vy = 0
                    self.on_ground = True
                if self.y < 0:
                    self.y = 0
                    self.vy = 0
            else:
                if self.y <= 0:
                    self.y = 0
                    self.vy = 0
                    self.on_ground = True
                if self.y + PLAYER_SIZE >= GROUND_Y:
                    self.y = GROUND_Y - PLAYER_SIZE
                    self.vy = 0
            if self.on_ground and holding:
                self.jump()

        if self.y > SCREEN_HEIGHT:
            self.dead = True

    def get_rect(self):
        m = 4
        return pygame.Rect(self.x + m, self.y + m, PLAYER_SIZE - m * 2, PLAYER_SIZE - m * 2)

    def draw(self, surface):
        cx = self.x + PLAYER_SIZE // 2
        cy = int(self.y) + PLAYER_SIZE // 2
        h = PLAYER_SIZE // 2
        ar = math.radians(self.rotation)
        ca, sa = math.cos(ar), math.sin(ar)

        if self.mode == "cube":
            col, out = PLAYER_CUBE, PLAYER_CUBE_OUT
            pts = []
            for dx, dy in [(-h, -h), (h, -h), (h, h), (-h, h)]:
                pts.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
            pygame.draw.polygon(surface, col, pts)
            pygame.draw.polygon(surface, out, pts, 3)
            inn = h * 0.45
            ip = []
            for dx, dy in [(0, -inn), (inn, 0), (0, inn), (-inn, 0)]:
                ip.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
            pygame.draw.polygon(surface, out, ip, 2)

        elif self.mode == "ship":
            col, out = PLAYER_SHIP, PLAYER_SHIP_OUT
            body = [
                (cx + h * 0.9, cy + h * 0.1),
                (cx + h * 0.3, cy - h * 0.5),
                (cx - h * 0.6, cy - h * 0.5),
                (cx - h * 0.8, cy - h * 0.2),
                (cx - h * 0.8, cy + h * 0.5),
                (cx + h * 0.3, cy + h * 0.5),
            ]
            rotated = []
            for px, py in body:
                dx, dy = px - cx, py - cy
                rotated.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
            pygame.draw.polygon(surface, col, rotated)
            pygame.draw.polygon(surface, out, rotated, 2)
            # Cockpit window
            wx, wy = h * 0.15, -h * 0.1
            wcx = cx + wx * ca - wy * sa
            wcy = cy + wx * sa + wy * ca
            pygame.draw.circle(surface, out, (int(wcx), int(wcy)), 4)
            # Thruster glow
            tx, ty = -h * 0.85, h * 0.15
            tcx = cx + tx * ca - ty * sa
            tcy = cy + tx * sa + ty * ca
            pygame.draw.circle(surface, (100, 200, 255), (int(tcx), int(tcy)), 3)

        elif self.mode == "wave":
            col, out = PLAYER_WAVE, PLAYER_WAVE_OUT
            pts = [
                (cx + h * ca, cy + h * sa),
                (cx - h * ca - h * 0.6 * sa, cy - h * sa + h * 0.6 * ca),
                (cx - h * 0.5 * ca, cy - h * 0.5 * sa),
                (cx - h * ca + h * 0.6 * sa, cy - h * sa - h * 0.6 * ca),
            ]
            pygame.draw.polygon(surface, col, pts)
            pygame.draw.polygon(surface, out, pts, 2)

        elif self.mode == "ball":
            col, out = PLAYER_BALL, PLAYER_BALL_OUT
            pygame.draw.circle(surface, col, (cx, cy), h)
            pygame.draw.circle(surface, out, (cx, cy), h, 3)
            # Inner rotating cross
            for angle_off in [0, 90]:
                a = ar + math.radians(angle_off)
                x1 = cx + math.cos(a) * h * 0.6
                y1 = cy + math.sin(a) * h * 0.6
                x2 = cx - math.cos(a) * h * 0.6
                y2 = cy - math.sin(a) * h * 0.6
                pygame.draw.line(surface, out, (int(x1), int(y1)), (int(x2), int(y2)), 2)
            # Direction indicator (arrow showing gravity)
            arrow_y = cy + 5 * self.gravity_dir
            pygame.draw.circle(surface, (255, 200, 150), (cx, int(arrow_y)), 3)

        elif self.mode == "ufo":
            col, out = PLAYER_UFO, PLAYER_UFO_OUT
            # Dome
            dome = [
                (cx - h * 0.4, cy - h * 0.1),
                (cx - h * 0.2, cy - h * 0.6),
                (cx + h * 0.2, cy - h * 0.6),
                (cx + h * 0.4, cy - h * 0.1),
            ]
            rotated_d = []
            for px, py in dome:
                dx, dy = px - cx, py - cy
                rotated_d.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
            pygame.draw.polygon(surface, (220, 180, 255), rotated_d)
            pygame.draw.polygon(surface, out, rotated_d, 2)
            # Saucer body
            body = [
                (cx + h * 0.9, cy + h * 0.1),
                (cx + h * 0.4, cy - h * 0.2),
                (cx - h * 0.4, cy - h * 0.2),
                (cx - h * 0.9, cy + h * 0.1),
                (cx - h * 0.6, cy + h * 0.4),
                (cx + h * 0.6, cy + h * 0.4),
            ]
            rotated_b = []
            for px, py in body:
                dx, dy = px - cx, py - cy
                rotated_b.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
            pygame.draw.polygon(surface, col, rotated_b)
            pygame.draw.polygon(surface, out, rotated_b, 2)
            # Lights
            for lx_off in [-0.3, 0, 0.3]:
                lx, ly = h * lx_off, h * 0.35
                lcx = cx + lx * ca - ly * sa
                lcy = cy + lx * sa + ly * ca
                pygame.draw.circle(surface, (255, 255, 100), (int(lcx), int(lcy)), 2)

        elif self.mode == "spider":
            col, out = PLAYER_SPIDER, PLAYER_SPIDER_OUT
            # Body (hexagon)
            body_pts = []
            for i in range(6):
                a = ar + math.radians(60 * i - 30)
                body_pts.append((cx + math.cos(a) * h * 0.55, cy + math.sin(a) * h * 0.55))
            pygame.draw.polygon(surface, col, body_pts)
            pygame.draw.polygon(surface, out, body_pts, 2)
            # Legs (4 extending out)
            for leg_angle in [-40, -140, 40, 140]:
                a = ar + math.radians(leg_angle)
                x1 = cx + math.cos(a) * h * 0.5
                y1 = cy + math.sin(a) * h * 0.5
                x2 = cx + math.cos(a) * h * 0.95
                y2 = cy + math.sin(a) * h * 0.95
                pygame.draw.line(surface, out, (int(x1), int(y1)), (int(x2), int(y2)), 2)
            # Eyes
            for ex in [-0.15, 0.15]:
                elx, ely = h * ex, -h * 0.15
                ecx = cx + elx * ca - ely * sa
                ecy = cy + elx * sa + ely * ca
                pygame.draw.circle(surface, (255, 0, 0), (int(ecx), int(ecy)), 3)


# ── Level Objects ────────────────────────────────────────────────────────────

class Block:
    def __init__(self, x, y, w=TILE, h=TILE):
        self.x, self.y, self.w, self.h = x, y, w, h
    def get_rect(self):
        return pygame.Rect(self.x, self.y, self.w, self.h)
    def draw(self, s):
        r = self.get_rect()
        # Gradient fill
        pygame.draw.rect(s, BLOCK_COL, r)
        half = r.height // 2
        pygame.draw.rect(s, BLOCK_GRAD, (r.x, r.y + half, r.width, r.height - half))
        pygame.draw.rect(s, BLOCK_OUT, r, 3)
        m = 6
        pygame.draw.line(s, BLOCK_IN, (r.x + m, r.y + m), (r.right - m, r.bottom - m), 2)
        pygame.draw.line(s, BLOCK_IN, (r.right - m, r.y + m), (r.x + m, r.bottom - m), 2)

class Spike:
    def __init__(self, x, y, d="up"):
        self.x, self.y, self.d = x, y, d
        self.w, self.h = TILE, TILE
    def get_rect(self):
        m = 8
        if self.d == "up":
            return pygame.Rect(self.x + m, self.y + m, self.w - m * 2, self.h - m)
        return pygame.Rect(self.x + m, self.y, self.w - m * 2, self.h - m)
    def draw(self, s):
        if self.d == "up":
            pts = [(self.x + self.w // 2, self.y), (self.x, self.y + self.h), (self.x + self.w, self.y + self.h)]
            inner = [(self.x + self.w // 2, self.y + 10), (self.x + 8, self.y + self.h - 4), (self.x + self.w - 8, self.y + self.h - 4)]
        else:
            pts = [(self.x + self.w // 2, self.y + self.h), (self.x, self.y), (self.x + self.w, self.y)]
            inner = [(self.x + self.w // 2, self.y + self.h - 10), (self.x + 8, self.y + 4), (self.x + self.w - 8, self.y + 4)]
        pygame.draw.polygon(s, SPIKE_COL, pts)
        pygame.draw.polygon(s, SPIKE_INNER, inner, 1)
        pygame.draw.polygon(s, SPIKE_OUT, pts, 2)

class Pad:
    def __init__(self, x, y, ptype="yellow"):
        self.x, self.y = x, y
        self.ptype = ptype
        self.w, self.h = TILE, 14
    def get_rect(self):
        return pygame.Rect(self.x, self.y, self.w, self.h)
    def draw(self, s):
        c = PAD_YELLOW if self.ptype == "yellow" else PAD_PINK
        pts = [(self.x + self.w // 2, self.y), (self.x + 4, self.y + self.h), (self.x + self.w - 4, self.y + self.h)]
        pygame.draw.polygon(s, c, pts)
        pygame.draw.polygon(s, (255, 255, 255), pts, 2)
        # Glow line
        pygame.draw.line(s, c, (self.x + 8, self.y + self.h), (self.x + self.w - 8, self.y + self.h), 2)

class Orb:
    def __init__(self, x, y, otype="yellow"):
        self.x, self.y = x, y
        self.otype = otype
        self.r = 14
        self.used = False
        self.pulse = 0
    def get_rect(self):
        return pygame.Rect(self.x - self.r, self.y - self.r, self.r * 2, self.r * 2)
    def draw(self, s):
        if self.used:
            return
        self.pulse = (self.pulse + 3) % 360
        pr = int(self.r + math.sin(math.radians(self.pulse)) * 2)
        c = ORB_YELLOW if self.otype == "yellow" else ORB_PINK
        ix, iy = int(self.x), int(self.y)
        # Outer glow ring
        glow_c = (c[0] // 3, c[1] // 3, c[2] // 3)
        pygame.draw.circle(s, glow_c, (ix, iy), pr + 4)
        pygame.draw.circle(s, c, (ix, iy), pr)
        pygame.draw.circle(s, (255, 255, 255), (ix, iy), max(1, int(pr * 0.5)), 2)

class Portal:
    _font = None
    def __init__(self, x, mode):
        self.x = x
        self.mode = mode
        self.w = 50
        self.h = GROUND_Y
        self.y = 0
        self.used = False
    def get_rect(self):
        return pygame.Rect(self.x, self.y, self.w, self.h)
    def draw(self, s):
        colors = {
            "cube": PORTAL_CUBE, "ship": PORTAL_SHIP, "wave": PORTAL_WAVE,
            "ball": PORTAL_BALL, "ufo": PORTAL_UFO, "spider": PORTAL_SPIDER,
        }
        c = colors.get(self.mode, TEXT_COL)
        r = self.get_rect()
        bar_w = 6
        pygame.draw.rect(s, c, pygame.Rect(r.x, r.y, bar_w, r.height), border_radius=3)
        pygame.draw.rect(s, c, pygame.Rect(r.right - bar_w, r.y, bar_w, r.height), border_radius=3)
        pygame.draw.line(s, c, (r.x, r.y + 2), (r.right, r.y + 2), 2)
        pygame.draw.line(s, c, (r.x, r.bottom - 2), (r.right, r.bottom - 2), 2)
        # Diagonal lines for style
        for i in range(0, r.height, 30):
            y1 = r.y + i
            y2 = min(r.y + i + 15, r.bottom)
            dim = (c[0] // 4, c[1] // 4, c[2] // 4)
            pygame.draw.line(s, dim, (r.x + bar_w, y1), (r.right - bar_w, y2), 1)
        cx = r.x + r.width // 2
        cy = GROUND_Y // 2
        if self.mode == "cube":
            sz = 12
            pygame.draw.rect(s, c, (cx - sz, cy - sz, sz * 2, sz * 2))
            pygame.draw.rect(s, (255, 255, 255), (cx - sz, cy - sz, sz * 2, sz * 2), 2)
        elif self.mode == "ship":
            pts = [(cx + 12, cy + 1), (cx + 4, cy - 7), (cx - 8, cy - 7),
                   (cx - 10, cy - 3), (cx - 10, cy + 7), (cx + 4, cy + 7)]
            pygame.draw.polygon(s, c, pts)
            pygame.draw.polygon(s, (255, 255, 255), pts, 2)
        elif self.mode == "wave":
            pts = [(cx + 12, cy), (cx - 8, cy - 8), (cx - 3, cy), (cx - 8, cy + 8)]
            pygame.draw.polygon(s, c, pts)
            pygame.draw.polygon(s, (255, 255, 255), pts, 2)
        elif self.mode == "ball":
            pygame.draw.circle(s, c, (cx, cy), 10)
            pygame.draw.circle(s, (255, 255, 255), (cx, cy), 10, 2)
            pygame.draw.line(s, (255, 255, 255), (cx - 5, cy), (cx + 5, cy), 2)
        elif self.mode == "ufo":
            pts = [(cx - 10, cy + 2), (cx - 5, cy - 6), (cx + 5, cy - 6), (cx + 10, cy + 2),
                   (cx + 6, cy + 6), (cx - 6, cy + 6)]
            pygame.draw.polygon(s, c, pts)
            pygame.draw.polygon(s, (255, 255, 255), pts, 2)
        elif self.mode == "spider":
            pygame.draw.circle(s, c, (cx, cy), 8)
            for a in [-45, -135, 45, 135]:
                x1 = cx + math.cos(math.radians(a)) * 6
                y1 = cy + math.sin(math.radians(a)) * 6
                x2 = cx + math.cos(math.radians(a)) * 12
                y2 = cy + math.sin(math.radians(a)) * 12
                pygame.draw.line(s, c, (int(x1), int(y1)), (int(x2), int(y2)), 2)
            pygame.draw.polygon(s, (255, 255, 255), [(cx - 8, cy - 8), (cx + 8, cy - 8),
                                                       (cx + 8, cy + 8), (cx - 8, cy + 8)], 2)
        if Portal._font is None:
            Portal._font = pygame.font.SysFont("Arial", 14, bold=True)
        label = Portal._font.render(self.mode.upper(), True, c)
        s.blit(label, (cx - label.get_width() // 2, cy + 20))


# ── Level Builder Helpers ────────────────────────────────────────────────────

class LevelBuilder:
    def __init__(self):
        self.blocks, self.spikes, self.pads, self.orbs, self.portals = [], [], [], [], []
        self.T = TILE
        self.GY = GROUND_Y

    def gs(self, c):
        self.spikes.append(Spike(c * self.T, self.GY - self.T))
    def cs(self, c, depth=0):
        self.spikes.append(Spike(c * self.T, depth * self.T, "down"))
    def blk(self, c, row=0):
        self.blocks.append(Block(c * self.T, self.GY - self.T * (row + 1)))
    def son(self, c, row):
        self.spikes.append(Spike(c * self.T, self.GY - self.T * (row + 1)))
    def oy(self, c, row):
        self.orbs.append(Orb(c * self.T + self.T // 2, self.GY - self.T * row - self.T // 2, "yellow"))
    def op(self, c, row):
        self.orbs.append(Orb(c * self.T + self.T // 2, self.GY - self.T * row - self.T // 2, "pink"))
    def py_(self, c):
        self.pads.append(Pad(c * self.T, self.GY - 14, "yellow"))
    def pp(self, c):
        self.pads.append(Pad(c * self.T, self.GY - 14, "pink"))
    def port(self, c, m):
        self.portals.append(Portal(c * self.T, m))
    def air(self, c, row, d="up"):
        self.spikes.append(Spike(c * self.T, self.GY - self.T * (row + 1), d))

    def result(self):
        return self.blocks, self.spikes, self.pads, self.orbs, self.portals


# ── Level Definitions ────────────────────────────────────────────────────────

def build_stereo_dash():
    """Level 1: Stereo Dash — Easy, cube only. Very forgiving spacing."""
    L = LevelBuilder()
    # Very generous gaps between spikes (~8 cols apart)
    L.gs(16); L.gs(24)
    L.blk(30, 0); L.blk(31, 0); L.blk(32, 0)
    L.gs(36)
    L.py_(40)
    L.gs(47)
    L.blk(51, 0); L.blk(52, 0); L.blk(53, 0)
    L.gs(57)
    L.blk(62, 0); L.blk(62, 1)
    L.gs(66)
    L.pp(70)
    L.gs(77)
    L.blk(81, 0); L.blk(82, 0)
    L.gs(87)
    L.oy(91, 2)
    # Gentle staircase
    L.blk(96, 0); L.blk(102, 1)
    L.gs(98)
    L.gs(107)
    L.py_(111)
    L.gs(118)
    L.blk(122, 0); L.blk(123, 0); L.blk(124, 0); L.blk(125, 0); L.blk(126, 0)
    return L.result()

def build_fingerdash():
    """Level 2: Fingerdash — Medium, all modes. Moderate spacing (~5-6 cols)."""
    L = LevelBuilder()
    # Cube intro
    L.gs(13); L.gs(19)
    L.blk(23, 0); L.blk(24, 0)
    L.gs(27)
    L.py_(31)
    L.blk(36, 0); L.blk(37, 0); L.blk(37, 1)
    L.gs(41); L.oy(41, 2)
    L.blk(45, 0); L.blk(46, 0); L.blk(47, 0)
    L.gs(50); L.pp(54)
    L.gs(59); L.op(59, 3)
    L.blk(63, 0); L.blk(64, 0); L.blk(65, 0)
    L.gs(68)
    # Ship — moderate spacing (~5 cols between obstacles)
    L.port(72, "ship")
    L.gs(78); L.air(83, 4)
    L.cs(88); L.gs(93)
    L.air(98, 3); L.cs(103)
    L.port(108, "cube")
    # Cube mid
    L.gs(113); L.gs(118)
    L.blk(121, 0); L.blk(122, 0); L.gs(125)
    L.py_(128)
    L.blk(132, 0); L.blk(133, 0); L.blk(134, 0)
    L.blk(138, 0); L.blk(141, 1)
    L.gs(139)
    L.gs(146); L.op(146, 2)
    L.blk(150, 0); L.blk(151, 0)
    L.py_(154); L.gs(158)
    # Wave — moderate spacing (~5 cols)
    L.port(162, "wave")
    L.gs(168); L.cs(173)
    L.air(178, 4); L.gs(183)
    L.cs(188)
    L.port(193, "cube")
    # Cube finale
    L.gs(198); L.blk(201, 0); L.blk(202, 0)
    L.gs(205); L.gs(210)
    L.py_(213); L.gs(217)
    L.blk(220, 0); L.blk(221, 0); L.blk(222, 0); L.blk(223, 0); L.blk(224, 0)
    return L.result()

def build_neon_voltage():
    """Level 3: Neon Voltage — Hard, ship & wave heavy. Tighter spacing (~4 cols)."""
    L = LevelBuilder()
    # Cube opening — tighter
    L.gs(10); L.gs(14); L.gs(18)
    L.blk(21, 0); L.blk(21, 1); L.gs(23)
    L.pp(26); L.gs(30); L.gs(31)
    L.op(30, 2)
    L.blk(34, 0); L.blk(35, 0)
    # Ship — ~4 col spacing, some combos
    L.port(39, "ship")
    L.gs(44); L.cs(48)
    L.air(52, 4); L.gs(56)
    L.cs(60); L.air(64, 3)
    L.gs(68); L.cs(72)
    L.port(76, "cube")
    # Cube mid
    L.gs(80); L.gs(83); L.oy(80, 2)
    L.blk(86, 0); L.blk(87, 0)
    L.gs(89); L.py_(92)
    L.gs(95); L.gs(97); L.op(95, 3)
    L.blk(100, 0); L.blk(101, 0)
    # Wave — ~4 col spacing
    L.port(105, "wave")
    L.gs(110); L.cs(114)
    L.air(118, 4); L.gs(122)
    L.cs(126); L.air(130, 5)
    L.gs(134); L.cs(138)
    L.port(142, "cube")
    # Cube finale
    L.gs(146)
    L.blk(149, 0); L.blk(149, 1)
    L.gs(151); L.pp(154)
    L.gs(158); L.op(158, 2)
    L.blk(161, 0); L.blk(162, 0)
    # Ship finale — ~4 col spacing
    L.port(166, "ship")
    L.gs(170); L.air(174, 4)
    L.cs(178); L.gs(182)
    L.air(186, 3); L.cs(190)
    L.port(194, "cube")
    L.gs(198)
    L.blk(201, 0); L.blk(202, 0); L.blk(203, 0); L.blk(204, 0); L.blk(205, 0)
    return L.result()

def build_cosmic_storm():
    """Level 4: Cosmic Storm — Expert. Tight spacing (~3 cols), combos."""
    L = LevelBuilder()
    # Cube opening — tight
    L.gs(14); L.gs(18); L.gs(22)
    L.blk(25, 0); L.blk(25, 1); L.gs(27)
    L.py_(30); L.gs(34); L.gs(37)
    L.op(34, 2)
    L.blk(40, 0); L.blk(41, 0)
    # Wave — ~3 col spacing, combos
    L.port(45, "wave")
    L.gs(49); L.cs(52)
    L.air(55, 4); L.gs(58)
    L.cs(61); L.air(64, 5)
    L.gs(67); L.cs(70)
    L.air(73, 3); L.gs(76)
    L.port(80, "ship")
    # Ship — ~3 col spacing, combos
    L.gs(84); L.cs(87)
    L.air(90, 4); L.gs(93)
    L.cs(96); L.air(99, 5)
    L.gs(102); L.cs(105)
    L.port(109, "cube")
    # Cube with everything — tight
    L.gs(113); L.blk(115, 0); L.blk(116, 0)
    L.gs(118); L.py_(120)
    L.blk(122, 2); L.blk(123, 2); L.gs(125)
    L.oy(125, 3)
    L.gs(128); L.gs(131); L.op(128, 2)
    L.blk(134, 0); L.blk(135, 0)
    L.gs(137); L.pp(139)
    L.gs(142); L.gs(145)
    # Final wave — tight
    L.port(149, "wave")
    L.gs(153); L.cs(156)
    L.air(159, 4); L.gs(162)
    L.cs(165); L.air(168, 5)
    L.gs(171); L.cs(174)
    L.port(178, "cube")
    L.gs(182)
    L.blk(185, 0); L.blk(186, 0); L.blk(187, 0); L.blk(188, 0); L.blk(189, 0)
    return L.result()

def build_gravity_flip():
    """Level 5: Gravity Flip — Medium, ball and UFO. Moderate spacing."""
    L = LevelBuilder()
    # Cube intro
    L.gs(14); L.gs(21)
    L.blk(25, 0); L.blk(26, 0)
    L.gs(30)
    L.py_(34); L.gs(40)
    L.blk(43, 0); L.blk(44, 0)
    # Ball — generous platforms, ~7 cols between obstacles
    L.port(48, "ball")
    L.gs(55)
    L.blk(60, 0); L.blk(61, 0)
    L.cs(67)
    L.blk(72, 0); L.blk(73, 0)
    L.gs(79)
    L.port(84, "cube")
    # Cube bridge
    L.gs(89); L.blk(93, 0); L.blk(94, 0)
    L.gs(97); L.py_(101)
    L.gs(107)
    # UFO — moderate spacing (~5 cols)
    L.port(111, "ufo")
    L.gs(117); L.cs(122)
    L.gs(127); L.air(132, 5)
    L.cs(137)
    L.port(142, "cube")
    # Ball + UFO combo
    L.gs(147)
    L.port(151, "ball")
    L.gs(158)
    L.blk(163, 0); L.blk(164, 0)
    L.cs(170)
    L.blk(175, 0); L.blk(176, 0)
    L.port(181, "ufo")
    L.gs(187); L.cs(193)
    L.gs(199)
    L.port(203, "cube")
    # Cube finale
    L.gs(208); L.blk(211, 0); L.blk(212, 0)
    L.gs(215)
    L.py_(218); L.gs(224)
    L.blk(227, 0); L.blk(228, 0); L.blk(229, 0); L.blk(230, 0); L.blk(231, 0)
    return L.result()

def build_spider_dance():
    """Level 6: Wavebreaker — Hard, wave and ball focused. ~4 col spacing."""
    L = LevelBuilder()
    # Cube opening — tighter
    L.gs(10); L.gs(14); L.gs(18)
    L.blk(21, 0); L.blk(22, 0)
    L.gs(24); L.py_(27)
    L.gs(31); L.blk(34, 0); L.blk(35, 0)
    # Wave — ~4 col spacing
    L.port(39, "wave")
    L.gs(44); L.cs(48)
    L.air(52, 4); L.gs(56)
    L.cs(60); L.air(64, 5)
    L.port(68, "cube")
    # Ball — tighter gaps between platforms
    L.port(72, "ball")
    L.gs(77)
    L.blk(81, 0); L.blk(82, 0)
    L.cs(86)
    L.blk(90, 0); L.blk(91, 0)
    L.gs(95)
    L.blk(99, 0); L.blk(100, 0)
    L.cs(104)
    L.port(108, "cube")
    # Cube mid
    L.gs(112); L.blk(115, 0); L.blk(116, 0)
    L.gs(118); L.pp(121)
    L.gs(125); L.op(125, 2)
    L.blk(128, 0); L.blk(129, 0)
    # Ship — ~4 col spacing
    L.port(133, "ship")
    L.gs(137); L.cs(141)
    L.air(145, 4); L.gs(149)
    L.cs(153); L.air(157, 3)
    L.port(161, "cube")
    # Finale
    L.gs(165); L.blk(168, 0); L.blk(169, 0)
    L.gs(171)
    L.py_(174); L.gs(178)
    L.blk(181, 0); L.blk(182, 0); L.blk(183, 0); L.blk(184, 0); L.blk(185, 0)
    return L.result()

def build_mode_madness():
    """Level 7: Mode Madness — Expert, all modes. Tight (~3 cols), combos."""
    L = LevelBuilder()
    # Cube opening — tight
    L.gs(12); L.gs(16); L.gs(20)
    L.blk(23, 0); L.blk(24, 0)
    L.gs(26); L.py_(29); L.gs(34)
    # Ship — tight ~3 col spacing (breathing room at entry)
    L.port(38, "ship")
    L.gs(45); L.cs(48)
    L.air(50, 4); L.gs(53); L.cs(56)
    L.air(59, 3)
    L.port(63, "ball")
    # Ball — tighter gaps between platforms
    L.gs(68)
    L.blk(72, 0); L.blk(73, 0)
    L.cs(77)
    L.blk(81, 0); L.blk(82, 0)
    L.gs(86)
    L.blk(90, 0); L.blk(91, 0)
    L.cs(95)
    L.port(99, "wave")
    # Wave — tight ~3 col spacing
    L.gs(103); L.cs(106)
    L.air(109, 4); L.gs(112)
    L.cs(115); L.air(118, 5)
    L.gs(121)
    L.port(125, "ufo")
    # UFO — tight ~3 col spacing
    L.gs(129); L.cs(132)
    L.gs(135); L.air(138, 5)
    L.cs(141); L.gs(144)
    L.air(147, 3); L.cs(150)
    L.port(154, "ball")
    # Ball 2 — tight
    L.gs(159)
    L.blk(163, 0); L.blk(164, 0)
    L.cs(168)
    L.blk(172, 0); L.blk(173, 0)
    L.gs(177)
    L.port(181, "cube")
    # Final cube gauntlet — tight
    L.gs(185); L.blk(187, 0); L.blk(188, 0)
    L.gs(190); L.pp(192)
    L.gs(196); L.gs(199); L.op(196, 2)
    L.blk(202, 0); L.blk(203, 0)
    L.gs(205); L.py_(207)
    L.gs(211); L.gs(214)
    L.blk(217, 0); L.blk(218, 0); L.blk(219, 0); L.blk(220, 0); L.blk(221, 0)
    return L.result()

def build_easy_rider():
    """Level 8: Easy Rider — Easy, gentle ship and ball intro."""
    L = LevelBuilder()
    # Cube — very easy (~8 col spacing)
    L.gs(16); L.gs(24)
    L.blk(29, 0); L.blk(30, 0)
    L.gs(36)
    L.py_(42); L.gs(50)
    # Ship intro — very easy (~7 col spacing)
    L.port(55, "ship")
    L.gs(63)
    L.cs(70)
    L.gs(77)
    L.cs(84)
    L.port(90, "cube")
    # Cube bridge
    L.gs(96)
    L.blk(100, 0); L.blk(101, 0)
    L.gs(106)
    L.py_(111); L.gs(118)
    # Ball intro — very generous
    L.port(123, "ball")
    L.gs(131)
    L.blk(137, 0); L.blk(138, 0)
    L.cs(145)
    L.blk(151, 0); L.blk(152, 0)
    L.port(158, "cube")
    # Cube finale
    L.gs(164)
    L.blk(170, 0); L.blk(171, 0)
    L.gs(177)
    L.blk(182, 0); L.blk(183, 0); L.blk(184, 0); L.blk(185, 0); L.blk(186, 0)
    return L.result()

def build_neon_rush():
    """Level 9: Neon Rush — Medium, fast-paced cube and ship."""
    L = LevelBuilder()
    # Cube — moderate (~5 col spacing)
    L.gs(12); L.gs(17); L.gs(22)
    L.blk(26, 0); L.blk(27, 0)
    L.gs(30); L.py_(34)
    L.gs(39); L.oy(39, 2)
    L.blk(43, 0); L.blk(44, 0)
    L.gs(47)
    # Ship — moderate
    L.port(51, "ship")
    L.gs(57); L.air(62, 4)
    L.cs(67); L.gs(72)
    L.air(77, 3); L.cs(82)
    L.port(87, "cube")
    # Cube mid with pads/orbs
    L.gs(92); L.pp(96)
    L.gs(101); L.op(103, 3)
    L.blk(107, 0); L.blk(108, 0)
    L.gs(112)
    # UFO — moderate
    L.port(113, "ufo")
    L.gs(119); L.cs(124)
    L.gs(129); L.air(134, 5)
    L.cs(139)
    L.port(144, "cube")
    # Cube finale
    L.gs(149); L.blk(152, 0); L.blk(153, 0)
    L.gs(156); L.py_(160)
    L.gs(166)
    L.blk(170, 0); L.blk(171, 0); L.blk(172, 0); L.blk(173, 0); L.blk(174, 0)
    return L.result()

def build_inferno():
    """Level 10: Inferno — Expert, brutal all-mode challenge."""
    L = LevelBuilder()
    # Cube — tight (~4 cols at start for playability)
    L.gs(12); L.gs(16); L.gs(20); L.gs(24)
    L.blk(27, 0); L.blk(27, 1); L.gs(29)
    L.py_(27); L.gs(30); L.gs(33)
    L.op(30, 2)
    L.blk(36, 0); L.blk(37, 0)
    # Ship — tight ~3 cols with combos
    L.port(41, "ship")
    L.gs(45); L.cs(48)
    L.air(51, 4); L.gs(54); L.cs(57)
    L.air(60, 3); L.gs(63); L.cs(66)
    L.air(69, 5)
    L.port(73, "wave")
    # Wave — tight ~3 cols
    L.gs(77); L.cs(80)
    L.air(83, 4); L.gs(86)
    L.cs(89); L.air(92, 5)
    L.gs(95); L.cs(98)
    L.port(102, "ball")
    # Ball — tight gaps
    L.gs(106)
    L.blk(109, 0); L.blk(110, 0)
    L.cs(113)
    L.blk(116, 0); L.blk(117, 0)
    L.gs(120)
    L.blk(123, 0); L.blk(124, 0)
    L.cs(127)
    L.port(131, "ufo")
    # UFO — tight with combos
    L.gs(135); L.cs(138)
    L.gs(141); L.air(144, 5)
    L.cs(147); L.gs(150)
    L.air(153, 3); L.cs(156)
    L.port(160, "cube")
    # Final cube — brutal but fair
    L.gs(163); L.gs(166)
    L.blk(168, 0); L.blk(169, 0)
    L.gs(171); L.pp(173)
    L.gs(176); L.gs(179); L.op(176, 2)
    L.blk(182, 0); L.blk(183, 0)
    L.gs(186); L.py_(189)
    L.gs(194)
    L.blk(198, 0); L.blk(199, 0)
    return L.result()


def build_demon_flight():
    """Level 11: Demon Flight — Hard Demon, ship/UFO/ball only. Brutal with platforms."""
    L = LevelBuilder()
    # Ship opening — very tight corridors with spikes on both sides
    L.port(5, "ship")
    L.gs(9); L.cs(9); L.air(11, 4)  # Ground + ceiling spike combo
    L.blk(14, 3); L.blk(15, 3)  # Mid-air platform
    L.gs(17); L.cs(18); L.air(20, 5)
    L.blk(22, 4); L.gs(24); L.cs(24)  # Spike sandwich
    L.air(26, 3); L.blk(28, 2); L.blk(29, 2)
    L.gs(31); L.cs(31); L.air(33, 5); L.air(34, 3)  # Double air spikes
    L.blk(36, 4); L.blk(37, 4)
    L.gs(39); L.cs(39); L.gs(41); L.cs(41)  # Rapid spike pairs
    L.blk(43, 3); L.air(45, 5); L.air(45, 2)  # Two-height air spikes
    L.gs(47); L.cs(48); L.blk(50, 2); L.blk(51, 2)
    L.air(53, 4); L.gs(55); L.cs(55)
    L.blk(57, 5); L.blk(58, 5); L.gs(60); L.cs(60)
    L.air(62, 3); L.air(63, 5); L.gs(65)
    # UFO section — rapid tapping with obstacles everywhere
    L.port(68, "ufo")
    L.gs(72); L.cs(72); L.air(74, 4)  # Immediate combo
    L.blk(76, 3); L.gs(78); L.cs(79)
    L.air(81, 5); L.air(81, 2); L.gs(83)  # Two-height squeeze
    L.blk(85, 4); L.blk(86, 4); L.cs(88); L.gs(88)
    L.air(90, 3); L.gs(92); L.cs(93); L.air(95, 5)
    L.blk(97, 2); L.blk(98, 2); L.gs(100); L.cs(100)
    L.air(102, 4); L.air(103, 2); L.gs(105); L.cs(106)
    L.blk(108, 5); L.gs(110); L.cs(110); L.air(112, 3)
    L.blk(114, 3); L.blk(115, 3); L.gs(117); L.cs(117)
    L.air(119, 5); L.air(120, 2); L.gs(122)
    # Ball section — gravity flips (~6 col spacing for travel time)
    L.port(125, "ball")
    L.gs(132)              # Ground spike — flip up before this
    L.cs(139)              # Ceiling spike — flip back down
    L.gs(146)              # Ground — flip up
    L.cs(153)              # Ceiling — flip down
    L.gs(159); L.gs(162)   # Double ground — stay flipped up
    L.cs(169)              # Ceiling — flip down
    L.gs(176)              # Ground — flip up again
    # Ship finale — insane density
    L.port(182, "ship")
    L.gs(185); L.cs(185); L.air(187, 4)
    L.blk(189, 3); L.blk(190, 3); L.gs(192); L.cs(192)
    L.air(194, 5); L.air(194, 2); L.gs(196); L.cs(197)
    L.blk(199, 4); L.gs(201); L.cs(201); L.air(203, 3)
    L.blk(205, 2); L.blk(206, 2); L.gs(208); L.cs(208)
    L.air(210, 5); L.air(211, 3); L.gs(213); L.cs(213)
    L.blk(215, 4); L.blk(216, 4); L.gs(218); L.cs(219)
    # UFO finale — maximum difficulty
    L.port(222, "ufo")
    L.gs(225); L.cs(225); L.air(227, 4); L.air(227, 2)
    L.blk(229, 3); L.gs(231); L.cs(231); L.gs(233); L.cs(234)
    L.air(236, 5); L.air(236, 2); L.blk(238, 4); L.blk(239, 4)
    L.gs(241); L.cs(241); L.air(243, 3); L.gs(245); L.cs(245)
    L.air(247, 5); L.air(248, 2); L.gs(250); L.cs(250)
    L.blk(252, 3); L.blk(253, 3); L.gs(255); L.cs(256)
    L.air(258, 4); L.air(259, 2); L.gs(261); L.cs(261)
    L.blk(263, 5); L.blk(264, 5); L.blk(265, 5)
    return L.result()


# ── Level Registry ───────────────────────────────────────────────────────────

LEVELS = [
    {"name": "Stereo Dash",   "difficulty": "Easy",    "color": (0, 200, 100),   "builder": build_stereo_dash,   "end_col": 132},
    {"name": "Easy Rider",    "difficulty": "Easy",    "color": (100, 220, 180),  "builder": build_easy_rider,    "end_col": 192},
    {"name": "Fingerdash",    "difficulty": "Medium",   "color": (0, 180, 255),   "builder": build_fingerdash,    "end_col": 230},
    {"name": "Gravity Flip",  "difficulty": "Medium",   "color": (255, 140, 50),  "builder": build_gravity_flip,  "end_col": 237},
    {"name": "Neon Rush",     "difficulty": "Medium",   "color": (255, 220, 0),   "builder": build_neon_rush,     "end_col": 180},
    {"name": "Neon Voltage",  "difficulty": "Hard",     "color": (255, 130, 0),   "builder": build_neon_voltage,  "end_col": 211},
    {"name": "Wavebreaker",   "difficulty": "Hard",     "color": (200, 200, 200), "builder": build_spider_dance,  "end_col": 191},
    {"name": "Cosmic Storm",  "difficulty": "Expert",   "color": (255, 50, 80),   "builder": build_cosmic_storm,  "end_col": 195},
    {"name": "Mode Madness",  "difficulty": "Expert",   "color": (180, 50, 255),  "builder": build_mode_madness,  "end_col": 227},
    {"name": "Inferno",       "difficulty": "Expert",   "color": (255, 30, 0),    "builder": build_inferno,       "end_col": 206},
    {"name": "Demon Flight", "difficulty": "Hard Demon","color": (200, 0, 0),     "builder": build_demon_flight,  "end_col": 271},
]


# ── Score Persistence ────────────────────────────────────────────────────────

def load_scores():
    try:
        with open(SAVE_FILE, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

def save_scores(scores):
    with open(SAVE_FILE, "w") as f:
        json.dump(scores, f)


# ── Game ─────────────────────────────────────────────────────────────────────

class Game:
    def __init__(self):
        pygame.mixer.pre_init(SAMPLE_RATE, -16, 1, 512)
        pygame.init()
        self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
        pygame.display.set_caption("Geometry Dash")
        self.clock = pygame.time.Clock()
        self.font_big = pygame.font.SysFont("Arial", 48, bold=True)
        self.font_med = pygame.font.SysFont("Arial", 28)
        self.font_sm = pygame.font.SysFont("Arial", 20)
        self.font_xs = pygame.font.SysFont("Arial", 15)
        self.font_title = pygame.font.SysFont("Arial", 56, bold=True)

        self.bg_surface = pygame.Surface((SCREEN_WIDTH, GROUND_Y))
        stars = [(random.randint(0, SCREEN_WIDTH), random.randint(0, GROUND_Y - 20)) for _ in range(80)]
        for y in range(0, GROUND_Y, 2):
            t = y / GROUND_Y
            r = int(10 + t * 15)
            g = int(0 + t * 5)
            b = int(30 + t * 30)
            pygame.draw.line(self.bg_surface, (r, g, b), (0, y), (SCREEN_WIDTH, y + 1))
        for sx, sy in stars:
            br = random.choice([1, 1, 2])
            pygame.draw.circle(self.bg_surface, STAR_COL, (sx, sy), br)

        # Build procedural music for each level
        self.songs = []
        for sb in SONG_BUILDERS:
            self.songs.append(sb())
        self.current_music = None  # currently playing Sound channel

        self.scores = load_scores()
        self.state = "menu"
        self.selected_level = 0
        self.menu_scroll = 0  # For scrolling level cards
        self.attempt = 1
        self.level_data = None
        self.death_particles = []
        self.muted = False

        # No music on menu

    def _play_music(self, sound):
        """Stop current music and play new sound on loop."""
        if self.current_music is not None:
            self.current_music.stop()
        self.current_music = sound.play(loops=-1)
        if self.muted and self.current_music is not None:
            self.current_music.pause()

    def _stop_music(self):
        """Stop current music."""
        if self.current_music is not None:
            self.current_music.stop()
            self.current_music = None

    def _toggle_mute(self):
        self.muted = not self.muted
        if self.current_music is not None:
            if self.muted:
                self.current_music.pause()
            else:
                self.current_music.unpause()

    # ── Menu ──────────────────────────────────────────────────────────────

    def draw_menu(self):
        self.screen.blit(self.bg_surface, (0, 0))
        pygame.draw.rect(self.screen, GROUND_COLOR, (0, GROUND_Y, SCREEN_WIDTH, SCREEN_HEIGHT - GROUND_Y))
        # Ground pattern
        for gx in range(0, SCREEN_WIDTH, TILE):
            pygame.draw.line(self.screen, GROUND_LINE, (gx, GROUND_Y), (gx, SCREEN_HEIGHT), 1)
        pygame.draw.line(self.screen, (200, 100, 255), (0, GROUND_Y), (SCREEN_WIDTH, GROUND_Y), 2)

        title = self.font_title.render("GEOMETRY DASH", True, SCORE_COL)
        self.screen.blit(title, (SCREEN_WIDTH // 2 - title.get_width() // 2, 20))

        sub = self.font_xs.render("Arrow keys to select  |  ENTER to play  |  M to mute  |  ESC to quit", True, (150, 130, 180))
        self.screen.blit(sub, (SCREEN_WIDTH // 2 - sub.get_width() // 2, 78))

        music_text = "MUSIC: OFF" if self.muted else "MUSIC: ON"
        music_col = (200, 80, 80) if self.muted else (0, 220, 120)
        mute_label = self.font_sm.render(music_text, True, music_col)
        self.screen.blit(mute_label, (SCREEN_WIDTH - mute_label.get_width() - 16, 12))

        card_w = 150
        card_h = 240
        gap = 14
        total_w = len(LEVELS) * card_w + (len(LEVELS) - 1) * gap
        start_x = SCREEN_WIDTH // 2 - total_w // 2
        card_y = 100

        # If too many cards, scroll
        if total_w > SCREEN_WIDTH - 40:
            max_scroll = total_w - (SCREEN_WIDTH - 40)
            target = max(0, self.selected_level * (card_w + gap) - SCREEN_WIDTH // 2 + card_w // 2)
            self.menu_scroll = max(0, min(max_scroll, target))
            start_x = 20 - self.menu_scroll

        for i, lvl in enumerate(LEVELS):
            x = start_x + i * (card_w + gap)
            if x + card_w < -10 or x > SCREEN_WIDTH + 10:
                continue
            selected = i == self.selected_level

            bg_col = (40, 20, 70) if not selected else (60, 30, 100)
            border_col = lvl["color"] if selected else (80, 60, 120)
            bw = 3 if selected else 1
            pygame.draw.rect(self.screen, bg_col, (x, card_y, card_w, card_h), border_radius=8)
            pygame.draw.rect(self.screen, border_col, (x, card_y, card_w, card_h), bw, border_radius=8)

            # Colored top accent bar
            if selected:
                pygame.draw.rect(self.screen, lvl["color"], (x + 2, card_y + 2, card_w - 4, 4), border_radius=2)

            name = self.font_xs.render(lvl["name"], True, TEXT_COL if selected else (160, 140, 190))
            self.screen.blit(name, (x + card_w // 2 - name.get_width() // 2, card_y + 14))

            diff = self.font_xs.render(lvl["difficulty"], True, lvl["color"])
            self.screen.blit(diff, (x + card_w // 2 - diff.get_width() // 2, card_y + 38))

            score_key = lvl["name"]
            best = self.scores.get(score_key, 0)
            if best >= 100:
                status = self.font_med.render("COMPLETE", True, SCORE_COL)
            else:
                status = self.font_med.render(f"{best}%", True, (180, 150, 220))
            self.screen.blit(status, (x + card_w // 2 - status.get_width() // 2, card_y + 70))

            bar_x = x + 15
            bar_y = card_y + 115
            bar_w = card_w - 30
            bar_h = 6
            pygame.draw.rect(self.screen, (30, 15, 50), (bar_x, bar_y, bar_w, bar_h), border_radius=3)
            fill = int(bar_w * min(best, 100) / 100)
            if fill > 0:
                col = SCORE_COL if best >= 100 else lvl["color"]
                pygame.draw.rect(self.screen, col, (bar_x, bar_y, fill, bar_h), border_radius=3)

            att_key = lvl["name"] + "_attempts"
            total_att = self.scores.get(att_key, 0)
            if total_att > 0:
                att_txt = self.font_xs.render(f"{total_att} att.", True, (120, 100, 150))
                self.screen.blit(att_txt, (x + card_w // 2 - att_txt.get_width() // 2, card_y + 135))

            if selected:
                # Selection indicator
                tri_x = x + card_w // 2
                tri_y = card_y + card_h + 8
                pts = [(tri_x - 8, tri_y + 8), (tri_x + 8, tri_y + 8), (tri_x, tri_y)]
                pygame.draw.polygon(self.screen, lvl["color"], pts)

        # Page indicator dots
        dot_y = card_y + card_h + 25
        for i in range(len(LEVELS)):
            dot_x = SCREEN_WIDTH // 2 - len(LEVELS) * 8 // 2 + i * 12 + 4
            c = LEVELS[i]["color"] if i == self.selected_level else (60, 40, 80)
            pygame.draw.circle(self.screen, c, (dot_x, dot_y), 3)

        pygame.display.flip()

    def handle_menu_events(self):
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return False
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    return False
                if ev.key == pygame.K_m:
                    self._toggle_mute()
                if ev.key in (pygame.K_LEFT, pygame.K_a):
                    self.selected_level = (self.selected_level - 1) % len(LEVELS)
                if ev.key in (pygame.K_RIGHT, pygame.K_d):
                    self.selected_level = (self.selected_level + 1) % len(LEVELS)
                if ev.key in (pygame.K_RETURN, pygame.K_SPACE):
                    self.start_level(self.selected_level)
            if ev.type == pygame.MOUSEWHEEL:
                if ev.y > 0:  # scroll up = go left
                    self.selected_level = (self.selected_level - 1) % len(LEVELS)
                elif ev.y < 0:  # scroll down = go right
                    self.selected_level = (self.selected_level + 1) % len(LEVELS)
            if ev.type == pygame.MOUSEBUTTONDOWN:
                card_w = 150
                gap = 14
                total_w = len(LEVELS) * card_w + (len(LEVELS) - 1) * gap
                start_x = SCREEN_WIDTH // 2 - total_w // 2
                if total_w > SCREEN_WIDTH - 40:
                    start_x = 20 - self.menu_scroll
                mx, my = ev.pos
                for i in range(len(LEVELS)):
                    x = start_x + i * (card_w + gap)
                    if x <= mx <= x + card_w and 100 <= my <= 340:
                        self.selected_level = i
                        self.start_level(i)
                        break
        return True

    def start_level(self, idx):
        self.current_level_idx = idx
        lvl = LEVELS[idx]
        self.level_end = lvl["end_col"] * TILE
        self.attempt = 1
        self.state = "playing"
        self._play_music(self.songs[idx])
        self.reset_level()

    def reset_level(self):
        lvl = LEVELS[self.current_level_idx]
        self.player = Player()
        self.blocks, self.spikes, self.pads, self.orbs, self.portals = lvl["builder"]()
        self.scroll = 0.0
        self.game_over = False
        self.victory = False
        self.ground_off = 0.0
        self.pressed = False
        self.wave_trail = []
        self.death_particles = []
        for o in self.orbs:
            o.used = False
        for p in self.portals:
            p.used = False

    # ── Gameplay ──────────────────────────────────────────────────────────

    def handle_play_events(self):
        self.pressed = False
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return False
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    self.save_progress()
                    self.state = "menu"
                    self._stop_music()
                    return True
                if ev.key == pygame.K_m:
                    self._toggle_mute()
                if self.game_over or self.victory:
                    if ev.key in (pygame.K_SPACE, pygame.K_UP, pygame.K_w, pygame.K_r):
                        if self.victory:
                            self.save_progress()
                            self.state = "menu"
                            self._stop_music()
                        else:
                            self.attempt += 1
                            self._play_music(self.songs[self.current_level_idx])
                            self.reset_level()
                else:
                    if ev.key in (pygame.K_SPACE, pygame.K_UP, pygame.K_w):
                        self.player.jump()
                        self.pressed = True
            if ev.type == pygame.MOUSEBUTTONDOWN:
                if self.game_over or self.victory:
                    if self.victory:
                        self.save_progress()
                        self.state = "menu"
                        self._stop_music()
                    else:
                        self.attempt += 1
                        self._play_music(self.songs[self.current_level_idx])
                        self.reset_level()
                else:
                    self.player.jump()
                    self.pressed = True
        return True

    def save_progress(self):
        lvl = LEVELS[self.current_level_idx]
        name = lvl["name"]
        prog = int(min(self.scroll / self.level_end, 1.0) * 100)
        best = self.scores.get(name, 0)
        if prog > best:
            self.scores[name] = prog
        att_key = name + "_attempts"
        self.scores[att_key] = self.scores.get(att_key, 0) + self.attempt
        save_scores(self.scores)

    def spawn_death_particles(self):
        cx = self.player.x + PLAYER_SIZE // 2
        cy = int(self.player.y) + PLAYER_SIZE // 2
        mode_colors = {
            "cube": PLAYER_CUBE, "ship": PLAYER_SHIP, "wave": PLAYER_WAVE,
            "ball": PLAYER_BALL, "ufo": PLAYER_UFO, "spider": PLAYER_SPIDER,
        }
        col = mode_colors.get(self.player.mode, PLAYER_CUBE)
        for _ in range(20):
            angle = random.uniform(0, math.pi * 2)
            speed = random.uniform(2, 7)
            vx = math.cos(angle) * speed
            vy = math.sin(angle) * speed
            life = random.randint(20, 40)
            size = random.randint(2, 5)
            self.death_particles.append([cx, cy, vx, vy, life, life, size, col])

    def update_play(self):
        # Update death particles
        for p in self.death_particles:
            p[0] += p[2]  # x += vx
            p[1] += p[3]  # y += vy
            p[3] += 0.15   # gravity
            p[4] -= 1      # life
        self.death_particles = [p for p in self.death_particles if p[4] > 0]

        if self.game_over or self.victory:
            return
        keys = pygame.key.get_pressed()
        mouse = pygame.mouse.get_pressed()
        holding = keys[pygame.K_SPACE] or keys[pygame.K_UP] or keys[pygame.K_w] or mouse[0]

        sblocks = []
        for b in self.blocks:
            sx = b.x - self.scroll
            if -TILE < sx < SCREEN_WIDTH + TILE:
                sblocks.append(Block(sx, b.y, b.w, b.h))

        self.player.update(holding, sblocks if self.player.mode in ("cube", "ship", "ball", "ufo") else [])

        if self.player.mode == "wave":
            world_x = self.player.x + PLAYER_SIZE // 2 + self.scroll
            world_y = self.player.y + PLAYER_SIZE // 2
            self.wave_trail.append((world_x, world_y))

        self.scroll += SCROLL_SPEED
        self.ground_off = (self.ground_off + SCROLL_SPEED) % TILE

        if self.scroll >= self.level_end:
            self.victory = True
            self._stop_music()
            self.save_progress()
            return

        pr = self.player.get_rect()

        for sp in self.spikes:
            sx = sp.x - self.scroll
            if -TILE < sx < SCREEN_WIDTH + TILE:
                sr = sp.get_rect()
                sr.x = int(sx) + (sr.x - sp.x)
                if pr.colliderect(sr):
                    self.spawn_death_particles()
                    self.game_over = True
                    self.save_progress()
                    return

        if self.player.mode in ("cube", "ship", "ufo", "ball"):
            for b in sblocks:
                br = b.get_rect()
                if pr.colliderect(br):
                    # Allow top-landing (player feet near block top)
                    if self.player.y + PLAYER_SIZE > b.y + 6:
                        self.spawn_death_particles()
                        self.game_over = True
                        self.save_progress()
                        return
        elif self.player.mode == "wave":
            for b in sblocks:
                if pr.colliderect(b.get_rect()):
                    self.spawn_death_particles()
                    self.game_over = True
                    self.save_progress()
                    return
        elif self.player.mode == "spider":
            for b in sblocks:
                if pr.colliderect(b.get_rect()):
                    self.spawn_death_particles()
                    self.game_over = True
                    self.save_progress()
                    return

        for pad in self.pads:
            sx = pad.x - self.scroll
            if -TILE < sx < SCREEN_WIDTH + TILE:
                pad_r = pygame.Rect(sx, pad.y, pad.w, pad.h)
                if pr.colliderect(pad_r) and self.player.on_ground:
                    vel = PAD_Y_VEL if pad.ptype == "yellow" else PAD_P_VEL
                    self.player.vy = vel
                    self.player.on_ground = False

        if self.pressed or holding:
            for orb in self.orbs:
                if orb.used:
                    continue
                sx = orb.x - self.scroll
                orb_r = pygame.Rect(sx - orb.r - 8, orb.y - orb.r - 8, orb.r * 2 + 16, orb.r * 2 + 16)
                if pr.colliderect(orb_r):
                    vel = ORB_Y_VEL if orb.otype == "yellow" else ORB_P_VEL
                    self.player.orb_jump(vel)
                    orb.used = True
                    break

        for portal in self.portals:
            if portal.used:
                continue
            sx = portal.x - self.scroll
            if -TILE < sx < SCREEN_WIDTH + TILE:
                port_r = pygame.Rect(sx, portal.y, portal.w, portal.h)
                if pr.colliderect(port_r):
                    old_mode = self.player.mode
                    self.player.mode = portal.mode
                    # Reset gravity for modes that use it
                    if portal.mode in ("ball", "spider"):
                        self.player.gravity_dir = 1
                        self.player.y = GROUND_Y - PLAYER_SIZE
                        self.player.vy = 0
                        self.player.on_ground = True
                    elif portal.mode == "cube":
                        self.player.gravity_dir = 1
                        self.player.vy = 0
                    portal.used = True

        if self.player.dead:
            self.spawn_death_particles()
            self.game_over = True
            self.save_progress()

    def draw_play(self):
        self.screen.blit(self.bg_surface, (0, 0))
        pygame.draw.rect(self.screen, GROUND_COLOR, (0, GROUND_Y, SCREEN_WIDTH, SCREEN_HEIGHT - GROUND_Y))
        for gx in range(-TILE, SCREEN_WIDTH + TILE, TILE):
            x = gx - self.ground_off
            pygame.draw.line(self.screen, GROUND_LINE, (x, GROUND_Y), (x, SCREEN_HEIGHT), 1)
        # Horizontal ground grid lines
        for gy in range(GROUND_Y, SCREEN_HEIGHT, TILE):
            pygame.draw.line(self.screen, GROUND_LINE, (0, gy), (SCREEN_WIDTH, gy), 1)
        pygame.draw.line(self.screen, (200, 100, 255), (0, GROUND_Y), (SCREEN_WIDTH, GROUND_Y), 2)

        # Ceiling line for ball/spider modes
        if self.player.mode in ("ball", "spider"):
            pygame.draw.line(self.screen, (200, 100, 255), (0, 0), (SCREEN_WIDTH, 0), 2)

        # Wave trail
        if len(self.wave_trail) > 1:
            screen_pts = []
            for wx, wy in self.wave_trail:
                sx = wx - self.scroll
                if -10 < sx < SCREEN_WIDTH + 10:
                    screen_pts.append((int(sx), int(wy)))
                else:
                    if len(screen_pts) >= 2:
                        pygame.draw.lines(self.screen, PLAYER_WAVE, False, screen_pts, 2)
                    screen_pts = []
            if len(screen_pts) >= 2:
                pygame.draw.lines(self.screen, PLAYER_WAVE, False, screen_pts, 2)

        for b in self.blocks:
            sx = b.x - self.scroll
            if -TILE < sx < SCREEN_WIDTH + TILE:
                ox = b.x; b.x = sx; b.draw(self.screen); b.x = ox
        for sp in self.spikes:
            sx = sp.x - self.scroll
            if -TILE < sx < SCREEN_WIDTH + TILE:
                ox = sp.x; sp.x = sx; sp.draw(self.screen); sp.x = ox
        for pad in self.pads:
            sx = pad.x - self.scroll
            if -TILE < sx < SCREEN_WIDTH + TILE:
                ox = pad.x; pad.x = sx; pad.draw(self.screen); pad.x = ox
        for orb in self.orbs:
            if orb.used:
                continue
            sx = orb.x - self.scroll
            if -TILE < sx < SCREEN_WIDTH + TILE:
                ox = orb.x; orb.x = sx; orb.draw(self.screen); orb.x = ox
        for portal in self.portals:
            sx = portal.x - self.scroll
            if -TILE < sx < SCREEN_WIDTH + TILE:
                ox = portal.x; portal.x = sx; portal.draw(self.screen); portal.x = ox

        # Death particles
        for p in self.death_particles:
            alpha = p[4] / p[5]
            col = (int(p[7][0] * alpha), int(p[7][1] * alpha), int(p[7][2] * alpha))
            pygame.draw.rect(self.screen, col, (int(p[0]) - p[6] // 2, int(p[1]) - p[6] // 2, p[6], p[6]))

        if not self.game_over:
            self.player.draw(self.screen)

        # Mode indicator
        mode_name = self.player.mode.upper()
        mode_colors = {
            "cube": PLAYER_CUBE, "ship": PLAYER_SHIP, "wave": PLAYER_WAVE,
            "ball": PLAYER_BALL, "ufo": PLAYER_UFO, "spider": PLAYER_SPIDER,
        }
        mc = mode_colors.get(self.player.mode, TEXT_COL)
        mi = self.font_xs.render(mode_name, True, mc)
        self.screen.blit(mi, (20, SCREEN_HEIGHT - 25))

        mute_hint = self.font_xs.render("[M] " + ("UNMUTE" if self.muted else "MUTE"), True, (200, 80, 80) if self.muted else (100, 80, 130))
        self.screen.blit(mute_hint, (SCREEN_WIDTH - mute_hint.get_width() - 20, SCREEN_HEIGHT - 25))

        prog = min(self.scroll / self.level_end, 1.0)
        bw, bh = 200, 8
        bx = SCREEN_WIDTH // 2 - bw // 2
        by = 15
        pygame.draw.rect(self.screen, (40, 20, 60), (bx, by, bw, bh), border_radius=4)
        fill_w = int(bw * prog)
        if fill_w > 0:
            pygame.draw.rect(self.screen, SCORE_COL, (bx, by, fill_w, bh), border_radius=4)
        ps = self.font_sm.render(f"{int(prog * 100)}%", True, SCORE_COL)
        self.screen.blit(ps, (bx + bw + 10, by - 5))

        lvl_name = LEVELS[self.current_level_idx]["name"]
        ns = self.font_sm.render(lvl_name, True, (180, 150, 220))
        self.screen.blit(ns, (SCREEN_WIDTH - ns.get_width() - 20, 12))

        at = self.font_sm.render(f"Attempt {self.attempt}", True, (150, 130, 180))
        self.screen.blit(at, (20, 12))

        if self.game_over:
            ov = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
            ov.fill((0, 0, 0, 150))
            self.screen.blit(ov, (0, 0))
            t1 = self.font_big.render("GAME OVER", True, GAMEOVER_COL)
            self.screen.blit(t1, (SCREEN_WIDTH // 2 - t1.get_width() // 2, SCREEN_HEIGHT // 2 - 60))
            t2 = self.font_med.render(f"{int(prog * 100)}%", True, TEXT_COL)
            self.screen.blit(t2, (SCREEN_WIDTH // 2 - t2.get_width() // 2, SCREEN_HEIGHT // 2))
            t3 = self.font_sm.render("SPACE to restart  |  ESC for menu", True, (150, 130, 180))
            self.screen.blit(t3, (SCREEN_WIDTH // 2 - t3.get_width() // 2, SCREEN_HEIGHT // 2 + 45))
            # Draw particles on top of overlay
            for p in self.death_particles:
                alpha = p[4] / p[5]
                col = (int(p[7][0] * alpha), int(p[7][1] * alpha), int(p[7][2] * alpha))
                pygame.draw.rect(self.screen, col, (int(p[0]) - p[6] // 2, int(p[1]) - p[6] // 2, p[6], p[6]))

        if self.victory:
            ov = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
            ov.fill((0, 0, 0, 150))
            self.screen.blit(ov, (0, 0))
            t1 = self.font_big.render("LEVEL COMPLETE!", True, SCORE_COL)
            self.screen.blit(t1, (SCREEN_WIDTH // 2 - t1.get_width() // 2, SCREEN_HEIGHT // 2 - 60))
            t2 = self.font_med.render(f"Attempts: {self.attempt}", True, TEXT_COL)
            self.screen.blit(t2, (SCREEN_WIDTH // 2 - t2.get_width() // 2, SCREEN_HEIGHT // 2))
            t3 = self.font_sm.render("SPACE for menu", True, (150, 130, 180))
            self.screen.blit(t3, (SCREEN_WIDTH // 2 - t3.get_width() // 2, SCREEN_HEIGHT // 2 + 45))

        pygame.display.flip()

    # ── Main Loop ─────────────────────────────────────────────────────────

    def run(self):
        running = True
        while running:
            if self.state == "menu":
                running = self.handle_menu_events()
                self.draw_menu()
            elif self.state == "playing":
                running = self.handle_play_events()
                self.update_play()
                self.draw_play()
            self.clock.tick(FPS)
        pygame.quit()


if __name__ == "__main__":
    Game().run()
