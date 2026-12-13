# Local Open-Source Video Dubbing Engine

A file-based, local-first dubbing pipeline for Apple Silicon macOS. It extracts media, separates vocals, transcribes and translates dialogue, generates per-segment speech, aligns/mixes the audio, and can optionally hand off to a local lip-sync backend.

The orchestration, file formats, FFmpeg stages, timeline checks, and cache are implemented here. Model runners are explicit local command adapters because the model weights and their command-line interfaces are not bundled. The pipeline does not call paid APIs. Ollama is restricted to a loopback URL.

## Requirements

- macOS on Apple Silicon; macOS 26+ for the included Apple Speech helper.
- Python 3.10+ and FFmpeg/ffprobe.
- Demucs v4 and its model weights for Stage 2.
- A local transcription backend (the bundled Swift helper or `whisper.cpp`).
- Ollama with a local model for translation and timing refinement.
- An IndicF5-compatible local command for Stage 5.
- A MuseTalk-compatible local command for optional Stage 7.

The model weights are not downloaded automatically. Review each model and weight license before downloading; the license of a code repository does not necessarily cover its weights.

## Setup

From this directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Install FFmpeg and the local model runners using their upstream installation instructions. For example, install Demucs into the Python environment used by `separation.python`, and place its `htdemucs_ft` weights in the expected local model cache.

Build the native Apple Speech helper on macOS 26+:

```bash
cd native_helpers/apple_stt
swift build -c release
cd ../..
```

The default `config.yaml` command invokes this helper through `swift run` automatically:

```yaml
apple_command:
  - swift
  - run
  - --package-path
  - "{config_dir}/native_helpers/apple_stt"
  - --configuration
  - release
  - apple-stt
  - --input
  - "{input}"
  - --output
  - "{output}"
```

For `whisper.cpp`, set `transcription.whisper_command` to a wrapper or CLI argument array that writes the normalized JSON format below. With `backend: auto`, the configured Apple command is preferred, then the configured Whisper command.

Start Ollama locally and ensure the configured model is available. You can optionally configure a local IndicTrans2 adapter in `translation.command`; Ollama then refines each draft for natural spoken Hindi and the original segment duration. Without that adapter, Ollama performs the translation itself.

## Run

Put the source video at `workspace/input/source.mp4`, then run:

```bash
python run_dub.py --target hi
```

You can also provide a different video path:

```bash
python run_dub.py --input /path/to/video.mp4 --target hi
```

By default the command runs Stages 1-6 and creates an audio-dubbed MP4 at `workspace/06_audio_mix/dubbed_audio_only_hi.mp4`. Set up the adapters below before running the relevant stages. Stage 7 is opt-in:

```bash
python run_dub.py --input /path/to/video.mp4 --target hi --end-stage 7
```

Use `--start-stage N --end-stage N` to re-run one stage after changing its adapter/configuration. Stage manifests include content hashes for inputs, outputs, and stage settings; unchanged stages are skipped. Use `--force` to re-run every selected stage.

## Local adapter contracts

Commands are configured as YAML argument arrays, run without a shell, and may use the listed placeholders. Keep them local; command adapters are responsible for invoking their local model/runtime.

### Transcription (Stage 3)

The command receives `{input}` and `{output}`. It must create a JSON array, or an object with a `segments` array, where each item contains numeric `start`, numeric `end`, and non-empty `text`. `id` is optional and is assigned in order if absent. The bundled Apple helper uses `SpeechAnalyzer` and `SpeechTranscriber` with audio time-range attributes.

Example Whisper wrapper configuration:

```yaml
transcription:
  backend: auto
  apple_command: []
  whisper_command:
    - /absolute/path/to/whisper-json-wrapper
    - --input
    - "{input}"
    - --output
    - "{output}"
```

### Translation (Stage 4)

An optional IndicTrans2 command receives `{input}`, `{output}`, and `{target_language}`. It must write the same segment IDs and timing fields as the source, with an additional non-empty `text_<target>` field (for example, `text_hi`). Ollama then refines each translation for its target language; its endpoint must be loopback (`localhost`, `127.0.0.1`, or `::1`).

### Voice cloning/TTS (Stage 5)

The configured command is run once for each translated segment with `{text}`, `{target_language}`, `{reference_audio}`, `{reference_text}`, and `{output}`. It must create a WAV at `{output}`. The engine selects a reference window from the clean vocal stem and resamples it to mono 24 kHz.

### Lip sync (Stage 7)

The configured command receives `{video}` (silent MP4), `{audio}` (clean dubbed vocals WAV), and `{output}`. It must write a silent lip-synced MP4. The engine then attaches the full dubbed mix and Hindi SRT subtitles as MP4 streams. Set `lipsync.subtitles: attach`.

## Workspace outputs

Each stage writes inspectable files under the configured workspace:

```text
input/         source.mp4 (place your video here; this is the default input)
01_extracted/  video_silent.mp4, audio_44k.wav, audio_16k.wav
02_stems/      vocals_clean.wav, background_music_sfx.wav
03_transcript/ transcript_en.json
04_translation/transcript_<target>.json (transcript_hi.json by default)
05_tts_segments/ref_voice.wav, ref_text.txt, seg_0001.wav, ...
06_audio_mix/  dubbed_vocals_only.wav, dubbed_full_mix.wav,
               subtitles_<target>.srt, dubbed_audio_only_<target>.mp4
07_final/      output_dubbed_<target>.mp4, subtitles_<target>.srt
```

The input and stage directories are created in the repository with `.gitkeep` placeholders. Generated media is ignored by Git, while the folder structure remains. Model weights are also ignored. Transcript timestamps use seconds and each translated segment includes `text_<target>` and `target_duration`.

## Tests

```bash
python -m unittest discover -s tests -v
```
