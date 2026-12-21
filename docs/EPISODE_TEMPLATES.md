# EPISODE_TEMPLATES.md

Structures passed as `episode_template` to `ScriptGenerator.generate_script()`.
Selected in the dashboard Scriptwriter section, stored as
`episode_template` in `data/dashboard_state.json`, read every cycle by
`src/main.py load_episode_template()`.

- **standard:** Setup → Escalation → Punchline/Resolution (see `STYLE_GUIDE.md`).
- **cold-open:** Short gag before the setup, then standard escalation + punchline.
- **bottle:** One setting, dialogue-driven escalation, no scene changes.
- **clip-show:** Frame story linking short callbacks to prior beats; needs transcript history.
