import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from transcribe import (
    build_srt,
    build_transcript_text,
    format_timecode,
    parse_speaker_names,
    speaker_label,
)


def test_format_timecode_basic():
    assert format_timecode(0) == "00:00:00"
    assert format_timecode(65) == "00:01:05"
    assert format_timecode(3661) == "01:01:01"


def test_format_timecode_across_file_boundary():
    # e.g. start of the second 30-minute file in a concatenated sequence
    assert format_timecode(1800) == "00:30:00"
    assert format_timecode(5410) == "01:30:10"


def test_parse_speaker_names():
    assert parse_speaker_names(None) == {}
    assert parse_speaker_names("") == {}
    assert parse_speaker_names("A=Elliott,B=Guest") == {"A": "Elliott", "B": "Guest"}


def test_parse_speaker_names_invalid():
    with pytest.raises(ValueError):
        parse_speaker_names("A")


def test_speaker_label_falls_back_to_default():
    assert speaker_label("A", {}) == "Speaker A"
    assert speaker_label("A", {"A": "Elliott"}) == "Elliott"


UTTERANCES = [
    {"speaker": "A", "start": 3000, "end": 5000, "text": "Hello, thanks for joining."},
    {"speaker": "B", "start": 5200, "end": 8000, "text": "Thanks for having me."},
    # second source file starts at 30:00 in the concatenated audio
    {"speaker": "A", "start": 1_800_500, "end": 1_803_000, "text": "So, moving on to topic two."},
]


def test_build_transcript_text_includes_timecodes_and_speakers():
    text = build_transcript_text(UTTERANCES)
    assert "[00:00:03] Speaker A: Hello, thanks for joining." in text
    assert "[00:00:05] Speaker B: Thanks for having me." in text
    assert "[00:30:00] Speaker A: So, moving on to topic two." in text


def test_build_transcript_text_with_custom_names():
    text = build_transcript_text(UTTERANCES, {"A": "Elliott", "B": "Guest"})
    assert "Elliott: Hello, thanks for joining." in text
    assert "Guest: Thanks for having me." in text


def test_build_srt_format():
    srt = build_srt(UTTERANCES)
    assert "1\n00:00:03,000 --> 00:00:05,000\nSpeaker A: Hello, thanks for joining." in srt
    assert "3\n00:30:00,500 --> 00:30:03,000\nSpeaker A: So, moving on to topic two." in srt
