from typing import List, Literal, Optional
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class DashboardState(BaseModel):
    """Contract for data/dashboard_state.json, written by the dashboard and
    read by src.main every cycle. WHY validate: two writers/readers on one
    untyped JSON file drift silently — a bad value must fall back to defaults,
    never crash the 24/7 loop or publish to the wrong platforms."""
    threshold: float = Field(7.0, ge=1.0, le=10.0)
    platforms: Optional[List[Literal["youtube", "tiktok", "x"]]] = None
    auto: bool = True
    recent_chunks: int = Field(50, ge=1, le=500)
    chunk_secs: int = Field(300, ge=30, le=3600)
    overlap_secs: int = Field(10, ge=0, le=60)
    whisper_model: Literal["tiny", "base", "small", "medium", "large-v3"] = "tiny"
    tts_engine: Literal["edge-tts", "elevenlabs"] = "edge-tts"
    video_size: Literal["1080x1920 (vertical)", "1920x1080", "1080x1080"] = "1080x1920 (vertical)"
    burn_subtitles: bool = True
    title_template: str = "Autositcom: {title} (Shorts)"
    episode_template: Literal["standard", "cold-open", "bottle", "clip-show"] = "standard"
    bible_path: str = ""
    cycle_hours: Literal[1, 6, 12, 24] = 1
    model_config = {"extra": "allow"}  # dashboard may add UI-only keys

class PipelineSettings(BaseSettings):
    AUDIO_INGEST_DIR: str = "data/audio_ingest"
    TRANSCRIPT_STORAGE_DIR: str = "data/transcripts"
    RENDER_OUTPUT_DIR: str = "data/render_output"
    # Per-show input, NOT engine data: path to the show project's character /
    # cast bible JSON ({"characters": {...}}). Empty = no bible; the validator
    # then assumes scripts are valid. The engine ships no built-in cast.
    CHARACTER_BIBLE_PATH: str = ""

    OPENAI_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    ELEVENLABS_API_KEY: str = ""

    YOUTUBE_CLIENT_SECRET: str = ""
    TIKTOK_SESSION_TOKEN: str = ""

    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8')

settings = PipelineSettings()