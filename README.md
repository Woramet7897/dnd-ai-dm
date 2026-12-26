# D&D 5e AI Dungeon Master Engine

A cloud-first (optional local Ollama), rule-enforced, Thai-friendly **D&D 5e AI Dungeon Master** built with **FastAPI + React** (offline-first UI shell — zero CDNs, external fonts, or third-party assets).

## Key Features
- **100% Rule Integrity**: Python owns all math, dice rolls (`d20`, damage dice), stats, DC checks, action economy, conditions, surfaces, leveling, and currency (`G / S / C`).
- **Cloud-First AI Engine & Failover**:
  - Supports **OpenRouter / Custom OpenAI-compatible**, **Groq Cloud**, **Google Gemini**, and optional local **Ollama**.
  - Built-in **Auto-Failover**, **Single-Pass Mode** (~50% fewer API calls), **Standard / 18+ Mature Mode**, Thai anti-drift enforcement, and an in-game **AI Console** on `/settings`.
- **BG3-Style Skill Checks & Roll Breakdown**:
  - Interactive `RollModal` with simultaneous **Bardic Inspiration (`+1d6`)** + **Guidance (`+1d4`)**, explicit ordered math (`d20 → Bardic → Guidance → Other → Stat`), charge counters, and freeform **DC -2** reasoning bonus.
- **Ask DM (OOC Hint) & 5-Turn Undo**:
  - Read-only **ถาม DM นอกบท (OOC)** whisper panel (`POST /api/scene/ask-dm`) for hints, clue recaps, and D&D 5e rule Q&A without advancing the story or touching saves.
  - **ย้อนเทิร์น (Undo)** snapshot stack (`POST /api/scene/undo`, up to 5 turns) restoring full `player` + `world` state (including Bardic charges & `pending_check`).
- **World Node Map & 2D Procedural Tilemap Battlemap**:
  - **`/travel` World Node Map**: Offline SVG compass-grid (`N/S/E/W`) covering all static + AI `dynamic_rooms` with Fog of War (`visited`, `adjacent`, `rumored`), gold current-room ring, quest `!` badges, and click-to-travel.
  - **`/combat` 4-Layer `10×8` Battlemap (`5 ft/tile`)**: 8 biomes, terrain (`wall`, `pillar`, `chasm`, `high_ground`, `water`), non-destructive surface overlays, props from `interactive_objects`, click-to-move with movement deduction & High Ground sync, click-enemy-to-target, shove-to-chasm push, and AI step-toward-target.
- **Full World & Party Loop**:
  - Party companions in scene pills & `/party`, scene-present vs area NPC split, Thai Tavern Notice Board with **AI Refresh**, town shops, crime/bounty/prison, rest & camp, and ChromaDB episodic RAG memory.

## Quick Start (Windows)
1. **Install Python & frontend dependencies** (first time only):
   ```powershell
   py -3.14 -X utf8 -m pip install -r requirements.txt
   cd frontend
   npm install
   npm run build
   cd ..
   ```
2. **Launch the game**:
   - Double-click **`Play_DnD.bat`** (opens `http://127.0.0.1:8000` automatically once ready).
   - To stop cleanly, close the server window or double-click **`Stop_DnD.bat`**.
   - Or run manually:
     ```powershell
     py -3.14 -X utf8 -m uvicorn api.main:app --host 127.0.0.1 --port 8000
     ```
3. **Configure AI Engine**:
   - Open **`/settings`** inside the app.
   - Choose **OpenRouter / Custom AI**, **Groq Cloud**, **Google Gemini**, or **Ollama (Local)**, paste your API key (saved locally and gitignored), and test via **ทดสอบการเชื่อมต่อ** or the built-in **AI Console**.

## Running Tests & Verification
```powershell
py -3.14 -X utf8 run_tests.py
py -3.14 -X utf8 scripts/scan_offline_ui.py
```

## Project Structure
```text
├── Play_DnD.bat / Stop_DnD.bat # Windows CRLF launcher & stop scripts
├── api/                        # FastAPI routers, schemas, serializers, session store & LLM gateway
├── frontend/                   # React + Vite + TypeScript offline-first SPA
│   └── src/
│       ├── pages/              # Start, Create, Scene, Combat, Travel, Town, NPC, Rest, Prison, Settings
│       ├── components/         # WorldNodeMap, BattlemapGrid, DmWhisperPanel, RollModal, Drawer tabs
│       └── styles/tokens.css   # Dark fantasy design tokens & offline styles
├── state/                      # Modular D&D 5e state (currency, persistence, equipment, checks, magic, crime, party)
├── combat/                     # Combat engine (conditions, actions, turn engine, 10×8 procedural grid)
├── dungeon/                    # Navigation, events, notice board, and compass-grid world map layout
├── llm/                        # Cloud-first providers, tiered prompts, narrative/OOC/board generators
├── validators/                 # Whitelist sanitization for LLM entities & extraction updates
├── data/catalogs/              # Static D&D 5e JSON catalogs (items, monsters, spells, shops, dungeon_data)
├── scripts/                    # Offline UI scanner, dev seed helper, and legacy Ollama setup script
├── docs/                       # PROGRESS.md, FEATURE_IDEAS.md, ui_redesign/, and archive/
├── tests/                      # 40 automated test suites (698 tests)
├── state_manager.py, combat_manager.py, dungeon_manager.py,
│   llm_handler.py, validation.py, app.py   # Backward-compatible root facades & legacy Streamlit UI
└── rules.py, paths.py, character_creator.py, check_manager.py, memory_manager.py, run_tests.py
```

> **Note**: Top-level facade `.py` modules and legacy Streamlit files (`app.py`, `ui/`, `.streamlit/`) remain at the repo root for backward compatibility with existing automated test suites. Secret config files (`data/*_config.json`, `data/llm_preferences.json`), saves (`saves/`, `world_saves/`), and `db/` are gitignored.
