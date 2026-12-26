import os
import json
import time
import uuid
from pathlib import Path
from faster_whisper import WhisperModel
from src.config import settings
from src.schemas import TranscriptChunk

class AudioTranscriber:
    def __init__(self, model_size=None, device="cpu", compute_type="int8"):
        # Explicit arg wins (tests, one-off runs); otherwise the dashboard
        # Ingestion form value applies; "tiny" is the last resort.
        if model_size is None:
            try:
                from src.config import DashboardState
                model_size = DashboardState(**json.load(open("data/dashboard_state.json"))).whisper_model
            except Exception: model_size = "tiny"
        # Ensure the transcript storage directory exists
        os.makedirs(settings.TRANSCRIPT_STORAGE_DIR, exist_ok=True)
        self.output_file = os.path.join(settings.TRANSCRIPT_STORAGE_DIR, "transcripts.jsonl")

        # Load the faster-whisper model
        print(f"Loading Whisper model ({model_size})...")
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type)

    def transcribe_chunk(self, audio_path: str) -> list[TranscriptChunk]:
        """
        Transcribes an audio chunk, creates TranscriptChunk objects, and returns them.
        """
        print(f"Transcribing {audio_path}...")
        segments, info = self.model.transcribe(audio_path, beam_size=5)

        chunks = []
        for segment in segments:
            # We don't have true diarization out of the box with standard whisper,
            # but we'll mock speaker_id for now or integrate pyannote later if needed.
            # In a real system you'd use a diarization pipeline.
            chunk = TranscriptChunk(
                ID=str(uuid.uuid4()),
                timestamp=segment.start,
                speaker_id="unknown_speaker",
                text=segment.text.strip(),
                audio_path=audio_path
            )
            chunks.append(chunk)

        self.save_chunks(chunks)
        return chunks

    def save_chunks(self, chunks: list[TranscriptChunk]):
        """
        Appends chunks to a JSON lines file.
        """
        with open(self.output_file, 'a', encoding='utf-8') as f:
            for chunk in chunks:
                f.write(chunk.model_dump_json() + '\n')

def process_directory() -> int:
    """
    Scans the processing directory for new wav files and transcribes them.
    Returns the number of chunks transcribed. WHY the early exit: the
    pipeline calls this every iteration, and loading the Whisper model with
    zero pending files would waste seconds and break hermetic tests — so an
    empty dir returns 0 before AudioTranscriber is ever constructed.
    In a real system this would be a continuous loop or queue worker.
    """
    processing_dir = os.path.join(settings.AUDIO_INGEST_DIR, "processing")
    os.makedirs(processing_dir, exist_ok=True)
    try:
        pending = [f for f in os.listdir(processing_dir) if f.endswith(".wav")]
    except Exception:
        return 0
    if not pending:
        return 0
    transcriber = AudioTranscriber()

    done = 0
    done_dir = os.path.join(settings.AUDIO_INGEST_DIR, "done")
    os.makedirs(done_dir, exist_ok=True)
    for filename in pending:
        filepath = os.path.join(processing_dir, filename)
        transcriber.transcribe_chunk(filepath)
        done += 1
        # WHY move after success: pending is `*.wav` in processing/, so a file
        # left in place is re-transcribed every cycle (duplicates in
        # transcripts.jsonl). Moved files no longer match the pending glob.
        try:
            os.replace(filepath, os.path.join(done_dir, filename))
        except Exception:
            pass
    return done

if __name__ == "__main__":
    process_directory()