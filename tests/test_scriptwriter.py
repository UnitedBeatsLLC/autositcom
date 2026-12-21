import json
from unittest.mock import patch, MagicMock
from src.schemas import ExtractedTopic, SitcomScript, ScriptScene
from src.scriptwriter.validator import validate_script_characters
from src.scriptwriter.script_generator import ScriptGenerator

def _write_bible(tmp_path):
    # WHY tmp fixture: the engine ships no built-in cast — validation tests
    # supply the show bible explicitly, like a show project would.
    bible = tmp_path / "show_bible.json"
    bible.write_text(json.dumps({"characters": {
        "ALEX": {"description": "Lead."}, "SAM": {"description": "Co-lead."}}}))
    return str(bible)

def test_character_validator(tmp_path):
    bible = _write_bible(tmp_path)
    # Valid Script
    scene1 = ScriptScene(
        scene_number=1,
        setting="Living Room",
        dialogue=[{"ALEX": "Hello"}, {"SAM": "Hi"}],
        visual_action_notes="Walks in"
    )
    script_valid = SitcomScript(
        script_id="script_1",
        title="Episode 1",
        theme="Friendship",
        characters=["ALEX", "SAM"],
        scenes=[scene1]
    )

    # Invalid Script
    scene2 = ScriptScene(
        scene_number=1,
        setting="Living Room",
        dialogue=[{"BATMAN": "Hello"}],
        visual_action_notes="Walks in"
    )
    script_invalid = SitcomScript(
        script_id="script_2",
        title="Episode 2",
        theme="Friendship",
        characters=["BATMAN"],
        scenes=[scene2]
    )

    assert validate_script_characters(script_valid, bible) == True
    assert validate_script_characters(script_invalid, bible) == False

def test_validator_tolerates_no_bible(monkeypatch):
    # WHY: no bible configured is a supported engine state (per-show input).
    from src.config import settings
    monkeypatch.setattr(settings, "CHARACTER_BIBLE_PATH", "")
    monkeypatch.delenv("CHARACTER_BIBLE_PATH", raising=False)
    scene = ScriptScene(
        scene_number=1, setting="Living Room", dialogue=[{"ANYONE": "Hello"}],
        visual_action_notes="Walks in")
    script = SitcomScript(
        script_id="s", title="T", theme="Th", characters=["ANYONE"], scenes=[scene])
    assert validate_script_characters(script, None) == True

@patch('src.scriptwriter.script_generator.genai.Client')
def test_script_generation(mock_genai_client):
    mock_client_instance = MagicMock()
    mock_genai_client.return_value = mock_client_instance

    mock_response = MagicMock()
    mock_response.text = json.dumps({
        "script_id": "test_script",
        "title": "The Test Episode",
        "theme": "Testing",
        "characters": ["ALEX", "SAM"],
        "scenes": [
            {
                "scene_number": 1,
                "setting": "Coffee Shop",
                "visual_action_notes": "Drinking coffee",
                "dialogue": [
                    {"ALEX": "Did you run the tests?"},
                    {"SAM": "Of course I did."}
                ]
            }
        ]
    })
    mock_client_instance.models.generate_content.return_value = mock_response

    generator = ScriptGenerator()

    topic = ExtractedTopic(
        topic_id="topic_1",
        title="Testing Code",
        summary="They argue about writing tests.",
        key_quotes=["Did you run the tests?"],
        comedy_score=8.5,
        source_chunk_ids=["chunk_1"]
    )

    script = generator.generate_script(topic)

    assert script is not None
    assert script.title == "The Test Episode"
    assert len(script.characters) == 2
    assert "ALEX" in script.characters
    assert script.scenes[0].setting == "Coffee Shop"
