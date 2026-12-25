"""Autositcom Control Center — single consolidated page.

WHY single page: every backend feature (ingestion, transcription, distillation,
scriptwriting+lore validation, TTS/render, publishing, config) must be visible
without subpage fragmentation. Ordered by value: watch/control first, tune last.
Every control carries a help= tooltip explaining what it does and its effect.
State persists to data/dashboard_state.json so settings survive restarts.
"""
import glob, json, os, subprocess, sys, time
import streamlit as st
from src.config import settings

LOG = "data/pipeline.log"
def run_once():
    """Spawn one real pipeline iteration BelowNormal, logging to data/pipeline.log.
    WHY subprocess: Streamlit must stay responsive while moviepy/Gemini run."""
    os.makedirs("data", exist_ok=True)
    f = open(LOG, "a"); f.write("\n--- dashboard: run cycle ---\n"); f.flush()
    p = subprocess.Popen([sys.executable, "-m", "src.main", "--once"], stdout=f, stderr=subprocess.STDOUT,
                         creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    return p.pid

st.set_page_config(page_title="Autositcom Control Center", layout="wide", page_icon="🎬")
STATE = "data/dashboard_state.json"

def load_state():
    try: return json.load(open(STATE))
    except Exception: return {}
def save_state(s):
    # Validate before writing so the dashboard can never persist state the
    # pipeline would reject: DashboardState enforces threshold range/enums.
    from src.config import DashboardState
    DashboardState(**s)
    os.makedirs("data", exist_ok=True); json.dump(s, open(STATE, "w"), indent=2)
def count(d, ext): return len(glob.glob(os.path.join(d, f"*{ext}"))) if os.path.exists(d) else 0
def latest(d, ext):
    f = glob.glob(os.path.join(d, f"*{ext}")) if os.path.exists(d) else []
    return max(f, key=os.path.getctime) if f else None
def lines(p): return sum(1 for _ in open(p)) if os.path.exists(p) else 0

S = load_state()
st.title("🎬 Autositcom Control Center")
st.caption("record → transcribe → distill → script → render → publish. One page, no subpages.", help="Pipeline: src/ingestion → src/distiller → src/scriptwriter → src/renderer → src/publisher, orchestrated by src/main.py. Tray app: python -m src.tray")

# ── 1. STATUS + LATEST EPISODE (highest value) ──────────────────────────────
st.header("📺 Latest Episode & Pipeline Health", help="Start here: is the pipeline producing? Watch the newest render and headline counts.")
c = st.columns(4)
c[0].metric("Audio chunks queued", count(os.path.join(settings.AUDIO_INGEST_DIR, "processing"), ".wav"), help="5-min WAV segments in data/audio_ingest/processing awaiting transcription (watchdog + pydub, src/ingestion/audio_receiver.py).")
c[1].metric("Transcript lines", lines(os.path.join(settings.TRANSCRIPT_STORAGE_DIR, "transcripts.jsonl")), help="Diarized TranscriptChunk rows in transcripts.jsonl from faster-whisper (src/ingestion/transcriber.py).")
c[2].metric("Episodes rendered", count(settings.RENDER_OUTPUT_DIR, ".mp4"), help="Finished vertical 1080×1920 MP4s from edge-tts + moviepy (src/renderer/).")
from src.main import parse_stage_health
_health = parse_stage_health(open(LOG, errors="ignore").read() if os.path.exists(LOG) else "")
_badge = {"ok": "🟢", "fail": "🔴", "skip": "⚪", "unknown": "⚫"}
hc = st.columns(5)
for i, stage in enumerate(["ingestion", "distiller", "scriptwriter", "renderer", "publisher"]):
    hc[i].metric(f"{_badge[_health[stage]]} {stage.title()}", _health[stage], help=f"Last-cycle status parsed from data/pipeline.log ([STAGE-FAIL]/[STAGE-SKIP] markers written by src/main.py). ⚫ unknown = stage has not run yet; ▶ Run one full cycle now below to refresh.")
keys = ["GEMINI_API_KEY", "OPENAI_API_KEY", "YOUTUBE_CLIENT_SECRET", "TIKTOK_SESSION_TOKEN"]
c[3].metric("API keys configured", f"{sum(bool(getattr(settings,k,'')) for k in keys)}/{len(keys)}", help="Keys set in .env (masked below in Configuration). Missing Gemini key = distiller/scriptwriter cannot run live.")

lv = latest(settings.RENDER_OUTPUT_DIR, ".mp4")
if lv:
    vc, dc = st.columns([2, 1])
    vc.video(lv)
    dc.write(f"**File:** `{os.path.basename(lv)}`\n\n**Created:** {time.ctime(os.path.getctime(lv))}\n\n**Size:** {os.path.getsize(lv)//1024} KB")
    if dc.button("▶ Publish this episode now (mock — no live posting)", help="MOCK ONLY: publisher has no live APIs (ROADMAP Phase 2 OAuth). It logs intent via SocialUploader.publish_all() but posts nothing. Land OAuth to enable live posting per the Publisher toggles below."):
        try:
            from src.publisher.social_uploader import SocialUploader
            from src.schemas import RenderedEpisode, SitcomScript
            _title = os.path.splitext(os.path.basename(lv))[0]
            _script = SitcomScript(script_id=_title, title=_title, theme=_title, characters=[], scenes=[])
            _episode = RenderedEpisode(episode_id=_title, video_path=lv, duration_seconds=0.0, thumbnail_path="")
            SocialUploader().publish_all(_script, _episode, platforms=(S.get("platforms") or None))
            os.makedirs("data", exist_ok=True)
            open(LOG, "a").write(f"\n--- dashboard: mock publish {os.path.basename(lv)} (no live post) ---\n")
            st.toast("Mock publish logged — no live post (publisher OAuth not landed yet)", icon="📤")
        except Exception as _e: st.error(f"Mock publish failed to log: {_e}")
else: st.info("No episodes yet — run a cycle below or drop WAVs into the ingest folder. (Renderer writes MP4s to RENDER_OUTPUT_DIR.)")

# ── 2. PIPELINE CONTROLS ────────────────────────────────────────────────────
st.header("▶ Pipeline Controls", help="src/main.py run_pipeline_iteration(): distill → script → render → publish, then sleep. Ingestion/transcription run continuously in background.")
a, b, d = st.columns(3)
if a.button("▶ Run one full cycle now", help="Spawns `python -m src.main --once` (BelowNormal) using the Distiller threshold saved below; output tails in Logs & Data Browser (data/pipeline.log). Needs GEMINI_API_KEY for live stages."):
    try:
        st.success(f"Pipeline cycle started (PID {run_once()}) — watch Logs below.")
    except Exception as _e:
        st.error(f"Could not start pipeline cycle: {_e} — check data/pipeline.log and Python environment.")
_iv = [1, 6, 12, 24]; _iv0 = int(S.get("cycle_hours", 1))
d.selectbox("Cycle interval (hours)", _iv, index=_iv.index(_iv0) if _iv0 in _iv else 0, key="interval", help="Pipeline loop sleep between iterations, read by src/main.py every cycle.", on_change=lambda: (S.update(cycle_hours=st.session_state.interval), save_state(S)))
b.toggle("Auto-cycle enabled", value=bool(S.get("auto", True)), key="auto", help="When on, the pipeline service loops forever. When off, it exits after one iteration and only manual cycles run.", on_change=lambda: (S.update(auto=st.session_state.auto), save_state(S)))

# ── 3. INGESTION & TRANSCRIPTION ────────────────────────────────────────────
st.header("🎙 Ingestion & Transcription", help="src/ingestion/: audio_receiver watches a folder, chunks audio; transcriber runs faster-whisper and appends TranscriptChunks.")
i1, i2, i3 = st.columns(3)
_wopts = ["tiny", "base", "small", "medium", "large-v3"]; _wcur = S.get("whisper_model", "tiny")
chunk = i1.number_input("Chunk length (sec)", 30, 3600, int(S.get("chunk_secs", 300)), 30, help="audio_receiver chunk_length_ms. Applies to the listener/transcriber on their next start.")
overlap = i2.number_input("Overlap (sec)", 0, 60, int(S.get("overlap_secs", 10)), help="overlap_ms so words at chunk boundaries are not lost. Applies on next start.")
whisper = i3.selectbox("Whisper model", _wopts, index=_wopts.index(_wcur) if _wcur in _wopts else 0, help="AudioTranscriber(model_size). tiny = fastest/CPU-friendly; large-v3 = best accuracy, needs GPU. Applies on next start.")
if st.button("Save ingestion settings", help="Persists chunk/overlap/model to data/dashboard_state.json; the listener and transcriber read them on next start."): S.update(chunk_secs=int(chunk), overlap_secs=int(overlap), whisper_model=whisper); save_state(S); st.success(f"Ingestion saved — chunk {int(chunk)}s / overlap {int(overlap)}s / {whisper} (applies on next start).")
st.text_input("Ingest watch folder", settings.AUDIO_INGEST_DIR, help="AUDIO_INGEST_DIR. Drop .wav files here; watchdog on_created → process_audio → transcription.", disabled=True)
st.toggle("Speaker diarization (pyannote)", value=False, help="NOT YET IMPLEMENTED: transcriber currently emits speaker_id='unknown_speaker'. Toggle is a placeholder tracked in TODO.md.", disabled=True)

# ── 4. DISTILLER ────────────────────────────────────────────────────────────
st.header("✂ Content Distiller", help="src/distiller/topic_extractor.py: Gemini 2.5 Pro reads recent TranscriptChunks and returns ExtractedTopics ranked by comedy_score.")
with st.form("distiller"):
    thr = st.slider("Comedy score threshold", 1.0, 10.0, float(S.get("threshold", 7.0)), 0.5, help="TopicExtractor(comedy_threshold), read by src/main.py load_comedy_threshold() on every cycle. Only topics scoring above this become scripts. Lower = more episodes, weaker jokes.")
    recent = st.number_input("Recent chunks to scan", 1, 500, int(S.get("recent_chunks", 50)), help="Newest N transcript rows fed to Gemini per cycle (src/main.py load_recent_chunks).")
    if st.form_submit_button("Save distiller settings"): S.update(threshold=thr, recent_chunks=int(recent)); save_state(S); st.success(f"Threshold {thr} + last {int(recent)} chunks saved — next cycle will use them.")

# ── 5. SCRIPTWRITER & LORE ──────────────────────────────────────────────────
st.header("✍ Scriptwriter & Lore Validation", help="src/scriptwriter/: ScriptGenerator builds a SitcomScript from the top topic; validator.py checks every character against the show project's cast bible (a per-show input, never engine data).")
s1, s2 = st.columns(2)
_eff_bible_path = S.get("bible_path") or getattr(settings, "CHARACTER_BIBLE_PATH", "")
bible_path = s1.text_input("Show bible path (per-show input)", _eff_bible_path, key="bible_path", help="Path to this show's character bible JSON ({'characters': {...}}). Saved to dashboard state so the next pipeline cycle uses it; falls back to CHARACTER_BIBLE_PATH in .env. Empty = no bible: the validator assumes scripts are valid.")
bible_text = s1.text_area("Show cast / character bible (per-show JSON)", open(st.session_state.get("bible_path", _eff_bible_path)).read() if st.session_state.get("bible_path", _eff_bible_path) and os.path.exists(st.session_state.get("bible_path", _eff_bible_path)) else "{}", height=160, key="bible_edit", help="This show's cast. validate_script_characters() rejects scripts inventing unlisted characters (case-insensitive). Paste the show's cast JSON here, then Save.")
if s1.button("Save show bible", help="Writes the path above after JSON + non-empty 'characters' validation, and persists the path to dashboard state so src/main.py uses it next cycle."):
    try:
        _bp = st.session_state.get("bible_path", _eff_bible_path)
        if not _bp: raise ValueError("no bible path — set the path field or CHARACTER_BIBLE_PATH first")
        parsed = json.loads(st.session_state.get("bible_edit", "{}")); assert parsed.get("characters"), "missing 'characters'"
        os.makedirs(os.path.dirname(os.path.abspath(_bp)) or ".", exist_ok=True)
        open(_bp, "w").write(json.dumps(parsed, indent=4)); S.update(bible_path=_bp); save_state(S); s1.success(f"Bible saved — cast: {', '.join(parsed['characters'])}")
    except Exception as e: s1.error(f"Not saved: {e}")
_topts = ["standard", "cold-open", "bottle", "clip-show"]; _tcur = S.get("episode_template", "standard")
s2.selectbox("Episode template", _topts, index=_topts.index(_tcur) if _tcur in _topts else 0, key="episode_template", help="docs/EPISODE_TEMPLATES.md structure. Saved to dashboard state; ScriptGenerator adds it to the prompt and src/main.py passes it every cycle.", on_change=lambda: (S.update(episode_template=st.session_state.episode_template), save_state(S)))
if s2.button("Check show bible", help="Loads the path above via validator.load_character_bible() and lists its characters. Full validate_script_characters() runs inside ScriptGenerator on each generated script."):
    try:
        from src.scriptwriter.validator import load_character_bible
        cast = sorted(load_character_bible(st.session_state.get("bible_path", _eff_bible_path) or None))
        s2.success(f"Bible OK — characters: {', '.join(cast)}" if cast else "No bible configured — validation passes any cast.")
    except Exception as e: s2.error(f"Bible failed to load: {e}")

# ── 6. RENDERER ─────────────────────────────────────────────────────────────
st.header("🎞 Renderer (TTS + Video)", help="src/renderer/: TTSEngine (edge-tts) voices each dialogue line + writes SRT; VideoComposer (moviepy) composites vertical video.")
with st.form("renderer"):
    r1, r2, r3 = st.columns(3)
    _eopts = ["edge-tts", "elevenlabs"]; _ecur = S.get("tts_engine", "edge-tts")
    eng = r1.selectbox("TTS voice engine", _eopts, index=_eopts.index(_ecur) if _ecur in _eopts else 0, help="edge-tts is free/default and fully wired. elevenlabs persists your choice but falls back to edge-tts with a logged [RENDER] note until Phase 2 wires it.")
    _vopts = ["1080x1920 (vertical)", "1920x1080", "1080x1080"]; _vcur = S.get("video_size", "1080x1920 (vertical)")
    vsz = r2.selectbox("Video size", _vopts, index=_vopts.index(_vcur) if _vcur in _vopts else 0, help="VideoComposer(width, height), read every cycle. Vertical 1080×1920 suits TikTok/Shorts/Reels.")
    subs = r3.toggle("Burn subtitles (SRT)", value=bool(S.get("burn_subtitles", True)), help="Off = solid color backgrounds, no text overlay. Needs ImageMagick policy fix in Docker when on (see DEPLOY.md).")
    if st.form_submit_button("Save renderer settings"): S.update(tts_engine=eng, video_size=vsz, burn_subtitles=bool(subs)); save_state(S); st.success(f"Renderer saved — {eng} / {vsz} / subtitles {'on' if subs else 'off'}.")
if S.get("tts_engine") == "elevenlabs": st.caption("ElevenLabs is requested but not wired yet — cycles use edge-tts and log the fallback.")
from src.main import parse_render_progress
_rp = parse_render_progress(open(LOG, errors="ignore").read() if os.path.exists(LOG) else "")
if _rp["total"]: st.progress(_rp["done"] / _rp["total"], text=f"TTS progress {_rp['done']}/{_rp['total']} lines — live from data/pipeline.log ([RENDER] markers)")
if _rp["lines"]: st.code("\n".join(_rp["lines"]), language="text")
else: st.caption("No renderer activity yet — [RENDER] TTS/compose lines will stream here during a cycle.")

# ── 7. PUBLISHER ────────────────────────────────────────────────────────────
st.header("📤 Publisher", help="src/publisher/social_uploader.py: publish_all() fans out to YouTube/TikTok/X. ALL MOCK today — toggles control intent only, no live posting until OAuth lands (ROADMAP Phase 2).")
p = st.columns(3)
saved = S.get("platforms") or ["youtube", "tiktok", "x"]
for i, (name, fn) in enumerate([("YouTube", "upload_to_youtube"), ("TikTok", "upload_to_tiktok"), ("X (Twitter)", "upload_to_x")]):
    p[i].toggle(f"Publish to {name}", value=fn.split("_")[-1] in saved or (name == "X (Twitter)" and "x" in saved), key=f"pub{i}", help=f"SocialUploader.{fn}() via publish_all(platforms=...), read by src/main.py load_platforms(). Mock: logs intent, returns success without posting.")
st.text_input("Title template", S.get("title_template", "Autositcom: {title} (Shorts)"), key="title_template", help="{title} = episode title. Saved with the button below; SocialUploader uses it on the next publish.")
if st.button("Save publisher selection", help="Persists the template + toggles above to data/dashboard_state.json; the next pipeline cycle publishes only to the enabled platforms."):
    plats = [k for k, i in [("youtube", 0), ("tiktok", 1), ("x", 2)] if st.session_state.get(f"pub{i}", True)]
    S.update(platforms=plats, title_template=st.session_state.get("title_template", S.get("title_template", "Autositcom: {title} (Shorts)"))); save_state(S); st.success(f"Publishing to: {', '.join(plats) or 'nothing'}")

# ── 8. CONFIGURATION & LOGS ─────────────────────────────────────────────────
st.header("⚙ Configuration", help="src/config.py PipelineSettings (pydantic-settings, .env). Secrets are masked; edit .env and restart to apply — never paste keys into this page.")
for k in ["AUDIO_INGEST_DIR", "TRANSCRIPT_STORAGE_DIR", "RENDER_OUTPUT_DIR"] + keys + ["ELEVENLABS_API_KEY"]:
    v = getattr(settings, k, ""); st.text_input(k, "••••••••" if "KEY" in k or "SECRET" in k or "TOKEN" in k else v, disabled=True, help=f"Env var {k}. {'Set ✓' if v else 'NOT SET — dependent stage cannot run live.'}")
st.header("📜 Logs & Data Browser", help="Live tail of pipeline output and transcripts. If a stage fails, its error appears here first.")
logs = ["data/pipeline.log", os.path.join(settings.TRANSCRIPT_STORAGE_DIR, "transcripts.jsonl"), os.path.join(settings.RENDER_OUTPUT_DIR, "render.log")]
for lp in logs:
    if os.path.exists(lp): st.code("\n".join(open(lp, errors="ignore").read().splitlines()[-15:]) or "(empty)", language="text")
    else: st.caption(f"No log yet: `{lp}` — stage has not run.")
if st.button("↻ Refresh dashboard", help="Re-read counts, latest video, and logs from disk."): st.rerun()
