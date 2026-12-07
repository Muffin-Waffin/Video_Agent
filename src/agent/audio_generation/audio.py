from pathlib import Path
from typing import Any, NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph

from agent.audio_generation.elevenlabs_audio import (
    generate_audio as generate_elevenlabs_audio,
    get_elevenlabs_api_key,
)
from agent.audio_generation.word_timings import extract_word_timings


class AudioState(TypedDict):
    script: Any
    narration_text: NotRequired[str]
    output_dir: NotRequired[str]
    fps: NotRequired[int]
    generated_audio_name: NotRequired[str]
    audio_path: NotRequired[str]
    audio_duration: NotRequired[str]
    words_json_path: NotRequired[str]
    word_timings: NotRequired[list[dict[str, Any]]]


def get_audio(state: AudioState):
    text = state.get("narration_text")
    if not text:
        script_obj = state.get("script")
        text = getattr(script_obj, "full_narration", None) or getattr(script_obj, "script", "")

    out_dir = Path(state["output_dir"]) if state.get("output_dir") else None
    audio_out = (out_dir / "voice.wav") if out_dir else None
    words_out = (out_dir / "words.json") if out_dir else None
    fps = int(state.get("fps") or 30)

    if get_elevenlabs_api_key():
        audio = generate_elevenlabs_audio(text, output_path=audio_out)
    else:
        from agent.audio_generation.kokoro_audio import generate_audio as generate_kokoro_audio

        audio = generate_kokoro_audio(text, output_path=audio_out)
    words, words_path = extract_word_timings(
        audio["filePath"],
        output_json_path=words_out,
        fps=fps,
    )

    return {
        "generated_audio_name": audio["filename"],
        "audio_path": audio["filePath"],
        "audio_duration": audio["audio_duration"],
        "words_json_path": str(words_path),
        "word_timings": words,
    }


graph = StateGraph(AudioState)
graph.add_node("generate_audio", get_audio)

graph.add_edge(START, "generate_audio")
graph.add_edge("generate_audio", END)

audio_agent = graph.compile()
    