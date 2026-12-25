import json, os, sys, time
import asyncio
from src.config import settings
# NOTE: stage modules (pydub/faster-whisper/moviepy) are imported lazily inside
# the functions that use them — WHY: heavy/native deps unavailable on some
# interpreters (e.g. pyaudioop/av on Python 3.15) must not block --once, the
# dashboard, or tests from even starting. Missing dep = one stage logs, not a crash.

STATE_FILE = "data/dashboard_state.json"

def load_dashboard_state():
    """Validated dashboard state; ANY error (missing/corrupt/out-of-range)
    falls back to defaults so a bad UI write can never break the loop."""
    from src.config import DashboardState
    try: return DashboardState(**json.load(open(STATE_FILE)))
    except Exception: return DashboardState()

def load_comedy_threshold(default: float = 7.0) -> float:
    return load_dashboard_state().threshold

STAGES = ("ingestion", "distiller", "scriptwriter", "renderer", "publisher")
def parse_stage_health(log_text: str) -> dict:
    """Last-cycle health per stage from pipeline.log. WHY in main: pure and
    unit-testable without importing Streamlit; the dashboard only renders it.
    Values: 'ok' (cycle completed / stage passed), 'fail', 'skip', 'unknown'."""
    health = {s: "unknown" for s in STAGES}
    current = {}
    for line in log_text.splitlines():
        if "Starting Pipeline Iteration" in line: current = {}
        elif "[STAGE-FAIL]" in line:
            for s in STAGES:
                if s in line: current[s] = "fail"
        elif "[STAGE-SKIP]" in line:
            for s in STAGES:
                if s in line: current[s] = "skip"
        elif "Pipeline Iteration Complete" in line:
            health = {s: current.get(s, "ok") for s in STAGES}
        elif "No high-value topics" in line:
            health = {**{s: "unknown" for s in STAGES}, "distiller": "ok"}
    if current and health["distiller"] == "unknown": health.update(current)
    return health

def parse_render_progress(log_text: str) -> dict:
    """Live renderer progress from [RENDER] lines in pipeline.log.
    Returns last render lines plus TTS done/total for a progress bar."""
    import re
    lines = [l for l in log_text.splitlines() if "[RENDER]" in l]
    done = total = None
    for l in lines:
        m = re.search(r"TTS line (\d+)/(\d+)", l)
        if m: done, total = int(m.group(1)), int(m.group(2))
    return {"lines": lines[-8:], "done": done, "total": total}

def load_platforms():
    """Dashboard Publisher toggles persisted as state['platforms']; None = all."""
    return load_dashboard_state().platforms or None

LOG_FILE = "data/pipeline.log"
MAX_LOG_BYTES = 1_000_000
KEEP_TAIL_LINES = 2000

def maybe_rotate_log():
    """Truncate an oversized pipeline.log to its tail so the disk never fills.
    WHY here: every cycle entry (--once, tray, dashboard) funnels through
    run_pipeline_iteration, so one guard covers all writers."""
    try:
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > MAX_LOG_BYTES:
            with open(LOG_FILE, errors="ignore") as f: lines = f.read().splitlines()
            tail = lines[-KEEP_TAIL_LINES:]
            with open(LOG_FILE, "w") as f:
                f.write(f"--- log rotated ({len(lines)} lines kept {len(tail)}) ---\n" + "\n".join(tail) + "\n")
    except Exception: pass

def load_recent_chunks(default: int = 50) -> int:
    """Dashboard Distiller window; invalid state falls back to default."""
    try: return load_dashboard_state().recent_chunks
    except Exception: return default

VIDEO_SIZES = {"1080x1920 (vertical)": (1080, 1920), "1920x1080": (1920, 1080), "1080x1080": (1080, 1080)}

def load_video_dims(default: tuple = (1080, 1920)) -> tuple:
    """Dashboard Renderer size mapped to (width, height)."""
    try: return VIDEO_SIZES[load_dashboard_state().video_size]
    except Exception: return default

def load_burn_subtitles(default: bool = True) -> bool:
    try: return load_dashboard_state().burn_subtitles
    except Exception: return default

def load_cycle_hours(default: int = 1) -> int:
    """Dashboard Controls interval; the pipeline loop sleeps this long."""
    try:
        h = load_dashboard_state().cycle_hours
        return h if h in (1, 6, 12, 24) else default
    except Exception: return default

def load_auto(default: bool = True) -> bool:
    """Dashboard auto-cycle toggle; False = one iteration, manual cycles only."""
    try: return load_dashboard_state().auto
    except Exception: return default

def load_episode_template(default: str = "standard") -> str:
    """Dashboard Scriptwriter template; the generator prompt structure."""
    try:
        t = load_dashboard_state().episode_template
        return t if t in ("standard", "cold-open", "bottle", "clip-show") else default
    except Exception: return default

def load_bible_path(default: str = "") -> str:
    """Per-show bible path: UI-saved state wins, else env CHARACTER_BIBLE_PATH.
    WHY here: the dashboard Save persists to state, and the background
    pipeline must honor it without changing the validator's env-only contract."""
    try:
        s = load_dashboard_state().bible_path
        if s: return s
    except Exception: pass
    try:
        from src.config import settings
        if getattr(settings, "CHARACTER_BIBLE_PATH", ""): return settings.CHARACTER_BIBLE_PATH
    except Exception: pass
    return default


async def run_pipeline_iteration():
    """
    Runs a single full loop of the pipeline based on existing transcript chunks.
    In a real 24/7 system, this might be triggered by a cron job or an event bus
    whenever enough chunks are collected.
    """
    print("--- Starting Pipeline Iteration ---")
    maybe_rotate_log()
    # Ingest-to-transcribe continuity: chunked WAVs waiting in the processing
    # dir get transcribed before distillation, so the loop is listen → chunk
    # → transcribe → distill instead of consuming only pre-existing
    # transcripts. Best-effort: missing whisper deps or an empty dir logs a
    # skip and never breaks the 24/7 cycle.
    try:
        from src.ingestion.transcriber import process_directory
        process_directory()
    except Exception as e:
        print(f"[STAGE-SKIP] ingestion-transcribe: {type(e).__name__}: {e}")
    # WHY per-stage guards: one missing native dep or API key must degrade to a
    # logged skip, never kill the 24/7 loop. Dependents log [STAGE-SKIP].
    def fail(stage, e): print(f"[STAGE-FAIL] {stage}: {type(e).__name__}: {e}")
    transcripts_file = os.path.join(settings.TRANSCRIPT_STORAGE_DIR, "transcripts.jsonl")

    # 3. Topic Analysis & Distillation (1&2 ingestion/transcription run continuously)
    try:
        from src.distiller.topic_extractor import TopicExtractor
        extractor = TopicExtractor(comedy_threshold=load_comedy_threshold())
        chunks = extractor.read_recent_chunks(transcripts_file, limit=load_recent_chunks())
        topics = extractor.extract_topics(chunks)
    except Exception as e: fail("distiller", e); return
    if not topics: print("No high-value topics found this iteration."); return
    print(f"Extracted {len(topics)} viable topics.")
    top_topic = sorted(topics, key=lambda x: x.comedy_score, reverse=True)[0]

    # 4. Script & Lore Generation
    try:
        from src.scriptwriter.script_generator import ScriptGenerator
        script = ScriptGenerator(character_bible_path=load_bible_path() or None, episode_template=load_episode_template()).generate_script(top_topic)
    except Exception as e: fail("scriptwriter", e); return
    if not script: print("Script generation failed."); return
    print(f"Script Generated: {script.title}")

    # 5. Audio/Visual Render Engine
    try:
        from src.renderer.tts_engine import TTSEngine
        from src.renderer.video_composer import VideoComposer
        width, height = load_video_dims()
        episode = VideoComposer(width=width, height=height, burn_subtitles=load_burn_subtitles()).compose_episode(script, await TTSEngine().generate_scene_audio(script))
    except Exception as e: fail("renderer", e); print("[STAGE-SKIP] publisher: no rendered episode"); return
    print(f"Video Rendered: {episode.video_path} (Duration: {episode.duration_seconds}s)")

    # 6. Multi-Platform Publisher
    try:
        from src.publisher.social_uploader import SocialUploader
        SocialUploader().publish_all(script, episode, platforms=load_platforms())
    except Exception as e: fail("publisher", e); return
    print("--- Pipeline Iteration Complete ---")

def main():
    """
    Main entry point for Docker/background execution.
    """
    import threading
    from src.ingestion.audio_receiver import start_listening

    # Start audio listener in a background thread
    listener_thread = threading.Thread(target=start_listening, daemon=True)
    listener_thread.start()

    # Periodically run the processing pipeline
    try:
        while True:
            # Run the async pipeline loop
            asyncio.run(run_pipeline_iteration())

            # The dashboard Controls section owns the schedule: auto off means
            # this service exits after one iteration (manual cycles via --once).
            if not load_auto():
                print("Auto-cycle is off — exiting after one iteration.")
                break
            hours = load_cycle_hours()
            print(f"Sleeping until next extraction cycle ({hours}h)...")
            time.sleep(hours * 3600)
    except KeyboardInterrupt:
        print("Shutting down pipeline.")

if __name__ == "__main__":
    # --once: single iteration for the dashboard Run Cycle button / cron / tests.
    if "--once" in sys.argv: asyncio.run(run_pipeline_iteration())
    else: main()