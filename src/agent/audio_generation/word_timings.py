from __future__ import annotations

import json
import re
import subprocess
import threading
from pathlib import Path
from typing import Any

import av
import numpy as np
from faster_whisper import WhisperModel

_MODEL: WhisperModel | None = None
_WHISPER_LOCK = threading.Lock()


def _decode_audio_16k_mono(audio_file: Path) -> np.ndarray:
    """Decode audio to 16kHz mono float32 without passing unsupported metadata_errors to PyAV."""
    with av.open(str(audio_file), mode="r") as container:
        resampler = av.AudioResampler(format="fltp", layout="mono", rate=16000)
        chunks: list[np.ndarray] = []
        for frame in container.decode(audio=0):
            for resampled in resampler.resample(frame):
                chunks.append(resampled.to_ndarray()[0])
        for resampled in resampler.resample(None):
            chunks.append(resampled.to_ndarray()[0])
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32)


def _get_model() -> WhisperModel:
    global _MODEL
    if _MODEL is None:
        _MODEL = WhisperModel("base", device="cpu", compute_type="int8")
    return _MODEL


def extract_word_timings(
    audio_path: str | Path,
    output_json_path: str | Path | None = None,
    fps: int = 30,
) -> tuple[list[dict[str, Any]], Path]:
    """Transcribe audio_path with faster-whisper and write word-level timings to words.json."""
    audio_file = Path(audio_path)
    out_path = Path(output_json_path) if output_json_path else audio_file.with_name("words.json")

    audio_array = _decode_audio_16k_mono(audio_file)
    with _WHISPER_LOCK:
        model = _get_model()
        segments, _ = model.transcribe(audio_array, word_timestamps=True)
        segments_list = list(segments)

    words: list[dict[str, Any]] = []
    for seg in segments_list:
        if not seg.words:
            continue
        for w in seg.words:
            start = round(float(w.start), 3)
            end = round(float(w.end), 3)
            words.append(
                {
                    "word": w.word.strip(),
                    "start": start,
                    "end": end,
                    "start_frame": int(round(start * fps)),
                    "end_frame": int(round(end * fps)),
                }
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(words, indent=2), encoding="utf-8")
    return words, out_path


def compute_beat_audio_windows(
    shot_beats: list[dict[str, str]],
    word_timings: list[dict[str, Any]],
    total_duration_sec: float,
) -> list[dict[str, Any]]:
    """Partition total audio duration across shot_beats using word_timings (with proportional fallback)."""
    if not shot_beats:
        return []

    beat_word_counts = [
        max(1, len(re.findall(r"[A-Za-z0-9']+", b.get("narration", ""))))
        for b in shot_beats
    ]
    total_beat_words = sum(beat_word_counts)

    windows: list[dict[str, Any]] = []
    cursor_sec = 0.0
    word_idx = 0
    num_timed = len(word_timings)

    for idx, beat in enumerate(shot_beats):
        is_last = idx == len(shot_beats) - 1
        if is_last:
            end_sec = total_duration_sec
        elif num_timed >= total_beat_words * 0.5 and word_idx < num_timed:
            target_count = max(1, round((beat_word_counts[idx] / total_beat_words) * num_timed))
            end_word_idx = min(num_timed - 1, word_idx + target_count - 1)
            end_sec = float(word_timings[end_word_idx]["end"])
            word_idx = end_word_idx + 1
        else:
            frac = beat_word_counts[idx] / max(1, total_beat_words)
            end_sec = min(total_duration_sec, cursor_sec + frac * total_duration_sec)

        end_sec = max(cursor_sec + 1.0, min(total_duration_sec, end_sec))
        beat_words = [
            w for w in word_timings
            if float(w.get("start", 0)) >= cursor_sec - 0.05
            and float(w.get("end", 0)) <= end_sec + 0.05
        ]
        windows.append(
            {
                "beat_name": beat["beat_name"],
                "start_sec": round(cursor_sec, 3),
                "end_sec": round(end_sec, 3),
                "duration_sec": round(max(1.0, end_sec - cursor_sec), 3),
                "words": beat_words,
            }
        )
        cursor_sec = end_sec

    return windows


def slice_audio_segment(
    source_wav: str | Path,
    output_wav: str | Path,
    start_sec: float,
    end_sec: float,
) -> Path:
    """Slice a WAV segment from source_wav between start_sec and end_sec using ffmpeg."""
    out = Path(output_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    duration = max(0.5, end_sec - start_sec)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-t",
            f"{duration:.3f}",
            "-i",
            str(source_wav),
            "-c",
            "copy",
            str(out),
        ],
        check=True,
        capture_output=True,
    )
    return out
