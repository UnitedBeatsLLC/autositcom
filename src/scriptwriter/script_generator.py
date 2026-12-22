import os
import json
import uuid
from google import genai
from src.config import settings
from src.schemas import ExtractedTopic, SitcomScript
from src.scriptwriter.validator import resolve_bible_path, validate_script_characters

class ScriptGenerator:
    def __init__(self, character_bible: str | None = None, character_bible_path: str | None = None, episode_template: str | None = None):
        # The show bible is per-show input (explicit text > explicit path >
        # CHARACTER_BIBLE_PATH config), never a baked-in engine file.
        self.client = genai.Client(api_key=settings.GEMINI_API_KEY)
        self.model_name = "gemini-2.5-pro"

        # Load context. Template: explicit arg wins (dashboard/pipeline),
        # otherwise the saved dashboard state, otherwise "standard".
        # WHY: the dashboard template dropdown must reach the prompt.
        if episode_template is None:
            try:
                import json
                from src.config import DashboardState
                episode_template = DashboardState(**json.load(open("data/dashboard_state.json"))).episode_template
            except Exception: episode_template = "standard"
        self.episode_template = episode_template if episode_template in ("standard", "cold-open", "bottle", "clip-show") else "standard"
        self.style_guide = self._read_file("docs/STYLE_GUIDE.md")
        # WHY: the dashboard Save persists the show bible path to state so the
        # next cycle uses it; honor it here too (explicit arg > state > env).
        if not character_bible_path:
            try:
                from src.config import DashboardState
                _sb = DashboardState(**json.load(open("data/dashboard_state.json"))).bible_path
                if _sb:
                    character_bible_path = _sb
            except Exception:
                pass
        self._bible_path = resolve_bible_path(character_bible_path)
        if character_bible is not None:
            self.character_bible = character_bible
        elif self._bible_path:
            self.character_bible = self._read_file(self._bible_path)
        else:
            self.character_bible = ""

    def _read_file(self, filepath: str) -> str:
        if os.path.exists(filepath):
            with open(filepath, 'r', encoding='utf-8') as f:
                return f.read()
        return ""

    def generate_script(self, topic: ExtractedTopic) -> SitcomScript | None:
        """
        Synthesizes a SitcomScript from an ExtractedTopic.
        """
        prompt = f"""
You are an expert sitcom scriptwriter.
Based on the following topic, character bible, and style guide, write a multi-scene sitcom script.

### STYLE GUIDE
{self.style_guide}

### CHARACTER BIBLE
{self.character_bible}

### EPISODE TEMPLATE
{self.episode_template} (see docs/EPISODE_TEMPLATES.md for the structure)

### EPISODE TOPIC
Title: {topic.title}
Summary: {topic.summary}
Key Quotes: {", ".join(topic.key_quotes)}

### OUTPUT REQUIREMENT
Return ONLY a valid JSON object matching this structure exactly (no markdown formatting or extra text):
{{
    "script_id": "string",
    "title": "string",
    "theme": "string",
    "characters": ["string", "string"],
    "scenes": [
        {{
            "scene_number": 1,
            "setting": "string",
            "visual_action_notes": "string",
            "dialogue": [
                {{"CHARACTER_NAME": "Their spoken line."}}
            ]
        }}
    ]
}}
"""
        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=genai.types.GenerateContentConfig(
                    response_mime_type="application/json",
                ),
            )

            raw_json = response.text
            script_data = json.loads(raw_json)

            # Ensure script_id exists
            if "script_id" not in script_data or not script_data["script_id"]:
                script_data["script_id"] = str(uuid.uuid4())

            script = SitcomScript(**script_data)

            if validate_script_characters(script, self._bible_path or None):
                return script
            else:
                print("Generated script failed character validation.")
                return None

        except Exception as e:
            print(f"Error generating script: {e}")
            return None