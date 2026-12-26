import json
import os
from src.schemas import SitcomScript


def resolve_bible_path(explicit: str | None = None) -> str:
    """Where the show project's character bible lives.

    Autositcom is a generic pipeline engine: any character/show bible is a
    per-show input supplied by the show project (config value or explicit
    path), never a hardcoded engine default. Empty string = no bible.
    """
    if explicit:
        return explicit
    try:
        from src.config import settings
        if getattr(settings, "CHARACTER_BIBLE_PATH", ""):
            return settings.CHARACTER_BIBLE_PATH
    except Exception:
        pass
    return os.environ.get("CHARACTER_BIBLE_PATH", "")


def load_character_bible(filepath: str | None = None) -> set:
    path = resolve_bible_path(filepath)
    if not path or not os.path.exists(path):
        return set()
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
        return set(data.get("characters", {}).keys())

def validate_script_characters(script: SitcomScript, bible_filepath: str | None = None) -> bool:
    """
    Validates that all characters in the generated script exist in the show's
    character bible. Returns True if valid, False otherwise.
    """
    allowed_characters = load_character_bible(bible_filepath)
    if not allowed_characters:
        # No path configured = generic engine mode with no show bible;
        # pass so per-show bibles stay optional (see tests/test_dashboard_bible.py).
        # A configured path that loads empty/missing must fail closed so an
        # empty lore file cannot silently approve any cast.
        if resolve_bible_path(bible_filepath):
            print("Validation Error: character bible configured but missing or empty.")
            return False
        return True

    # WHY upper() both sides: show bibles may use any case ("Alex" vs
    # "ALEX"); script names are compared case-insensitively so a
    # mixed-case cast does not fail validation it should pass.
    allowed_upper = {c.upper() for c in allowed_characters}
    for char in script.characters:
        if char.upper() not in allowed_upper:
            print(f"Validation Error: Character '{char}' not in Character Bible.")
            return False

    for scene in script.scenes:
        for line_dict in scene.dialogue:
            for speaker in line_dict.keys():
                if speaker.upper() not in allowed_upper:
                    print(f"Validation Error: Speaker '{speaker}' in scene {scene.scene_number} not in Character Bible.")
                    return False

    return True
