#!/usr/bin/env python3
"""Generate a single speaker-labeled, timecoded transcript from a sequence of audio files.

The input files are concatenated (in the order given) into one continuous
audio stream before transcription, so speaker labels (Speaker A, Speaker B, ...)
stay consistent across the whole sequence instead of resetting per file.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import assemblyai as aai


def get_audio_duration(path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def concatenate_audio(files: list[Path], output_path: Path) -> Path:
    """Concatenate audio files in order. Tries a lossless stream copy first
    (fast, no quality loss, works when all files share the same codec/format,
    which is the case for a sequence of recordings from the same device), and
    falls back to re-encoding if the files aren't stream-copy compatible.
    """
    list_file = output_path.with_suffix(".files.txt")
    with open(list_file, "w") as f:
        for file in files:
            escaped = str(file.resolve()).replace("'", r"'\''")
            f.write(f"file '{escaped}'\n")

    try:
        copy_result = subprocess.run(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                "-i", str(list_file), "-c", "copy", str(output_path),
            ],
            capture_output=True, text=True,
        )
        if copy_result.returncode != 0:
            print("Stream copy concat failed, re-encoding instead...", file=sys.stderr)
            reencode_result = subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                    "-i", str(list_file), str(output_path),
                ],
                capture_output=True, text=True,
            )
            if reencode_result.returncode != 0:
                raise RuntimeError(f"ffmpeg concat failed:\n{reencode_result.stderr}")
    finally:
        list_file.unlink(missing_ok=True)

    return output_path


def format_timecode(seconds: float) -> str:
    total_seconds = round(seconds)
    hours, rem = divmod(total_seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def parse_speaker_names(mapping: str | None) -> dict[str, str]:
    names: dict[str, str] = {}
    if not mapping:
        return names
    for pair in mapping.split(","):
        key, _, value = pair.partition("=")
        if not value:
            raise ValueError(f"Invalid --speaker-names entry: {pair!r}, expected format A=Name")
        names[key.strip()] = value.strip()
    return names


def speaker_label(speaker: str, speaker_names: dict[str, str]) -> str:
    return speaker_names.get(speaker, f"Speaker {speaker}")


def build_transcript_text(utterances: list[dict], speaker_names: dict[str, str] | None = None) -> str:
    speaker_names = speaker_names or {}
    lines = []
    for utt in utterances:
        label = speaker_label(utt["speaker"], speaker_names)
        timecode = format_timecode(utt["start"] / 1000)
        lines.append(f"[{timecode}] {label}: {utt['text']}")
    return "\n\n".join(lines) + "\n"


def build_srt(utterances: list[dict], speaker_names: dict[str, str] | None = None) -> str:
    speaker_names = speaker_names or {}

    def srt_time(ms: float) -> str:
        ms = round(ms)
        hours, rem = divmod(ms, 3_600_000)
        minutes, rem = divmod(rem, 60_000)
        secs, msec = divmod(rem, 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{msec:03d}"

    lines = []
    for i, utt in enumerate(utterances, start=1):
        label = speaker_label(utt["speaker"], speaker_names)
        lines.append(str(i))
        lines.append(f"{srt_time(utt['start'])} --> {srt_time(utt['end'])}")
        lines.append(f"{label}: {utt['text']}")
        lines.append("")
    return "\n".join(lines) + "\n"


def transcribe_audio(audio_path: Path, api_key: str, speakers_expected: int | None) -> aai.Transcript:
    aai.settings.api_key = api_key
    config = aai.TranscriptionConfig(
        speaker_labels=True,
        speakers_expected=speakers_expected,
        punctuate=True,
        format_text=True,
    )
    transcriber = aai.Transcriber()
    transcript = transcriber.transcribe(str(audio_path), config=config)
    if transcript.status == aai.TranscriptStatus.error:
        raise RuntimeError(f"Transcription failed: {transcript.error}")
    return transcript


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio_files", nargs="+", type=Path, help="Audio files, in chronological order")
    parser.add_argument("-o", "--output", type=Path, default=Path("transcript.txt"), help="Output transcript path")
    parser.add_argument("--speakers", type=int, default=2, help="Expected number of speakers (0 = let the model decide)")
    parser.add_argument("--speaker-names", type=str, default=None, help="Rename speakers, e.g. 'A=Elliott,B=Guest'")
    parser.add_argument("--srt", action="store_true", help="Also write an .srt subtitle file")
    parser.add_argument("--json", action="store_true", help="Also write the raw utterance data as JSON")
    parser.add_argument("--keep-audio", action="store_true", help="Keep the intermediate concatenated audio file")
    parser.add_argument("--api-key", default=os.environ.get("ASSEMBLYAI_API_KEY"), help="AssemblyAI API key (or set ASSEMBLYAI_API_KEY)")
    args = parser.parse_args()

    if not args.api_key:
        sys.exit("Error: set the ASSEMBLYAI_API_KEY environment variable or pass --api-key")

    for f in args.audio_files:
        if not f.exists():
            sys.exit(f"Error: file not found: {f}")

    try:
        speaker_names = parse_speaker_names(args.speaker_names)
    except ValueError as e:
        sys.exit(f"Error: {e}")

    total_duration = sum(get_audio_duration(f) for f in args.audio_files)
    print(f"Total audio duration: {format_timecode(total_duration)} across {len(args.audio_files)} file(s)")

    with tempfile.TemporaryDirectory() as tmp:
        concat_path = args.output.with_suffix(".combined.wav") if args.keep_audio else Path(tmp) / "combined.wav"
        print("Concatenating audio files...")
        concatenate_audio(args.audio_files, concat_path)

        print("Uploading and transcribing (this can take a while for long audio)...")
        speakers_expected = args.speakers if args.speakers > 0 else None
        transcript = transcribe_audio(concat_path, args.api_key, speakers_expected)

    utterances = [
        {"speaker": u.speaker, "start": u.start, "end": u.end, "text": u.text}
        for u in transcript.utterances
    ]

    args.output.write_text(build_transcript_text(utterances, speaker_names))
    print(f"Wrote transcript to {args.output}")

    if args.srt:
        srt_path = args.output.with_suffix(".srt")
        srt_path.write_text(build_srt(utterances, speaker_names))
        print(f"Wrote SRT to {srt_path}")

    if args.json:
        json_path = args.output.with_suffix(".json")
        json_path.write_text(json.dumps(utterances, indent=2))
        print(f"Wrote JSON to {json_path}")


if __name__ == "__main__":
    main()
