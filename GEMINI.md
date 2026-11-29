# dnd-ai-dm Project Rules (Always On)

These architectural and safety rules apply to every edit in `c:\DnD`:

## Architecture & Module Structure
- Top-level modules (`state_manager.py`, `combat_manager.py`, `dungeon_manager.py`, `llm_handler.py`, `validation.py`, `app.py`) are **FACADES** that re-export symbols from packages `state/`, `combat/`, `dungeon/`, `llm/`, `ui/`, `validators/`. Put new logic inside the appropriate package submodule, then re-export it through the facade.
- Base layer is `rules.py` (pure D&D 5e functions, catalog caches) and `paths.py` (`BASE_DIR`, `DATA_DIR`, `CATALOG_DIR`). Never hardcode file paths.
- Package submodules must **never** import their own facade at module top level. Use an in-function `import state_manager` / `import combat_manager` / `import dungeon_manager` when needed to prevent circular imports.

## Catalogs & World Consistency
- Static catalogs live in `data/catalogs/*.json`.
- Whenever adding or editing a room, NPC, item, spell, or monster, every referenced ID must exist in its corresponding catalog (or `world_state` dynamic registry), and room exits must be bidirectional unless intentionally one-way.

## Offline-Only & Secrets
- The game UI is **strictly OFFLINE**. Never add CDNs, `@import url(http...)`, Google Fonts, or external network requests in `ui/` code. Only LLM engine providers in `llm/` may make network calls.
- Never commit `data/gemini_config.json` or `data/groq_config.json` (gitignored API keys/secrets).
- Never edit or delete existing unit tests just to make them pass — add new tests instead. If an existing test genuinely conflicts with an intentional spec change, explain why and ask the user first.

## UI Redesign Rules & Cleanup Notes
- **Addendum Override (`docs/ui_redesign/SPEC_DECISIONS.md`)**: Priority order is **Python code > `SPEC_DECISIONS.md` > `UI_SPEC.md` > `mockup_final_55p.pdf`**.
- **Mockup & Spec Source-of-Truth Priority** (overrides the earlier HTML-beats-PDF rule):
  1. **Design tokens / sizes / spacing**: `UI_SPEC.md` is the authoritative source of truth.
  2. **Visual & layout reference**: `docs/ui_redesign/mockup_final_55p.pdf` (55 pages) is the primary visual source of truth.
  3. **Legacy HTML files in `docs/ui_redesign/`**: Outdated — may only be consulted for JSX/CSS scaffolding; whenever HTML conflicts with `mockup_final_55p.pdf`, **the PDF wins**.
  4. **Conflict Rule**: Whenever `mockup_final_55p.pdf` and `UI_SPEC.md` (or written spec) conflict, **STOP and ask the user — never guess**.
- Every new FastAPI endpoint in `api/` that invokes narrative generation MUST call through `api/llm_service.py` (or pass `allow_fallback_narrative=False`) so real LLM errors are never masked by fallback prose.
- **Cleanup Before Final Sign-Off**: Route `/shell-preview`, `ShellLoadedPlaceholder` in `frontend/src/App.tsx`, and `DND_DEV_SHELL_PREVIEW` in `api/routers/engine.py` are strictly dev-only scaffolding for Phase 1B and MUST be removed once `/scene` is implemented.

