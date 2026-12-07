from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Literal, NotRequired, TypedDict
from uuid import uuid4

import yaml
from dotenv import load_dotenv

load_dotenv()

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from rich import print

from agent.audio_generation.audio import audio_agent
from agent.audio_generation.word_timings import (
    compute_beat_audio_windows,
    slice_audio_segment,
)
from agent.character_generator import (
    generate_global_characters_tsx,
)
from agent.models import (
    AnimatedShortScript,
    ShotGenerationSpec,
)
from agent.script_generator import (
    format_script_markdown,
    generate_short_script,
)
from agent.shot_renderer import (
    RENDERER_ROOT,
    build_single_shot_tsx,
    combine_all_shots,
    preview_in_remotion,
    render_single_shot,
    slugify_id,
)
from agent.shot_spec_generator import (
    extract_shot_beats,
    generate_single_shot_spec,
)
from agent.global_config import GlobalConfig, generate_config
from agent.registry import Registry, get_registry


class SingleShotPipelineState(TypedDict):
    user_input: str
    story_id_suffix: NotRequired[str]
    max_shots: NotRequired[int | None]
    skip_audio: NotRequired[bool]
    skip_render: NotRequired[bool]
    skip_preview: NotRequired[bool]
    auto_approve: NotRequired[bool]

    story_id: NotRequired[str]
    run_dir: NotRequired[str]

    script: NotRequired[AnimatedShortScript]
    script_markdown: NotRequired[str]
    audio_path: NotRequired[str]
    audio_duration: NotRequired[str]
    words_json_path: NotRequired[str]
    word_timings: NotRequired[list[dict]]
    beat_audio_windows: NotRequired[list[dict]]
    global_config: NotRequired[GlobalConfig]
    registry: NotRequired[Registry]
    characters_tsx_path: NotRequired[str]
    characters_tsc_ok: NotRequired[bool]
    characters_tsc_errors: NotRequired[list[str]]

    shot_beats: NotRequired[list[dict[str, str]]]
    current_shot_idx: NotRequired[int]
    revision_feedback: NotRequired[str | None]
    last_decision: NotRequired[Literal["approve", "revise", "finish"]]

    shot_spec: NotRequired[ShotGenerationSpec]
    previous_shot_spec: NotRequired[ShotGenerationSpec | None]

    comp_id: NotRequired[str]
    story_dir: NotRequired[str]
    tsx_path: NotRequired[str]
    total_frames: NotRequired[int]
    validation_ok: NotRequired[bool]
    validation_errors: NotRequired[list[str]]

    still_path: NotRequired[str]
    mp4_path: NotRequired[str]

    approved_shots: NotRequired[list[dict]]
    full_comp_id: NotRequired[str]
    full_tsx_path: NotRequired[str]
    final_mp4_path: NotRequired[str]
    preview_url: NotRequired[str]


def node_generate_script(state: SingleShotPipelineState) -> dict:
    print("[bold cyan] 1/8 Generating script [/bold cyan]")
    script = generate_short_script(state["user_input"])
    base_story_id = slugify_id(script.title)
    suffix = (state.get("story_id_suffix") or "").strip()
    story_id = f"{base_story_id}_{suffix}" if suffix else base_story_id
    run_dir = RENDERER_ROOT / "out" / story_id / "pipeline"
    run_dir.mkdir(parents=True, exist_ok=True)

    script_md = format_script_markdown(script)
    (run_dir / "SCRIPT.md").write_text(script_md, encoding="utf-8")

    beats = extract_shot_beats(script)
    max_shots = state.get("max_shots")
    if max_shots and max_shots > 0:
        beats = beats[:max_shots]

    print(
        f"[green]Script ready:[/green] {script.title} "
        f"({len(beats)} planned shots) -> {run_dir / 'SCRIPT.md'}"
    )
    return {
        "story_id": story_id,
        "run_dir": str(run_dir),
        "script": script,
        "script_markdown": script_md,
        "shot_beats": beats,
        "current_shot_idx": 0,
        "approved_shots": [],
        "previous_shot_spec": None,
        "revision_feedback": None,
    }


def node_generate_audio(state: SingleShotPipelineState) -> dict:
    if state.get("skip_audio"):
        print("[yellow]Skipping audio generation (--skip-audio).[/yellow]")
        return {}
    print("[bold cyan]2/8 Generating narration audio & word timings (Kokoro + Whisper)...[/bold cyan]")
    audio_res = audio_agent.invoke(
        {
            "script": state["script"],
            "narration_text": state["script"].full_narration,
            "output_dir": state["run_dir"],
            "fps": 30,
        }
    )
    windows = compute_beat_audio_windows(
        shot_beats=state["shot_beats"],
        word_timings=audio_res.get("word_timings", []),
        total_duration_sec=float(audio_res["audio_duration"]),
    )
    print(
        f"[green]Audio ready:[/green] {audio_res['audio_path']} "
        f"(duration={audio_res['audio_duration']}s, words={audio_res['words_json_path']}, windows={len(windows)})"
    )
    return {
        "audio_path": audio_res["audio_path"],
        "audio_duration": audio_res["audio_duration"],
        "words_json_path": audio_res["words_json_path"],
        "word_timings": audio_res.get("word_timings", []),
        "beat_audio_windows": windows,
    }


def node_generate_global_config(state: SingleShotPipelineState) -> dict:
    print("[bold cyan]3/8 Generating GlobalConfig...[/bold cyan]")
    run_dir = Path(state["run_dir"])
    conf_path = run_dir / "global.conf"
    global_config = generate_config(
        script=state["script_markdown"],
        output_path=conf_path,
    )
    print(f"[green]GlobalConfig saved:[/green] {conf_path}")
    return {"global_config": global_config}


def node_generate_registry(state: SingleShotPipelineState) -> dict:
    print("[bold cyan]4/8 Generating Registry...[/bold cyan]")
    run_dir = Path(state["run_dir"])
    reg_path = run_dir / "registry.json"
    conf_yaml = yaml.safe_dump(
        state["global_config"].model_dump(mode="json"),
        sort_keys=False,
        allow_unicode=True,
    )
    registry = get_registry(
        script=state["script_markdown"],
        conf=conf_yaml,
        ref=state["script"].source,
        output_path=reg_path,
    )
    print(
        f"[green]Registry saved:[/green] {reg_path} "
        f"({len(registry.characters)} chars, {len(registry.locations)} locs, {len(registry.props)} props)"
    )
    return {"registry": registry}


def node_generate_characters(state: SingleShotPipelineState) -> dict:
    print("[bold cyan]5/8 Generating global Characters.tsx from Registry (Gemini)...[/bold cyan]")
    char_info = generate_global_characters_tsx(
        story_id=state["story_id"],
        global_config=state["global_config"],
        registry=state["registry"],
    )
    print(
        f"[green]Characters.tsx saved:[/green] {char_info['characters_tsx_path']} "
        f"(chars={char_info['character_ids']}, tsc_ok={char_info['characters_tsc_ok']})"
    )
    return char_info


def node_generate_shot_spec(state: SingleShotPipelineState) -> dict:
    idx = state["current_shot_idx"]
    shot_num = idx + 1
    beats = state["shot_beats"]
    beat = beats[idx]

    print(
        f"[bold cyan]6/8 Generating Shot {shot_num}/{len(beats)} "
        f"({beat['beat_name']})...[/bold cyan]"
    )
    shots_out_dir = Path(state["run_dir"]) / "shots"
    spec_path = shots_out_dir / f"shot_{shot_num:02d}_spec.json"

    windows = state.get("beat_audio_windows") or []
    win = windows[idx] if idx < len(windows) else {}

    shot_spec = generate_single_shot_spec(
        script=state["script"],
        global_config=state["global_config"],
        registry=state["registry"],
        target_beat=beat["beat_name"],
        shot_index=shot_num,
        beat_narration=beat["narration"],
        previous_shot_spec=state.get("previous_shot_spec"),
        revision_feedback=state.get("revision_feedback"),
        spec_path=spec_path,
        target_duration_sec=win.get("duration_sec"),
        beat_word_timings=win.get("words"),
    )
    print(
        f"[green]Shot {shot_num} spec saved:[/green] {spec_path} "
        f"(duration={shot_spec.duration_sec}s, entities={len(shot_spec.entities)}, props={len(shot_spec.props)})"
    )
    return {
        "shot_spec": shot_spec,
        "revision_feedback": None,
    }


def node_build_single_shot(state: SingleShotPipelineState) -> dict:
    shot_num = state["current_shot_idx"] + 1
    print(f"[bold cyan]7/8 Building Remotion shots/shot_{shot_num:02d}.tsx...[/bold cyan]")
    build_info = build_single_shot_tsx(
        story_id=state["story_id"],
        shot_spec=state["shot_spec"],
        global_config=state["global_config"],
        registry=state["registry"],
        shot_index=shot_num,
    )
    print(
        f"[green]TSX built:[/green] {build_info['tsx_path']} "
        f"(comp_id={build_info['comp_id']}, tsc_ok={build_info['validation_ok']})"
    )
    return build_info


def node_render_single_shot(state: SingleShotPipelineState) -> dict:
    if state.get("skip_render"):
        print("[yellow]Skipping Remotion render (--skip-render).[/yellow]")
        return {"still_path": "", "mp4_path": ""}

    idx = state["current_shot_idx"]
    shot_num = idx + 1
    shot_audio_path: str | None = None
    windows = state.get("beat_audio_windows") or []
    if state.get("audio_path") and Path(state["audio_path"]).exists() and idx < len(windows):
        win = windows[idx]
        sliced = slice_audio_segment(
            source_wav=state["audio_path"],
            output_wav=Path(state["run_dir"]) / "shots" / f"shot_{shot_num:02d}.wav",
            start_sec=float(win["start_sec"]),
            end_sec=float(win["end_sec"]),
        )
        shot_audio_path = str(sliced)

    print(f"[bold cyan]Rendering Shot {shot_num} in Remotion...[/bold cyan]")
    render_info = render_single_shot(
        story_id=state["story_id"],
        comp_id=state["comp_id"],
        total_frames=state["total_frames"],
        shot_index=shot_num,
        shot_audio_path=shot_audio_path,
    )
    print(f"[green]Rendered Shot {shot_num} MP4:[/green] {render_info['mp4_path']}")
    print(f"[green]Rendered Shot {shot_num} Still:[/green] {render_info['still_path']}")
    return render_info


def node_hitl_review_shot(state: SingleShotPipelineState) -> dict:
    idx = state["current_shot_idx"]
    shot_num = idx + 1
    beats = state["shot_beats"]
    beat = beats[idx]

    if state.get("auto_approve"):
        decision = "approve"
        feedback = None
        print(f"[yellow]Auto-approved Shot {shot_num}/{len(beats)} ({beat['beat_name']}).[/yellow]")
    else:
        response = interrupt(
            {
                "shot_index": shot_num,
                "total_shots": len(beats),
                "beat_name": beat["beat_name"],
                "narration": beat["narration"],
                "comp_id": state["comp_id"],
                "still_path": state.get("still_path", ""),
                "mp4_path": state.get("mp4_path", ""),
                "tsx_path": state.get("tsx_path", ""),
            }
        )
        decision = (response or {}).get("decision", "approve")
        feedback = (response or {}).get("feedback")

    if decision == "revise":
        return {
            "last_decision": "revise",
            "revision_feedback": feedback or "Improve visual clarity and timing.",
        }

    approved_shots = list(state.get("approved_shots") or [])
    approved_shots.append(
        {
            "shot_index": shot_num,
            "beat_name": beat["beat_name"],
            "comp_id": state["comp_id"],
            "tsx_path": state.get("tsx_path", ""),
            "mp4_path": state.get("mp4_path", ""),
            "still_path": state.get("still_path", ""),
            "total_frames": state["total_frames"],
        }
    )

    if decision == "finish":
        return {
            "approved_shots": approved_shots,
            "previous_shot_spec": state["shot_spec"],
            "last_decision": "finish",
        }

    return {
        "approved_shots": approved_shots,
        "previous_shot_spec": state["shot_spec"],
        "current_shot_idx": idx + 1,
        "last_decision": "approve",
    }


def route_after_hitl(state: SingleShotPipelineState) -> str:
    decision = state.get("last_decision", "approve")
    if decision == "revise":
        return "generate_shot_spec"
    if decision == "finish":
        return "combine_shots"
    if state["current_shot_idx"] < len(state["shot_beats"]):
        return "generate_shot_spec"
    return "combine_shots"


def node_combine_shots(state: SingleShotPipelineState) -> dict:
    approved = state.get("approved_shots") or []
    print(f"[bold cyan]8/8 Combining {len(approved)} approved shots into FullVideo...[/bold cyan]")
    combined = combine_all_shots(
        story_id=state["story_id"],
        approved_shots=approved,
        global_config=state["global_config"],
        audio_path=state.get("audio_path"),
    )
    print(f"[green]FullVideo.tsx created:[/green] {combined['full_tsx_path']} (comp_id={combined['full_comp_id']})")
    if combined.get("final_mp4_path"):
        print(f"[bold green]Final combined MP4:[/bold green] {combined['final_mp4_path']}")
    return combined


def node_preview_in_remotion(state: SingleShotPipelineState) -> dict:
    if state.get("skip_preview"):
        print("[yellow]Skipping Remotion Studio launch (--no-preview).[/yellow]")
        return {"preview_url": "skipped"}
    print(
        f"[bold green]Launching Remotion Studio to preview '{state.get('full_comp_id')}'...[/bold green]"
    )
    url = preview_in_remotion()
    return {"preview_url": url}


def _build_checkpointer():
    db_url = (os.getenv("DATABASE_URL") or "").strip()
    if db_url:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg_pool import ConnectionPool

        if db_url.startswith("postgres://"):
            db_url = "postgresql://" + db_url[len("postgres://") :]
        pool = ConnectionPool(
            conninfo=db_url,
            max_size=10,
            kwargs={"autocommit": True, "prepare_threshold": 0},
        )
        checkpointer = PostgresSaver(pool)
        checkpointer.setup()
        return checkpointer
    return MemorySaver()


def build_pipeline():
    graph = StateGraph(SingleShotPipelineState)
    graph.add_node("generate_script", node_generate_script)
    graph.add_node("generate_audio", node_generate_audio)
    graph.add_node("generate_global_config", node_generate_global_config)
    graph.add_node("generate_registry", node_generate_registry)
    graph.add_node("generate_characters", node_generate_characters)
    graph.add_node("generate_shot_spec", node_generate_shot_spec)
    graph.add_node("build_shot", node_build_single_shot)
    graph.add_node("render_shot", node_render_single_shot)
    graph.add_node("hitl_review_shot", node_hitl_review_shot)
    graph.add_node("combine_shots", node_combine_shots)
    graph.add_node("preview_shot", node_preview_in_remotion)

    graph.add_edge(START, "generate_script")
    graph.add_edge("generate_script", "generate_audio")
    graph.add_edge("generate_audio", "generate_global_config")
    graph.add_edge("generate_global_config", "generate_registry")
    graph.add_edge("generate_registry", "generate_characters")
    graph.add_edge("generate_characters", "generate_shot_spec")
    graph.add_edge("generate_shot_spec", "build_shot")
    graph.add_edge("build_shot", "render_shot")
    graph.add_edge("render_shot", "hitl_review_shot")
    graph.add_conditional_edges(
        "hitl_review_shot",
        route_after_hitl,
        {
            "generate_shot_spec": "generate_shot_spec",
            "combine_shots": "combine_shots",
        },
    )
    graph.add_edge("combine_shots", "preview_shot")
    graph.add_edge("preview_shot", END)

    return graph.compile(checkpointer=_build_checkpointer())


pipeline_app = build_pipeline()


def main():
    parser = argparse.ArgumentParser(
        description="Run the standalone HITL multi-shot Remotion pipeline."
    )
    parser.add_argument("--topic", type=str, help="User topic or story prompt.")
    parser.add_argument(
        "--max-shots",
        type=int,
        default=None,
        help="Optional limit on number of shots to generate.",
    )
    parser.add_argument(
        "--skip-audio",
        action="store_true",
        help="Skip narration audio generation.",
    )
    parser.add_argument(
        "--skip-render",
        action="store_true",
        help="Skip MP4 rendering.",
    )
    parser.add_argument(
        "--no-preview",
        action="store_true",
        help="Skip launching Remotion Studio.",
    )
    parser.add_argument(
        "--auto-approve",
        action="store_true",
        help="Auto-approve all shots without HITL prompts.",
    )
    args = parser.parse_args()

    user_input = args.topic or input("Enter your video topic / idea: ").strip()
    if not user_input:
        raise ValueError("Topic cannot be empty.")

    config = {"configurable": {"thread_id": str(uuid4())}}
    result = pipeline_app.invoke(
        {
            "user_input": user_input,
            "max_shots": args.max_shots,
            "skip_audio": args.skip_audio,
            "skip_render": args.skip_render,
            "skip_preview": args.no_preview,
            "auto_approve": args.auto_approve,
        },
        config=config,
    )

    while "__interrupt__" in result:
        info = result["__interrupt__"][0].value
        print("\n[bold yellow]=== HITL Shot Review ===[/bold yellow]")
        print(f"Shot {info['shot_index']}/{info['total_shots']} ({info['beat_name']})")
        print(f"Narration: {info['narration']}")
        print(f"Composition ID: {info['comp_id']}")
        if info.get("still_path"):
            print(f"Still: {info['still_path']}")
        if info.get("mp4_path"):
            print(f"MP4: {info['mp4_path']}")

        choice = input(
            "\nApprove shot? [y=approve & next / r=revise / f=finish & combine now]: "
        ).strip().lower()

        if choice in ("r", "revise"):
            feedback = input("Enter revision feedback: ").strip()
            resume_payload = {"decision": "revise", "feedback": feedback}
        elif choice in ("f", "finish"):
            resume_payload = {"decision": "finish"}
        else:
            resume_payload = {"decision": "approve"}

        result = pipeline_app.invoke(Command(resume=resume_payload), config=config)

    print("\n[bold green]Pipeline finished![/bold green]")
    print(f"Story ID: {result.get('story_id')}")
    print(f"Approved shots: {len(result.get('approved_shots', []))}")
    print(f"Full Composition ID: {result.get('full_comp_id')}")
    if result.get("final_mp4_path"):
        print(f"Final Video MP4: {result.get('final_mp4_path')}")


if __name__ == "__main__":
    main()
