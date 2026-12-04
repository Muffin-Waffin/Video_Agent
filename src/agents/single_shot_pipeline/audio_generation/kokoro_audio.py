from pathlib import Path

from kokoro_mlx import KokoroTTS
import soundfile as sf

def generate_audio(text: str, output_path: str | Path | None = None):
    resolved_path = (
        Path(output_path)
        if output_path is not None
        else Path(__file__).parent / "output" / "output.wav"
    )
    resolved_path.parent.mkdir(parents=True, exist_ok=True)

    with KokoroTTS.from_pretrained() as tts:
        tts.save(
            text,
            str(resolved_path),
            voice="af_heart",
            speed=1.0,
            sample_rate=48000,
        )
    info = sf.info(str(resolved_path))

    print("audio created successfully!")

    return {
        "filename": resolved_path.name,
        "filePath": str(resolved_path),
        "audio_duration": str(info.duration),
    }

