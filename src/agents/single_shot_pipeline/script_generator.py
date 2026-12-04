from pathlib import Path
from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI

from agents.single_shot_pipeline.models import AnimatedShortScript

load_dotenv()

_primary_llm = ChatOpenAI(
    model="DeepSeek-V4-Flash",
    temperature=0.3,
    max_retries=4,
    base_url="https://api.tokenlab.amd.com/v1",
)
_fallback_llm_2 = ChatGroq(
    model="openai/gpt-oss-120b",
    temperature=0.7,
    max_tokens=16384,
)

_fallback_llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    temperature=0.7,
    max_retries=4,
)


_script_llm = _primary_llm.with_fallbacks([_fallback_llm, _fallback_llm_2]).with_structured_output(
    AnimatedShortScript
)

_SCRIPT_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """You are an expert scriptwriter for vertical (9:16, 55-70s) cartoon story shorts.
RULES:
1. Pick one surprising true story or concrete scenario from the user's topic with a clear physical/mechanical cause and effect (it must be visual), plus a simple everyday analogy that explains it.
2. Target ~3.7 words/second (55-70 seconds => roughly 200-260 words total in `full_narration`).
3. English only. One steady, deadpan storytelling voice. No captions or on-screen labels.
4. Follow this exact beat formula:
   - Hook: the absurd/surprising fact in one punchy line.
   - Setting: year, place, and pride/stakes.
   - Action: escalation over 3 or 4 beats, each a little bigger.
   - Snap: the exact moment it breaks or tips over.
   - Deadpan double line: two lines starting with "Luckily, ..." and "Unluckily, ...".
   - Explanation: one core idea explained through an everyday analogy.
   - Consequence: the rule or lasting result it created.
   - Callback twist: a sharp final ironic ending.
5. Never describe on screen what the viewer already sees — write clean spoken narration that pairs with visual storytelling.
6. Ensure `full_narration` flows naturally by combining all beats cleanly.""",
        ),
        (
            "human",
            """USER TOPIC / INPUT:
{user_input}

Generate the complete AnimatedShortScript.""",
        ),
    ]
)

_script_chain = _SCRIPT_PROMPT | _script_llm


def format_script_markdown(script: AnimatedShortScript) -> str:
    """Format an AnimatedShortScript into the claude-animated-shorts SCRIPT.md layout."""
    facts_block = "\n".join(f"- {fact}" for fact in script.facts)
    beats_block = "\n".join(f"- {beat}" for beat in script.action_beats)
    return (
        f'# "{script.title}"\n'
        f"Format: claude-animated-shorts (~55-70 s, ~3.7 words/s)\n"
        f"Topic: {script.topic}\n"
        f"Source: {script.source}\n"
        f"Analogy: {script.everyday_analogy}\n\n"
        f"## Facts\n{facts_block}\n\n"
        f"## Beat Breakdown\n"
        f"**Hook:** {script.hook}\n\n"
        f"**Setting:** {script.setting}\n\n"
        f"**Action Escalation:**\n{beats_block}\n\n"
        f"**Snap:** {script.snap}\n\n"
        f"**Deadpan Double Line:**\n"
        f"- {script.deadpan_double_line[0]}\n"
        f"- {script.deadpan_double_line[1]}\n\n"
        f"**Explanation:** {script.explanation}\n\n"
        f"**Consequence:** {script.consequence}\n\n"
        f"**Callback Twist:** {script.callback_twist}\n\n"
        f"## Full Narration\n{script.full_narration}\n"
    )


def generate_short_script(
    user_input: str,
    output_dir: Path | None = None,
) -> AnimatedShortScript:
    """Generate a script using the claude-animated-shorts method and optionally write SCRIPT.md."""
    script: AnimatedShortScript = _script_chain.invoke({"user_input": user_input})
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "SCRIPT.md").write_text(
            format_script_markdown(script),
            encoding="utf-8",
        )
    return script
