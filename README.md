# transcripts

Generate a single speaker-labeled, timecoded transcript from a sequence of
audio files (e.g. several interview recordings that make up one session).

The files are joined in order into one continuous audio stream before
transcription, so speakers are identified consistently (Speaker A, Speaker B,
...) across the entire sequence rather than being re-labeled in each file,
and timecodes run continuously from `00:00:00` at the start of the first file
through to the end of the last one.

Transcription and diarization are done via the [AssemblyAI](https://www.assemblyai.com/)
API (their "Best" speech model + speaker diarization), which is a strong match
for editing-grade transcripts like the ones Descript produces — accurate
punctuation/casing, word-level timestamps, and reliable speaker separation.

## Requirements

- Python 3.10+
- [ffmpeg](https://ffmpeg.org/) on your `PATH` (used to losslessly join the
  audio files and to read their duration)
  - macOS: `brew install ffmpeg`
  - Ubuntu/Debian: `sudo apt install ffmpeg`
- An AssemblyAI API key — sign up at https://www.assemblyai.com/ (free tier
  available; pricing is roughly $0.12–0.27 per audio hour depending on plan,
  so a 2-hour interview session costs well under a dollar)
- Enough free disk space to hold one extra copy of your combined audio while
  it processes (for four 700 MB files, budget ~3 GB of scratch space)

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env   # then edit .env and add your AssemblyAI API key
export ASSEMBLYAI_API_KEY=your_api_key_here   # or export it however you prefer
```

## Usage

```bash
python transcribe.py interview_part1.wav interview_part2.wav interview_part3.wav interview_part4.wav -o transcript.txt
```

Files are transcribed in the order you list them on the command line, so make
sure that matches recording order.

### Naming speakers

By default speakers are labeled "Speaker A", "Speaker B", etc. To use real
names instead:

```bash
python transcribe.py part1.wav part2.wav part3.wav part4.wav \
  -o transcript.txt \
  --speaker-names "A=Elliott,B=Guest Name"
```

### Other options

```bash
python transcribe.py --help
```

- `--speakers N` — hint the expected number of speakers (default 2; use `0`
  to let the model decide on its own)
- `--srt` — also write a `.srt` subtitle file alongside the transcript
- `--json` — also write the raw per-utterance data (speaker, start/end ms,
  text) as JSON, useful if you want to feed the transcript into another tool
- `--keep-audio` — keep the intermediate concatenated `.wav` file instead of
  deleting it after transcription

### Output format

```
[00:00:03] Speaker A: Hello, thanks for joining today.

[00:00:07] Speaker B: Thanks for having me.

[00:32:14] Speaker A: So, moving on to our second topic...
```

Timecodes are `HH:MM:SS` from the start of the combined sequence — so if your
four files are each ~30 minutes, timestamps in the second file will read
`00:3X:XX`, the third `01:0X:XX`, and so on.

## How it works

1. `ffprobe` reads each file's duration (just for the progress message).
2. `ffmpeg`'s concat demuxer joins the files in order. Since they all come
   from the same recorder with the same settings, this is a lossless stream
   copy (no re-encoding, seconds not minutes); if the files ever have
   mismatched formats, it automatically falls back to re-encoding them
   together.
3. The combined file is uploaded to AssemblyAI with `speaker_labels=True` to
   run transcription and diarization together.
4. The returned utterances (each with a speaker tag and start/end timestamp)
   are formatted into the final transcript.

## Running tests

```bash
pip install pytest
pytest
```

The tests cover timecode formatting, speaker-name mapping, and transcript/SRT
formatting — they don't require an API key or network access, since the
audio concatenation and AssemblyAI calls are exercised separately from that
logic (`ffmpeg`-based concatenation was verified manually against real WAV
files; the AssemblyAI call is a thin wrapper around their documented SDK).
