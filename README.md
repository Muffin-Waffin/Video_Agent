# Single-Shot Video Agent (`single-shot` branch)

Hybrid **Three.js + React/SVG** animated short-video pipeline orchestrated with **LangGraph** (with Human-in-the-Loop shot review), **Kokoro TTS + Faster-Whisper** word timings, **Remotion** rendering, and a **FastAPI** web studio UI.

## Pipeline Flow

1. **Script (`claude-animated-shorts` method):** Generates `SCRIPT.md` with hook, setting, escalating action beats, snap, deadpan double line, everyday analogy, consequence, and callback twist.
2. **Audio & Timings:** Generates `voice.wav` via `kokoro-mlx` and word-level timestamps (`words.json`) via `faster-whisper`, partitioning exact time windows per beat.
3. **Global Config:** Generates `global.conf` (`GlobalConfig` YAML).
4. **Registry:** Generates `registry.json` (`Registry` with canonical character, location, prop, and asset IDs).
5. **Global Characters (`Characters.tsx`):** Gemini generates bespoke, multi-instance-safe SVG character components once per story, reused across all shots.
6. **Shot-by-Shot HITL Loop (`shots/`):**
   - Generates `ShotGenerationSpec` (`shot_XX_spec.json`) with 3D continuity and `crowd_count` support.
   - Generates hybrid Three.js (`@remotion/three`) + React/SVG (`RegistryCharacter` projected with `THREE.PerspectiveCamera`) `shots/shot_XX.tsx`.
   - Renders `shot_XX_still.png` and `shot_XX.mp4` (with sliced beat audio muxed via `ffmpeg`).
   - Pauses at LangGraph `interrupt()` for **Approve / Revise / Finish** review.
7. **Combine & Preview:** Builds `FullVideo.tsx` (`<Series>` + `<Audio>`), concatenates all approved shots with `voice.wav` into `final_video.mp4`, and previews in Remotion Studio.

---

## Prerequisites

- **Python** `>= 3.14` (macOS Apple Silicon recommended for `kokoro-mlx`)
- **Node.js** `>= 18` & `npm`
- **ffmpeg** (`brew install ffmpeg`)
- **API Keys** in `.env` at the repo root:
  ```env
  GEMINI_API_KEY=your_gemini_api_key
  GROQ_API_KEY=your_groq_api_key   # optional fallback
  ```

---

## Setup

### 1. Python dependencies
Using `uv` (recommended):
```bash
uv sync
```
Or using `pip`:
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Remotion / Three.js renderer dependencies
```bash
cd renderer
npm install
cd ..
```

---

## How to Run

### Option A: Web Frontend (Recommended)
Start the FastAPI studio server:
```bash
PYTHONPATH=src .venv/bin/python -m agents.single_shot_pipeline.web.server
```
Open **`http://127.0.0.1:8000`** in your browser to:
- Start new runs and watch stage progress
- Review each rendered shot (`shot_XX.mp4` + `shot_XX_still.png`) with **Approve & Next**, **Revise Shot** (with feedback), or **Finish & Combine Now**
- Inspect `SCRIPT.md`, `global.conf`, and `registry.json`
- Play `final_video.mp4` or launch Remotion Studio (`http://localhost:3000`)

### Option B: CLI (Interactive HITL)
```bash
PYTHONPATH=src .venv/bin/python -m agents.single_shot_pipeline.orchestrator
```

### CLI Options
```bash
PYTHONPATH=src .venv/bin/python -m agents.single_shot_pipeline.orchestrator \
  --topic "How the 1904 Olympic marathon turned into total chaos" \
  --max-shots 3 \
  --auto-approve \
  --no-preview
```
- `--topic`: Story prompt (skips interactive prompt)
- `--max-shots`: Limit the number of shots generated
- `--auto-approve`: Skip HITL review prompts
- `--skip-audio`: Skip Kokoro TTS & Whisper timings
- `--skip-render`: Skip MP4 rendering
- `--no-preview`: Skip launching Remotion Studio at the end
