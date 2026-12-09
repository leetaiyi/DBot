from datetime import datetime, timezone, UTC, timedelta
import random
from github import get_file, update_file, github_lock
import discord
from discord.ext import commands
from config import *
import math
import io
import struct
import wave
from utils import today_string
from difflib import SequenceMatcher
import re

QUESTION_HISTORY_LIMIT = 20
TRACKED_QUESTION_TYPES = {"transpose", "repertoire"}

REP_QUESTION_IDS = [
    #"96408456294064128", #ctl
    "484481393632608276", #jamin
    "702306861654999141" #el
]

""" 
def normalize_answer(answer):
    answer = answer.casefold().strip()

    # Normalize punctuation to spaces
    answer = re.sub(r"[^a-z0-9\s]", " ", answer)

    # Collapse multiple spaces
    answer = re.sub(r"\s+", " ", answer)

    return answer


def answers_match(user_answer, correct_answer, threshold=0.85):
    user_answer = normalize_answer(user_answer)
    correct_answer = normalize_answer(correct_answer)

    # Exact match after normalization
    if user_answer == correct_answer:
        return True

    # Don't fuzzy-match very short answers
    if len(user_answer) < 5 or len(correct_answer) < 5:
        return False

    similarity = SequenceMatcher(
        None,
        user_answer,
        correct_answer
    ).ratio()

    return similarity >= threshold
 """

# =========================
# QUIZ FUNCTIONS
# =========================

KEYS = [
    ["C", "A", 0, ["C", "D", "E", "F", "G", "A", "B"]],
    ["F", "D", -1, ["F", "G", "A", "Bb", "C", "D", "E"]],
    ["Bb", "G", -2, ["Bb", "C", "D", "Eb", "F", "G", "A"]],
    ["Eb", "C", -3, ["Eb", "F", "G", "Ab", "Bb", "C", "D"]],
    ["Ab", "F", -4, ["Ab", "Bb", "C", "Db", "Eb", "F", "G"]],
    ["Db", "Bb", -5, ["Db", "Eb", "F", "Gb", "Ab", "Bb", "C"]],
    ["Gb", "Eb", -6, ["Gb", "Ab", "Bb", "Cb", "Db", "Eb", "F"]],
    ["Cb", "Ab", -7, ["Cb", "Db", "Eb", "Fb", "Gb", "Ab", "Bb"]],

    ["G", "E", 1, ["G", "A", "B", "C", "D", "E", "F#"]],
    ["D", "B", 2, ["D", "E", "F#", "G", "A", "B", "C#"]],
    ["A", "F#", 3, ["A", "B", "C#", "D", "E", "F#", "G#"]],
    ["E", "C#", 4, ["E", "F#", "G#", "A", "B", "C#", "D#"]],
    ["B", "G#", 5, ["B", "C#", "D#", "E", "F#", "G#", "A#"]],
    ["F#", "D#", 6, ["F#", "G#", "A#", "B", "C#", "D#", "E#"]],
    ["C#", "A#", 7, ["C#", "D#", "E#", "F#", "G#", "A#", "B#"]]
]

MODES = [
    "Ionian",
    "Dorian",
    "Phrygian",
    "Lydian",
    "Mixolydian",
    "Aeolian",
    "Locrian"
]

QUESTION_TYPES = [
    ["major_minor",
    "minor_major",
    "major_accidental",
    "minor_accidental",
    "accidental_major",
    "accidental_minor"],
    ["interval_audio"],
    ["interval_chord_audio"],
    ["triads"],
    ["seventh_chords"],
#    ["mode_accidental",
#    "accidental_mode"],
#    ["interval_audio", 
#     "transpose"],
    ["repertoire"]
]

INTERVALS = [
    (1, ["minor second", "half step"]),
    (2, ["major second", "whole step"]),
    (3, "minor third"),
    (4, "major third"),
    (5, "perfect fourth"),
    (6, ["augmented fourth", "diminished fifth", "tritone"]),
    (7, "perfect fifth"),
    (8, "minor sixth"),
    (9, "major sixth"),
    (10, "minor seventh"),
    (11, "major seventh"),
    (12, "octave")
]

CHROMATIC_NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
CHORD_ROOT_NAMES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
NOTE_NATURAL_PITCH_CLASSES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
NOTE_LETTERS = tuple(NOTE_NATURAL_PITCH_CLASSES)
SAMPLE_RATE = 44100
LOWER_NOTE_GAIN = 1.5
TRIAD_BOTTOM_NOTE_GAIN = 2.0
TRIAD_MIDDLE_NOTE_GAIN = 1.5


def triangle_wave(frequency, sample_index):
    phase = 2 * math.pi * frequency * sample_index / SAMPLE_RATE
    return (2 / math.pi) * math.asin(math.sin(phase))


def make_interval_audio(question_data):
    """Create two ascending notes as a short in-memory WAV file."""
    start_midi = question_data["start_midi"]
    end_midi = start_midi + question_data["semitones"]
    duration = 0.55
    gap = 0.12
    amplitude = 11000

    samples = bytearray()
    for note_index, midi_note in enumerate((start_midi, end_midi)):
        frequency = 440.0 * (2 ** ((midi_note - 69) / 12))
        count = int(SAMPLE_RATE * duration)
        note_gain = LOWER_NOTE_GAIN if note_index == 0 else 1.0
        for i in range(count):
            # A brief fade at each end avoids clicks in each synthesized tone.
            fade = min(1.0, i / 500, (count - i - 1) / 500)
            value = int(amplitude * note_gain * max(0.0, fade) * triangle_wave(frequency, i))
            samples.extend(struct.pack("<h", value))
        samples.extend(b"\x00\x00" * int(SAMPLE_RATE * gap))

    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(samples)
    audio.seek(0)
    return discord.File(audio, filename="quiz_interval.wav")


def make_interval_chord_audio(question_data):
    """Create a short chord from the starting note and its interval."""
    start_midi = question_data["start_midi"]
    end_midi = start_midi + question_data["semitones"]
    duration = 1.1
    amplitude = 11000
    frequencies = [
        440.0 * (2 ** ((midi_note - 69) / 12))
        for midi_note in (start_midi, end_midi)
    ]
    count = int(SAMPLE_RATE * duration)
    samples = bytearray()
    for i in range(count):
        # A brief fade at each end avoids clicks in the synthesized chord.
        fade = min(1.0, i / 500, (count - i - 1) / 500)
        lower_note = LOWER_NOTE_GAIN * triangle_wave(frequencies[0], i)
        upper_note = triangle_wave(frequencies[1], i)
        chord = (lower_note + upper_note) / len(frequencies)
        value = int(amplitude * max(0.0, fade) * chord)
        samples.extend(struct.pack("<h", value))

    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(samples)
    audio.seek(0)
    return discord.File(audio, filename="quiz_interval_chord.wav")


def make_triad_audio(question_data):
    """Arpeggiate chord notes, then sustain them together in a WAV file."""
    midi_notes = question_data["midi_notes"]
    frequencies = [440.0 * (2 ** ((note - 69) / 12)) for note in midi_notes]
    note_gains = (
        [TRIAD_BOTTOM_NOTE_GAIN, TRIAD_MIDDLE_NOTE_GAIN]
        + [1.0] * (len(frequencies) - 2)
    )
    note_spacing = 0.2
    hold_duration = 0.8
    duration = note_spacing * (len(frequencies) - 1) + hold_duration
    count = int(SAMPLE_RATE * duration)
    note_starts = [
        int(SAMPLE_RATE * note_spacing * index)
        for index in range(len(frequencies))
    ]
    fade_samples = 500
    samples = bytearray()
    for i in range(count):
        chord_sample = 0.0
        for note_start, gain, frequency in zip(
            note_starts, note_gains, frequencies
        ):
            if i < note_start:
                continue
            fade_in = min(1.0, (i - note_start) / fade_samples)
            fade_out = min(1.0, (count - i - 1) / fade_samples)
            envelope = max(0.0, min(fade_in, fade_out))
            chord_sample += gain * envelope * triangle_wave(
                frequency, i - note_start
            )
        chord_sample /= len(frequencies)
        value = int(11000 * chord_sample)
        samples.extend(struct.pack("<h", value))

    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(samples)
    audio.seek(0)
    return discord.File(audio, filename="quiz_triad.wav")


def normalize_triad_answer(response):
    """Return note pitch classes in answer order, or None if malformed."""
    note_pattern = r"[A-Ga-g][#b]?(?:-?\d+)?"
    if not re.fullmatch(
        rf"\s*{note_pattern}(?:[\s,]+{note_pattern}){{1,2}}\s*",
        response,
    ):
        return None

    notes = re.findall(note_pattern, response)
    pitch_classes = []
    for note in notes:
        letter = note[0].upper()
        accidental = note[1] if len(note) > 1 and note[1] in "#b" else ""
        pitch_class = NOTE_NATURAL_PITCH_CLASSES[letter]
        if accidental == "#":
            pitch_class += 1
        elif accidental == "b":
            pitch_class -= 1
        pitch_classes.append(pitch_class % 12)
    return tuple(pitch_classes)


def spell_chord(root_name, intervals):
    """Spell stacked thirds from a root and semitone offsets (including octave)."""
    root_letter = root_name[0]
    root_accidental = root_name[1:]
    root_pitch = (
        NOTE_NATURAL_PITCH_CLASSES[root_letter]
        + (1 if root_accidental == "#" else -1 if root_accidental == "b" else 0)
    ) % 12
    root_index = NOTE_LETTERS.index(root_letter)
    spelled = []

    for degree, interval in enumerate(intervals):
        letter = NOTE_LETTERS[(root_index + degree * 2) % len(NOTE_LETTERS)]
        natural_pitch = NOTE_NATURAL_PITCH_CLASSES[letter]
        target_pitch = (root_pitch + interval) % 12
        accidental = (target_pitch - natural_pitch) % 12
        if accidental > 6:
            accidental -= 12
        accidental_text = { -2: "bb", -1: "b", 0: "", 1: "#", 2: "##" }.get(accidental)
        if accidental_text is None:
            raise ValueError(f"Cannot spell chord tone {letter} at interval {interval}")
        spelled.append(letter + accidental_text)

    return spelled

TRANSPOSE_QUESTIONS = [
    {
        "image": "sev1.jpg",
        "answer": "G#min7"
    },
    {
        "image": "sev2.jpg",
        "answer": "Eb7"
    },
    {
        "image": "sev3.jpg",
        "answer": "Fmaj7"
    },
    {
        "image": "sev4.jpg",
        "answer": ["E#dim7","Fdim7"]
    },
    {
        "image": "sev5.jpg",
        "answer": "Eb7"
    },
    {
        "image": "sev6.jpg",
        "answer": "Gdim7"
    },
    {
        "image": "sev7.jpg",
        "answer": "Amaj7"
    },
    {
        "image": "sev8.jpg",
        "answer": ["D#min7", "Ebmin7"]
    },
    {
        "image": "sev9.jpg",
        "answer": ["E#min7","Fmin7"]
    },
    {
        "image": "sev10.jpg",
        "answer": ["G#min7", "Abmin7"]
    },
    {
        "image": "sev11.jpg",
        "answer": ["A#dim7", "Bbdim7"]
    },
    {
        "image": "sev12.jpg",
        "answer": "C#7"
    },
    {
        "image": "sev13.jpg",
        "answer": ["Db7", "C#7"]
    },
    {
        "image": "sev14.jpg",
        "answer": "Emaj7"
    },
    {
        "image": "sev15.jpg",
        "answer": "Fbmaj7"
    },
    {
        "image": "sev16.jpg",
        "answer": "G#min7"
    },
    {
        "image": "sev17.jpg",
        "answer": ["F#mM7","F#minM7"]
    },
    {
        "image": "sev18.jpg",
        "answer": "Dmaj7"
    },
    {
        "image": "sev19.jpg",
        "answer": "Fmin7"
    },
    {
        "image": "sev20.jpg",
        "answer": "G#min7"
    },
    {
        "image": "sev21.jpg",
        "answer": "Cbmaj7"
    },
    {
        "image": "sev22.jpg",
        "answer": "Bmin7"
    },
    {
        "image": "sev23.jpg",
        "answer": "G#min7"
    },
    {
        "image": "sev24.jpg",
        "answer": "F#min7"
    },
    {
        "image": "sev25.jpg",
        "answer": "Adim7"
    },
    {
        "image": "sev26.jpg",
        "answer": "C7"
    },
    {
        "image": "sev27.jpg",
        "answer": "Ebmaj7"
    },
    {
        "image": "sev28.jpg",
        "answer": "G7"
    },
    {
        "image": "sev29.jpg",
        "answer": "Cmaj7"
    },
    {
        "image": "sev30.jpg",
        "answer": "Bmin7"
    },
    {
        "image": "sev31.jpg",
        "answer": ["Emin7","Emin7/B"]
    },
    {
        "image": "sev32.jpg",
        "answer": ["C#min7","C#min7/G#"]
    },
    {
        "image": "sev33.jpg",
        "answer": "Dmaj7"
    },
    {
        "image": "sev34.jpg",
        "answer": "Ebmin7"
    },
    {
        "image": "sev35.jpg",
        "answer": "A#dim7"
    }
]

REPERTOIRE_QUESTIONS = [
    {
        "image": "rep1.jpg",
        "hint": "F14",
        "answer": "Gerudo Valley"
    },
    {
        "image": "rep2.jpg",
        "hint": "S26",
        "answer": "Gilded Runner"
    },
    {
        "image": "rep3.jpg",
        "hint": "S26",
        "answer": "Court is Now in Session"
    },
    {
        "image": "rep4.jpg",
        "hint": "F25",
        "answer": "Live Gloriously"
    },
    {
        "image": "rep5.jpg",
        "hint": "S16",
        "answer": "Dummy!"
    },
    {
        "image": "rep6.jpg",
        "hint": "F24",
        "answer": "Diggy Diggy Hole"
    },
    {
        "image": "rep7.jpg",
        "hint": "F24",
        "answer": "Arni Village"
    },
    {
        "image": "rep8.jpg",
        "hint": "F19",
        "answer": ["Dragonsong", "Tales from the Dragonsong War: Dragonsong"]
    },
    {
        "image": "rep9.jpg",
        "hint": "S24",
        "answer": ["Star Wolf", "Venom/Star Wolf", "The Planets: Star Wolf"]
    },
    {
        "image": "rep10.jpg",
        "hint": "F25",
        "answer": "Impeded"
    },
    {
        "image": "rep11.jpg",
        "hint": "F23",
        "answer": ["Tyrian 2000", "Tyrian 2000: The Mega SoundChair Medley"]
    },
    {
        "image": "rep12.jpg",
        "hint": "S17",
        "answer": "Sogno Di Volare"
    },
    {
        "image": "rep13.jpg",
        "hint": "F17",
        "answer": "Witchyworld and Mr. Patch"
    },
    {
        "image": "rep14.jpg",
        "hint": "S24",
        "answer": "Super Mario Kart Medley"
    },
    {
        "image": "rep15.jpg",
        "hint": "S25",
        "answer": ["To Good Friends, and the Future We Make Together",
                    "Chrono Trigger Symphonic Suite: To Good Friends, and the Future We Make Together"]
    },
    {
        "image": "rep16.jpg",
        "hint": "F22",
        "answer": "Hoedown de Chocobo"
    },
    {
        "image": "rep17.jpg",
        "hint": "F25",
        "answer": "Traveler's Theme"
    },
    {
        "image": "rep18.jpg",
        "hint": "F21",
        "answer": "MindMaze"
    },
    {
        "image": "rep19.jpg",
        "hint": "F26",
        "answer": "Herald of Darkness"
    }
]

def record_answered_question(user, question_type, question_id):
    if question_type not in TRACKED_QUESTION_TYPES or not question_id:
        return

    history = get_question_history(user)
    user["question_history"] = history

    if question_id in history:
        history.remove(question_id)

    history.append(question_id)
    del history[:-QUESTION_HISTORY_LIMIT]


def get_question_history(user):
    """Return valid recent question IDs, initializing old/missing data safely."""
    history = user.get("question_history", [])
    if not isinstance(history, list):
        history = []
    return [item for item in history if isinstance(item, str)]


def choose_question(user, candidates):
    """
    candidates: list of dictionaries, each containing a unique 'id'.
    Returns a question not in the recent history, or None if exhausted.
    """
    history = set(get_question_history(user))

    available = [
        question for question in candidates
        if question["id"] not in history
    ]

    # Once every candidate has appeared within the limit, start another cycle.
    if not available:
        available = candidates

    return random.choice(available)


def get_mode(key, mode_index):
    notes = key[3]

    return {
        "tonic": notes[mode_index],
        "mode": MODES[mode_index],
        "notes": notes[mode_index:] + notes[:mode_index],
        "accidentals": key[2]
    }


def get_question_type(user, user_id=None):
    quiz_stats = user.setdefault("quiz_stats", {})

    attempts = quiz_stats.setdefault("attempts", 0)
    correct = quiz_stats.setdefault("correct", 0)

    # Major/minor questions are always available
    question_types = QUESTION_TYPES[0].copy()

    # Unlock mode questions after:
    #   - at least 5 major/minor questions
    #   - at least 80% correct

    if user_id in REP_QUESTION_IDS:
        answered_repertoire = set(get_question_history(user))
        repertoire_ids = {
            f"repertoire:{question['image']}"
            for question in REPERTOIRE_QUESTIONS
        }
        if not repertoire_ids.issubset(answered_repertoire):
            return "repertoire"

    accuracy = correct / attempts if attempts else 0
    if accuracy == 1 and attempts >= 8:
        question_types = QUESTION_TYPES[4].copy()
    elif accuracy == 1 and attempts >= 6:
        question_types = QUESTION_TYPES[3].copy()
    elif accuracy == 1 and attempts >= 4:
        question_types = QUESTION_TYPES[2].copy()
    elif accuracy == 1 and attempts >= 2:
        question_types = QUESTION_TYPES[1].copy()
    elif attempts >= 5:
        if attempts >= 30 and accuracy >= 0.85:
            question_types = QUESTION_TYPES[4].copy()
        elif attempts >= 25 and accuracy >= 0.80:
            question_types = QUESTION_TYPES[3].copy()
        elif attempts >= 20 and accuracy * math.log(attempts, 20) >= 0.90:
            question_types = QUESTION_TYPES[2].copy()
        elif accuracy * math.log(attempts, 5) >= 0.90:
            question_types = QUESTION_TYPES[1].copy()

    return random.choice(question_types)

def generate_question(question_type, user=None):
    """
    Generate a random quiz question.

    Returns:
        question       - question shown to user
        answer         - correct answer
        example        - example !answer command
        question_data  - information about the generated question
    """

    key_index = random.randrange(len(KEYS))
    user = user if user is not None else {}
    key = KEYS[key_index]
    question_data = {
        "key_index": key_index
    }

    major = key[0]
    minor = key[1]
    accidentals = key[2]

    # -------------------------
    # Major / Minor questions
    # -------------------------

    if question_type == "major_minor":
        question = f"What is the relative minor of {major} major?"
        answer = minor
        example = f"!answer Ab or !answer c#"


    elif question_type == "minor_major":
        question = f"What is the relative major of {minor} minor?"
        answer = major
        example = f"!answer Ab or !answer c#"


    elif question_type == "major_accidental":
        question = (
            f"How many "
            f"{'sharps' if accidentals > 0 else 'flats'} "
            f"does {major} major have?"
        )
        answer = str(abs(accidentals))
        example = f"!answer 4"

    elif question_type == "minor_accidental":
        question = (
            f"How many "
            f"{'sharps' if accidentals > 0 else 'flats'} "
            f"does {minor} minor have?"
        )
        answer = str(abs(accidentals))
        example = f"!answer 4"

    elif question_type == "accidental_major":
        if accidentals == 0:
            question = "What major key has 0 accidentals?"
        else:
            accidental_name = "sharps" if accidentals > 0 else "flats"
            question = (
                f"What major key has {abs(accidentals)} "
                f"{accidental_name}?"
            )

        answer = major
        example = f"!answer Ab or !answer c#"


    elif question_type == "accidental_minor":
        if accidentals == 0:
            question = "What minor key has 0 accidentals?"
        else:
            accidental_name = "sharps" if accidentals > 0 else "flats"
            question = (
                f"What minor key has {abs(accidentals)} "
                f"{accidental_name}?"
            )

        answer = minor
        example = f"!answer Ab or !answer c#"


    # -------------------------
    # Mode questions
    # -------------------------

    elif question_type in ["mode_accidental", "accidental_mode"]:

        # Ionian through Locrian
        mode_index = random.randrange(7)

        modes = [
            "Ionian",
            "Dorian",
            "Phrygian",
            "Lydian",
            "Mixolydian",
            "Aeolian",
            "Locrian"
        ]

        mode = modes[mode_index]

        # The mode's tonic is the corresponding degree
        # of the major scale.
        mode_tonic = key[3][mode_index]

        if question_type == "mode_accidental":

            if accidentals == 0:
                question = (
                    f"How many sharps are in "
                    f"{mode_tonic} {mode}?"
                )
            else:
                accidental_name = (
                    "sharps" if accidentals > 0 else "flats"
                )

                question = (
                    f"How many {accidental_name} are in "
                    f"{mode_tonic} {mode}?"
                )

            answer = str(abs(accidentals))
            example = f"!answer 5"

        else:  # accidental_mode

            if accidentals == 0:
                question = (
                    f"Which {mode} scale has 0 flats?"
                )
            else:
                accidental_name = (
                    "sharps" if accidentals > 0 else "flats"
                )

                question = (
                    f"Which {mode} scale has "
                    f"{abs(accidentals)} {accidental_name}?"
                )

            answer = f"{mode_tonic}"
            example = f"!answer Ab or !answer c#"

        question_data = {
            "key_index": key_index,
            "mode_index": mode_index
        }

        return question, answer, example, question_data

    # -------------------------
    # Transpose questions
    # -------------------------   
    elif question_type in ["transpose"]:
        candidates = [
            {"id": f"transpose:{q['image']}", "index": i, "question": q}
            for i, q in enumerate(TRANSPOSE_QUESTIONS)
        ]
        selected = choose_question(user, candidates)
        question_index = selected["index"]
        transpose_question = selected["question"]

        question = "In concert pitch, what chord is this? (See examples for syntax)"
        answer = transpose_question["answer"]
        example = "G7, Dmaj7, Bbmin7, Fdim7, AminM7"

        question_data = {
            "type": "transpose",
            "question_id": selected["id"],
            "index": question_index,
            "attachment": transpose_question["image"]
        }

    # -------------------------
    # Repertoire questions
    # -------------------------   
    elif question_type in ["repertoire"]:
        candidates = [
            {"id": f"repertoire:{q['image']}", "index": i, "question": q}
            for i, q in enumerate(REPERTOIRE_QUESTIONS)
        ]
        selected = choose_question(user, candidates)
        question_index = selected["index"]
        repertoire_question = selected["question"]

        hint = repertoire_question["hint"]
        hint_text = hint.strip().strip("|").strip()
        question = (
            "What WMGSO piece is this? Include movement name if applicable.\n"
            f"Hint: ||{hint_text}||"
        )
        answer = repertoire_question["answer"]
        example = "Dummy!, A Suite in Time: Train Rush"

        question_data = {
            "type": "repertoire",
            "question_id": selected["id"],
            "index": question_index,
            "hint": hint,
            "attachment": repertoire_question["image"]
        }

    elif question_type == "triads":
        triad_qualities = {
            "major": (0, 4, 7),
            "minor": (0, 3, 7),
            "diminished": (0, 3, 6),
            "augmented": (0, 4, 8),
        }
        root_midi = random.randint(60, 71)  # C4 through B4
        quality = random.choice(tuple(triad_qualities))
        chord_tones = [root_midi + offset for offset in triad_qualities[quality]]
        inversion = 0
        voiced_notes = chord_tones

        # Temporarily disabled: randomly select root position or an inversion.
        # inversion = random.randrange(3)
        # voiced_notes = chord_tones[inversion:] + [
        #     note + 12 for note in chord_tones[:inversion]
        # ]

        note_names = [CHROMATIC_NOTES[note % 12] for note in voiced_notes]
        bottom_note = voiced_notes[0]
        bottom_name = CHROMATIC_NOTES[bottom_note % 12]
        question = (
            "Listen to this triad. The bottom note is "
            f"**{bottom_name}**. What are the other two notes, in ascending order?"
        )
        answer = f"{note_names[1]} {note_names[2]}"
        example = "!answer E G [separate notes with a space]"
        question_data = {
            "midi_notes": voiced_notes,
            "quality": quality,
            "inversion": inversion,
        }

    elif question_type == "seventh_chords":
        seventh_qualities = {
            "dominant seventh": (0, 4, 7, 10),
            "major seventh": (0, 4, 7, 11),
            "minor seventh": (0, 3, 7, 10),
            "minor-major seventh": (0, 3, 7, 11),
            "diminished seventh": (0, 3, 6, 9),
        }
        root_midi = random.randint(60, 71)  # C4 through B4
        quality = random.choice(tuple(seventh_qualities))
        chord_tones = [
            root_midi + offset for offset in seventh_qualities[quality]
        ]
        root_name = CHORD_ROOT_NAMES[root_midi % 12]
        spelled_tones = spell_chord(root_name, seventh_qualities[quality])
        inversion = random.randrange(4) if quality in (
            "dominant seventh",
            "major seventh",
            "minor seventh",
        ) else 0
        voiced_notes = chord_tones[inversion:] + [
            note + 12 for note in chord_tones[:inversion]
        ]

        note_names = spelled_tones[inversion:] + spelled_tones[:inversion]
        bottom_name = note_names[0]
        question = (
            "Listen to this seventh chord. The bottom note is "
            f"**{bottom_name}**. What are the other three notes, in ascending order?"
        )
        answer = " ".join(note_names[1:])
        example = "!answer E G Bb [separate notes with spaces]"
        question_data = {
            "midi_notes": voiced_notes,
            "quality": quality,
            "inversion": inversion,
        }

    elif question_type in ("interval_audio", "interval_chord_audio"):
        start_midi = random.randint(55, 79)  # G3 through G5
        semitones, answer = random.choice(INTERVALS)
        start_note = CHROMATIC_NOTES[start_midi % 12]
        start_octave = start_midi // 12 - 1
        question = (
            f"What interval is this?"
        )
        example = "major third, minor seventh, perfect fifth"
        question_data = {
            "start_midi": start_midi,
            "semitones": semitones,
        }


    else:
        raise ValueError(f"Unknown question type: {question_type}")

    return question, answer, example, question_data


def setup_quiz(bot):
    @bot.command()
    async def quiz(ctx):
        user_data, user_sha = get_file(USERS_URL)

        users = user_data.setdefault("users", {})
        user_id = str(ctx.author.id)

        if user_id not in users:
            await ctx.send("Use `!pull` first to initialize your account.")
            return

        user = users[user_id]
        today = today_string()

        # Initialize quiz statistics if they don't exist
        quiz_stats = user.setdefault("quiz_stats", {})
        quiz_stats.setdefault("attempts", 0)
        quiz_stats.setdefault("correct", 0)

        # Check whether the user already has today's quiz
        quiz = user.get("daily_quiz")

        if quiz is not None and quiz.get("date") == today:

            if quiz.get("completed"):
                await ctx.send("✅ You've already completed today's quiz.")
                return

            question = quiz["question"]
            example = quiz["example"]
            question_type = quiz.get("type")

            embed = discord.Embed(
                title="Daily Music Theory Quiz",
                description=(
                    f"{question}\n\n"
                    f"Reply using `!answer <answer>`.\n"
                    f"Examples: {example}"
                )
            )

            # Add the question image when one is attached.
            image_path = quiz.get("question_data", {}).get("attachment")
            if image_path:
                image_url = QUIZ_MEDIA_URL + image_path
                embed.set_image(url=image_url)

            question_data = quiz.get("question_data", {})
            if quiz.get("type") in ("triads", "seventh_chords"):
                await ctx.send(embed=embed, file=make_triad_audio(question_data))
            elif quiz.get("type") in ("interval_audio", "interval_chord_audio"):
                make_audio = (
                    make_interval_chord_audio
                    if quiz.get("type") == "interval_chord_audio"
                    else make_interval_audio
                )
                await ctx.send(embed=embed, file=make_audio(question_data))
            else:
                await ctx.send(embed=embed)
            return

        # Determine which type of question the user is eligible for
        question_type = get_question_type(user, user_id)

        # Generate the question
        question, answer, example, question_data = generate_question(
            question_type, user
        )

        # Store the quiz
        user["daily_quiz"] = {
            "date": today,
            "type": question_type,
            "question": question,
            "answer": answer,
            "example": example,
            "question_data": question_data,
            "completed": False
        }

        update_file(USERS_URL, user_data, user_sha)

        embed = discord.Embed(
            title="Daily Music Theory Quiz",
            description=(
                f"{question}\n\n"
                f"Reply using `!answer <answer>`.\n"
                f"Examples: {example}"
            )
        )

        # Add the question image when one is attached.
        image_path = question_data.get("attachment")
        if image_path:
            image_url = QUIZ_MEDIA_URL + image_path
            embed.set_image(url=image_url)

        if question_type in ("triads", "seventh_chords"):
            await ctx.send(embed=embed, file=make_triad_audio(question_data))
        elif question_type in ("interval_audio", "interval_chord_audio"):
            make_audio = (
                make_interval_chord_audio
                if question_type == "interval_chord_audio"
                else make_interval_audio
            )
            await ctx.send(embed=embed, file=make_audio(question_data))
        else:
            await ctx.send(embed=embed)


    @bot.command()
    async def answer(ctx, *, response):
        user_data, user_sha = get_file(USERS_URL)

        users = user_data.setdefault("users", {})
        user_id = str(ctx.author.id)

        if user_id not in users:
            await ctx.send("Use `!pull` first to initialize your account.")
            return

        user = users[user_id]

        quiz = user.get("daily_quiz")

        if quiz is None or quiz.get("date") != today_string():
            await ctx.send(
                "You don't have today's quiz.\n"
                "Use `!quiz` first."
            )
            return

        if quiz.get("completed"):
            await ctx.send("You've already completed today's quiz.")
            return

        # Initialize quiz statistics
        quiz_stats = user.setdefault("quiz_stats", {})
        quiz_stats.setdefault("attempts", 0)
        quiz_stats.setdefault("correct", 0)

        correct_answer = quiz["answer"]

        if isinstance(correct_answer, list):
            correct_answers = [str(answer).strip().lower() for answer in correct_answer]
            answer_string = " or ".join(correct_answer)
        else:
            correct_answers = [str(correct_answer).strip().lower()]
            answer_string = correct_answer

        user_answer = response.strip().lower()
        if quiz.get("type") in ("triads", "seventh_chords"):
            is_correct = normalize_triad_answer(response) == normalize_triad_answer(correct_answer)
        else:
            is_correct = user_answer in correct_answers

        # Check answer
        quiz_stats["attempts"] += 1
        quiz["completed"] = True
        record_answered_question(
            user,
            quiz.get("type"),
            quiz.get("question_data", {}).get("question_id"),
        )
        if is_correct:
            quiz_stats["correct"] += 1
            user["coins"] = user.get("coins", 0) + 1
            quiz["result"] = "correct"

            update_file(USERS_URL, user_data, user_sha)

            await ctx.send(
                f"Correct!\n"
                f"You earned **1 WMGpeSO**.\n"
                f"You now have {user['coins']}."
            )

        else:
            quiz["result"] = "incorrect"
            update_file(USERS_URL, user_data, user_sha)
            displayed_answer = (
                "[redacted]" if quiz.get("type") == "repertoire"
                else answer_string
            )
            await ctx.send(
                f"Incorrect.\n"
                f"The correct answer was **{displayed_answer}**."
            )

    @bot.command()
    async def correct(ctx, member: discord.Member):
        """Mark a user's latest incorrect daily quiz as correct and award a coin."""
        if ctx.author.id not in ADMIN_IDS:
            await ctx.send("❌ You don't have the red pen")
            return

        async with github_lock:
            user_data, user_sha = get_file(USERS_URL)
            users = user_data.setdefault("users", {})
            target_id = str(member.id)
            user = users.get(target_id)

            if user is None:
                await ctx.send(f"{member.mention} doesn't have an account yet.")
                return

            quiz = user.get("daily_quiz")
            if not quiz or not quiz.get("completed"):
                await ctx.send(f"{member.mention} has no completed quiz to correct.")
                return

            if quiz.get("result") != "incorrect":
                await ctx.send(
                    f"{member.mention}'s latest quiz isn't recorded as incorrect "
                    "or has already been corrected."
                )
                return

            quiz["result"] = "correct"
            quiz["corrected_by"] = str(ctx.author.id)
            record_answered_question(
                user,
                quiz.get("type"),
                quiz.get("question_data", {}).get("question_id"),
            )
            quiz_stats = user.setdefault("quiz_stats", {})
            quiz_stats["correct"] = quiz_stats.get("correct", 0) + 1
            user["coins"] = user.get("coins", 0) + 1
            update_file(USERS_URL, user_data, user_sha)

        await ctx.send(
            f"Marked {member.mention}'s latest quiz attempt correct and awarded "
            f"1 WMGpeSO. They now have {user['coins']}."
        )

