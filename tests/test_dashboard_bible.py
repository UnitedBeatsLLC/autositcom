"""Dashboard show-bible editor: valid JSON saves, invalid does not.

WHY AppTest: it drives the real Streamlit script (widgets, button, file
write) without a browser. The bible lives at the per-show path from
settings.CHARACTER_BIBLE_PATH (monkeypatched to tmp here) — the engine
ships no built-in cast, so no repo file is touched.
"""
import json
from streamlit.testing.v1 import AppTest

from src.config import settings


def _page():
    return AppTest.from_file(
        str(__import__("pathlib").Path(__file__).parent.parent / "src" / "dashboard.py"),
        default_timeout=30,
    ).run()


def test_bible_save_valid_and_invalid(tmp_path, monkeypatch):
    import os
    state = __import__("pathlib").Path(__file__).parent.parent / "data" / "dashboard_state.json"
    state_backup = state.read_bytes() if state.exists() else None
    try:
        bible = tmp_path / "show_bible.json"
        bible.write_text(json.dumps({"characters": {}}))
        state.write_text("{}")
        monkeypatch.setattr(settings, "CHARACTER_BIBLE_PATH", str(bible))

        # Valid: cast is written to the show path and success is shown.
        at = _page()
        assert not at.exception  # whole page must render with no exception
        at.text_area(key="bible_edit").set_value(
            json.dumps({"characters": {"ALEX": {"description": "x"}, "SAM": {"description": "y"}}}))
        [b for b in at.button if "Save show bible" in b.label][0].click().run()
        assert "Bible saved" in " ".join(s.value for s in at.success)
        assert set(json.load(open(bible))["characters"]) == {"ALEX", "SAM"}

        # Invalid: error is shown and the file is untouched.
        before = open(bible).read()
        at.text_area(key="bible_edit").set_value("{not json")
        [b for b in at.button if "Save show bible" in b.label][0].click().run()
        assert "Not saved" in " ".join(e.value for e in at.error)
        assert open(bible).read() == before
    finally:
        if state_backup is not None:
            state.write_bytes(state_backup)
        elif state.exists():
            state.unlink()


def test_bible_check_with_no_bible_configured(monkeypatch, tmp_path):
    # WHY: empty CHARACTER_BIBLE_PATH is a supported state — the editor must
    # render and report "no bible" instead of crashing or demanding a cast.
    # State wins over env (src/main.load_bible_path), so isolate the state
    # file too — otherwise a prior save leaves bible_path behind.
    import os
    state = __import__("pathlib").Path(__file__).parent.parent / "data" / "dashboard_state.json"
    backup = None
    if state.exists():
        backup = state.read_bytes()
    try:
        os.makedirs(state.parent, exist_ok=True)
        state.write_text("{}")
        monkeypatch.setattr(settings, "CHARACTER_BIBLE_PATH", "")
        at = _page()
        assert not at.exception
        [b for b in at.button if "Check show bible" in b.label][0].click().run()
        assert "No bible" in " ".join(s.value for s in at.success)
    finally:
        if backup is not None:
            state.write_bytes(backup)


def test_dashboard_renders_with_episode_present():
    # WHY: the st.info crash hid in the no-episode branch; the episode-present
    # branch (st.video + publish button) must also render without exception.
    import os
    from src.config import settings
    os.makedirs(settings.RENDER_OUTPUT_DIR, exist_ok=True)
    dummy = os.path.join(settings.RENDER_OUTPUT_DIR, "apptest_dummy.mp4")
    try:
        with open(dummy, "wb") as f: f.write(b"\x00" * 1024)
        at = _page()
        assert not at.exception
        assert any("Publish this episode" in b.label for b in at.button)
    finally:
        if os.path.exists(dummy): os.remove(dummy)
