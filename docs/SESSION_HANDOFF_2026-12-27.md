# Session Handoff — dnd-ai-dm (`2026-12-27`)

เอกสารสรุปงานทั้งหมดที่ทำไปแล้ว ปัญหาที่เจอ (แยกชัดว่า **แก้และยืนยันแล้ว** / **แก้ในโค้ดแล้วแต่ยังไม่ชัวร์กับ LLM หรือการเล่นจริง** / **ยังค้างอยู่**) และคู่มือส่งต่อสำหรับแชทใหม่หรือเอเจนต์ตัวอื่น (เช่น Codex / GPT)

---

## 1. Snapshot สถานะโปรเจกต์ปัจจุบัน (ณ `2026-12-27`)

- **Repository**: `c:\DnD` (`Woramet7897/dnd-ai-dm`)
- **Active Branch**: `ui-redesign`
- **Base HEAD (ก่อน commit เอกสารนี้)**: `fe272fd`
- **Unpushed Local Commits**: **18 commits** (`a7607b4`..`fe272fd`, รวมไฟล์นี้จะเป็น **19 commits**) ที่ยังไม่ได้ `git push` เพราะ sandbox ติด TLS `SEC_E_UNTRUSTED_ROOT` กับ `github.com`
  - **ต้องรันจาก PowerShell เครื่องตัวเองก่อนเปลี่ยนแชท/เครื่องมือ**:
    ```powershell
    cd C:\DnD; git push
    ```
- **Test & Build Baseline (รันยืนยันล่าสุดบน `fe272fd`)**:
  - `py -3.14 -X utf8 run_tests.py` → **56/56 suites, 756 tests PASS** (~70.04s)
  - `npm --prefix frontend run build` → **PASS** (~914ms)
  - `py -3.14 -X utf8 scripts/scan_offline_ui.py` → **0 violations** (offline-only UI)
  - Circular import check (5 facades) → **5/5 OK**
- **Runtime**: `uvicorn api.main:app --host 127.0.0.1 --port 8000` (เปิด/ปิดผ่าน `Play_DnD.bat` และ `Stop_DnD.bat`)
- **Stack**: Python 3.14 + FastAPI (`api/`) + React/Vite offline-first SPA (`frontend/`) + modular facades (`state/`, `combat/`, `dungeon/`, `llm/`, `validators/`, `ui/`)

---

## 2. สรุปสิ่งที่ทำไปแล้วทั้งหมดในแชทนี้ (35 Commits: `7f8fe4e` → `fe272fd`)

### 2.1 UI Redesign Phase 4–6 & Cleanup
- `7f8fe4e` — Phase 4 `/combat`, End Turn dialog, Death Save (D10), 3 defeat outcomes (D1)
- `2198901` — Offline SVG D20 dice roll animation ใน `RollModal` และ combat
- `2fe5adb` — Phase 5 full pages (NPC / Pickpocket, Town, Travel, Rest, Settings) + D23
- `aa27540` — Clear stale suggestions on travel & include quest XP in Drawer
- `3ba8087` — Phase 6 `/prison`, Level-Up modal (D4), mobile 390px polish, `/shell-preview` cleanup
- `dc35324` — Pin StatusBar, SideRail, และ composer ให้ scroll เฉพาะข้อความตรงกลาง + render bold markdown
- `99eea7f` — ลบ dev scaffolding `DND_DEV_SHELL_PREVIEW` และ `DEV_CLEANUP_TODO`

### 2.2 D21 Cloud-First AI Engine & In-Game Console
- `27349dd` — OpenAI-compatible provider (Groq / OpenRouter / DeepSeek / custom), cloud auto-failover, single-pass narration + state extraction, Thai fluency & 18+/Mature content controls
- `8eec746` — In-game AI Playground test console ที่รู้บริบท DM prompt และโหมด 18+
- `f28c703` — Cap Groq `qwen3` `max_tokens` ให้อยู่ใต้ 1000 OTPM และ auto-retry กรณี 429 ช่วงสั้น

### 2.3 Gameplay Polish, Maps, OOC Ask DM, Undo & Launchers
- `f8ce200` — Freeform DC-2 reasoning bonus, แยกลำดับการทอย (`d20 + Bardic + Guidance + ability`), แสดงและตัดแต้ม Bardic Inspiration / resource charges, Party UI
- `bcde1f6` — แสดงปาร์ตี้สหายใน scene NPC pills และแสดง class resource charges
- `b190563` — แยก NPC ที่อยู่ในฉากจริงออกจากพื้นที่, กระดานภารกิจไทยหลากหลาย + AI refresh, `complete_quest`
- `f7a2e47` — เพิ่ม `Play_DnD.bat` และ `Stop_DnD.bat`
- `f573adf` — D23 World Node Map แบบ interactive บน `/travel` และ 4-layer 2D Battlemap บน `/combat`
- `8cb9fcb` — OOC Ask DM (Hint) whisper panel + 5-turn Undo stack บน `/scene`
- `d4d5b4e` — แก้ `Play_DnD.bat` / `Stop_DnD.bat` เป็น CRLF pure ASCII + ตรวจ port 8000 เสถียรขึ้น
- `a7607b4` — อัปเดต README, archive เอกสารเก่า, ย้าย `setup.py`, ignore `.agents`

### 2.4 48 Subclasses, Lv.1–12, Feats & Manual Spell Picker
- `5fe2fa9` — ขยายเป็น **48 BG3/5e subclasses** (รวม Warlock Hexblade, Paladin Oathbreaker, Oath of the Crown ฯลฯ), เลเวล **1–12**, **12 feats**, และหน้าเลือก/สลับเวทเองตอนอัปเลเวล (ยังไม่ทำ Multiclassing)

### 2.5 Living World Bundle
- `d849eee` — Weather ผูกเวลา, persistent room surfaces, traps, NPC schedules, faction reputation, Persuasion shop haggling, companion approval thresholds, multi-phase boss fights

### 2.6 Party, Companions, Long-Term Memory & Campfire
- `ecfea88` — Reconcile active `scene_npcs`, อนุญาต NPC stats เป็น `null`, แยก NPC ในพื้นที่ออกจาก prompt
- `183dbaf` — แก้ `get_cloud_failover_chain` args และ provider kwargs ใน OOC Ask DM และ AI board refresh
- `cf6a5e9` — แสดง class, level, ability scores, attacks, gated secret ของสหาย; infer class อัตโนมัติให้ NPC ที่ AI สร้าง (เช่น Elara Vane → Fighter)
- `61eed3c` — เลือกให้สหายในปาร์ตี้ทอย skill check ใน `RollModal` ได้โดยใช้ class proficiencies ของสหาย
- `9470711` — Companion level-up sync ตามผู้เล่น, ส่ง/ถอดอาวุธและเกราะให้สหาย, และควบคุมสหายเดิน/ตีเองใน `/combat`
- `3854cf0` — Rolling campaign chronicle รองรับ 100+ เทิร์น, compaction, และแท็บ Codex ใน Drawer
- `0e8e2b6` — Campfire cutscene dialogue ภาษาไทยบน `/rest` + ปลดล็อก personal quest (`personal_{cid}`)
- `bb48e96` — อนุญาตบัพ `Guidance` และ `Bardic Inspiration` บนการทอยของสหายใน `RollModal`

### 2.7 Enemy Scaling Lv.1–12 & Bosses
- `b85e270` — ขยายขอบเขตศัตรูเป็น Lv.1–12, เพิ่ม **10 มอน/บอส CR 3–10** ใน `data/catalogs/monster_catalog.json`, เปิด `generated_monsters` ใน single-pass JSON, แสดง `CR` และ badge `บอส · เฟส 2` บน `EnemyGrid.tsx`

### 2.8 Combat UX Overhaul, BG3 Death Saves, Post-Combat Epilogue, D20 Overlay & Anti-Looping
- `d05805d` — Pin `.scene-status-dock` (stream/pending banner + toast) เหนือ composer, เพิ่ม SSE terminal guard, ตัดคำเชื่อมไทยท้ายชื่อ NPC (`แม่ชีเอเลนอร์และ`)
- `966a448` — รวม UX `/combat` แบบ BG3 Party Switcher + single switched `CombatActionPanel`, เพิ่ม `COMPANION_CLASS_SKILLS` 12 คลาส (รวม Fighter `Second Wind`), แก้ปุ่ม disabled/contrast
- `6e5e25b` — แก้ HTTP 500 ตอนสหายโจมตีเอง (`resolve_attack` + `format_combat_event_th` tuple + boss phase `narration`)
- `fc86d7e` — BG3 Death Saves: คุมสหายได้แม้ผู้เล่นล้ม + ปุ่ม `Help` / `Potion` (`revive_player`), มอนสเตอร์โจมตีสหายจริงระหว่างรอบ Death Save, และเล่าฉากควันหลงหลังสู้จบอัตโนมัติ (`pending_narration.auto_narrate`)
- `504e9e9` — `CombatDiceOverlay.tsx` ป๊อปอัปทอย D20 กลางจอแบบ BG3 + `pendingVictory` hold ตอนตีปิดฉาก, ย้าย roll banner เข้ามุมมอง, เพิ่ม Tier 1 Rule 6 `ADVANCE THE PLOT EVERY TURN` + `frequency_penalty: 0.35` & `presence_penalty: 0.3` ใน streaming calls ของ Groq/OpenAI-compat

### 2.9 Custom Opening Scenario ตอนสร้างตัวละคร
- `fe272fd` — Step 5 ใน `/create` มีช่องกรอกเหตุการณ์เริ่มต้น (optional) + 3 preset (รวม "กองคาราวานถูกซุ่มโจมตี" ที่เหลือรอดกับสหายหญิง), inject `opening_scenario` เข้า Tier 1 prompt, และยิง auto opening narration ทันทีที่เข้า `/scene`

---

## 3. รายการปัญหาที่เจอทั้งหมด (แยกเป็น 3 หมวด)

### หมวด A: แก้แล้วและยืนยันด้วย Unit Tests / Visual QA แล้ว

| # | ปัญหา / สาเหตุ | การแก้ & Commit | การยืนยัน |
|---|---|---|---|
| A1 | สหายโจมตีเองใน `/combat` ได้ HTTP 500 (`resolve_attack()` ขาด arg `attack`, เอา tuple จาก `format_combat_event_th` ไปต่อ string, อ่าน boss phase key ผิด `message_th` แทน `narration`) | `966a448`, `6e5e25b` | `tests/test_companion_manual_attack_fix.py` PASS |
| A2 | ขาด `import copy` ใน `api/routers/combat.py` หลังเพิ่ม `class_skill` | `966a448` | `run_tests.py` PASS |
| A3 | หน้า `/scene` ดูเหมือนค้างหลัง LLM 429/timeout เพราะ `<StreamStatusBanner>` / toast / `pending_narration` เลื่อนหายไปด้านบน และ SSE ไม่มี terminal-event guard | `d05805d` | Visual QA `/scene` PASS + มีปุ่ม "พิมพ์ใหม่" |
| A4 | ระบบตรวจจับ NPC ไทยจับคำเชื่อมท้ายชื่อติดมาด้วย (เช่น `แม่ชีเอเลนอร์และ`) | `d05805d` (`_THAI_NAME_TAIL_SPLIT_RE`) | `tests/test_scene_thai_npc_tail_fix.py` PASS |
| A5 | `serialize_round_summary` ในรอบ Death Saves ส่ง key ผิด (`{"round", "round_results"}` แทน `{"round_num", "significant", "routine"}`) | `fc86d7e` | `tests/test_death_save_combat_and_post_epilogue.py` PASS |
| A6 | หน้า `/combat` มี action panel ซ้ำซ้อนระหว่างผู้เล่นกับสหาย และปุ่ม `.btn-gold:disabled` ดูสว่างเหมือนกดได้ | `966a448` | Visual QA `/combat` PASS |
| A7 | `get_cloud_failover_chain` arg mismatch และ provider kwargs ผิดใน OOC Ask DM / AI board refresh | `183dbaf` | `run_tests.py` PASS |
| A8 | `scene_npcs` ดึง NPC จากทั้งพื้นที่มาปนอยู่ในฉากเดียว และ stats ของ NPC ที่เป็น `null` ทำให้พัง | `ecfea88` | `run_tests.py` PASS |
| A9 | `sync_companions_level` ลำดับ `base_proficiency_bonus` ผิด, personal quest ID ไม่ตรง (`personal_{cid}`), Groq 1000 OTPM burst error | `9470711`, `0e8e2b6`, `f28c703` | `run_tests.py` PASS |
| A10 | `Play_DnD.bat` เปิดไม่ขึ้นใน terminal ของเครื่องผู้ใช้ (encoding / CRLF / port check) | `d4d5b4e` | แก้เป็น CRLF pure ASCII |

### หมวด B: แก้ในโค้ดและผ่าน Unit Test แล้ว แต่ **"ยังไม่ชัวร์ 100%"** (ต้องลองเล่นจริง / ยิง LLM จริง)

1. **Groq `qwen/qwen3.8-27b` + `frequency_penalty: 0.35` & `presence_penalty: 0.3` (`504e9e9`)**
   - ผ่าน mock unit test แล้ว แต่ยังไม่ได้ยิง Groq API จริง
   - **ต้องเช็ค**: (ก) Groq ยอมรับ 2 parameter นี้บน `qwen/qwen3.8-27b` โดยไม่คืน HTTP 400 หรือไม่ และ (ข) อาการเล่าวนซ้ำย่อหน้าเดิม (เคสแม่ชีเอเลนอร์) หายจริงหรือไม่
2. **`CombatDiceOverlay` + `pendingVictory` hold (`504e9e9`)**
   - Build และ static check ผ่านแล้ว แต่ยังไม่ได้เล่นฉากสู้จริงในเบราว์เซอร์เพื่อดูจังหวะเด้งเต๋า D20 และจังหวะค้างก่อนเข้าหน้าชัยชนะ
3. **BG3 Death Saves + Companion Revive (`Help` / `Potion`) + Enemy turns (`fc86d7e`)**
   - ผ่าน API integration test แล้ว (`test_death_save_combat_and_post_epilogue.py`) แต่ยังไม่ได้ลองลง 0 HP จริงในเบราว์เซอร์เพื่อตรวจ UX ทุกปุ่ม
4. **Auto Post-Combat DM Epilogue (`fc86d7e`)**
   - ผ่าน backend test แล้ว แต่ยังไม่ได้ลองชนะไฟต์จริงแล้วกด "กลับสู่ฉาก" พร้อมยิง LLM จริง
5. **Custom Opening Scenario + Auto Opening Narration + Auto Companion Recruit (`fe272fd`)**
   - Visual QA หน้า `/create` Step 5 และ backend test ผ่านแล้ว แต่ยังไม่ได้ลองสร้างตัวจริงแล้วยิง LLM เปิดฉากจริงว่า AI ใส่ `recruit_companion_id` / สร้างสหายหญิงจากคาราวานให้อัตโนมัติแม่นแค่ไหน
6. **Enemy Scaling Lv.6–12 & `generated_monsters` + Boss Phase 2 Badge (`b85e270`)**
   - ผ่าน unit test แล้ว แต่ยังไม่ได้ลองสู้บอส Phase 2 จริงบน `/combat`
7. **Gold button text contrast tweak บน `CombatActionPanel` (`966a448`)**
   - Rebuild และ offline scan ผ่านแล้ว แต่ไม่ได้แคป screenshot ซ้ำหลังปรับ contrast เล็กน้อย

### หมวด C: ปัญหาและข้อจำกัดที่ยังค้างอยู่ (Known Open Issues / Limitations)

1. **`data/gemini_config.json` (gitignored)** ตั้งโมเดลเป็น `"gemini-3.6-flash"` ทำให้ failover จาก Groq → Gemini ล้มเหลว/timeout ใน log จริง
   - **วิธีแก้**: เปิดหน้า `/settings` แล้วเปลี่ยนเป็นโมเดล Gemini ที่มีจริง (เช่น `gemini-2.5-flash`)
2. **Groq Free Tier 1000 OTPM Limit + Fallback Extraction Error**
   - ถ้ายิงเทิร์นติดๆ กันยังติด HTTP 429 ได้
   - เมื่อ single-pass ล้มเหลว สาย fallback `extract_state_updates` ยังพยายามเรียก Ollama ซึ่งเครื่องนี้ไม่ได้เปิด/ติด `"Direct IP access is not allowed (status code: 400)"`
   - **งานแนะนำถัดไป**: แก้ fallback `extract_state_updates` ให้วิ่งตาม cloud failover chain แทน Ollama เมื่อตั้งค่าเป็น cloud-first
3. **เซฟเก่า `world_saves/STAR_world.json` (gitignored)** ยังมี NPC ขยะ 2 ตัวที่ถูกบันทึกไว้ก่อนแก้ regex (`แม่ชีเอเลนอร์และ`, `Mother Elena`)
   - เทิร์นใหม่จะไม่สร้างเพิ่มแล้ว แต่ถ้าอยากสะอาดต้องลบออกจากไฟล์เซฟหรือสร้างตัวละครใหม่
4. **`tests/phase4_tests.py` มี pre-existing unseeded random flake**
   - เคยตก `Round 1 combat not ended` 1 ใน 5 รอบที่รันเดี่ยวเพราะสุ่มดาเมจ ไม่ได้เกิดจากโค้ดใหม่ (รอบล่าสุดใน `run_tests.py` ผ่านปกติ) และไม่ได้แก้ไฟล์เทสเก่าตามกฎ
5. **Local commits ยังไม่ได้ `git push`**
   - Sandbox ติด TLS `SEC_E_UNTRUSTED_ROOT` → ผู้ใช้ต้องรัน `cd C:\DnD; git push` จาก PowerShell เครื่องตัวเอง
6. **Backlog / ไอเดียที่คุยไว้แต่ยังไม่ทำ**
   - Prologue / Level 0 mode (เริ่มแบบไม่มีสกิลก่อนเลือกคลาส)
   - Multiclassing (ตอนนี้รองรับ single-class Lv.1–12 เท่านั้น)
   - กติกาหนี/เจรจายุติการต่อสู้กลางไฟต์ (Flee / Parley)
   - อัปเดต `docs/PROGRESS.md` ให้ตรงสถานะล่าสุด

---

## 4. คู่มือส่งต่อสำหรับแชทใหม่ หรือเอเจนต์ตัวอื่น (เช่น Codex / GPT)

### 4.1 ไฟล์ที่ต้องสั่งให้อ่านก่อนแก้โค้ด
1. `GEMINI.md` (กฎเหล็กของโปรเจกต์)
2. `docs/SESSION_HANDOFF_2026-12-27.md` (ไฟล์นี้)

### 4.2 กฎเหล็กของโปรเจกต์ (ห้ามฝ่าฝืน)
- **Facade architecture**: โมดูลระดับบน (`state_manager.py`, `combat_manager.py`, `dungeon_manager.py`, `llm_handler.py`, `validation.py`, `app.py`) เป็น facade เท่านั้น ให้ใส่ logic ใหม่ใน package submodule (`state/`, `combat/`, `dungeon/`, `llm/`, `validators/`, `ui/`) แล้ว re-export ผ่าน facade; ห้าม submodule import facade ของตัวเองที่ top-level
- **Base layer**: ใช้ `rules.py` และ `paths.py` (`BASE_DIR`, `DATA_DIR`, `CATALOG_DIR`) ห้าม hardcode path
- **Offline-only UI**: ห้ามใส่ CDN, Google Fonts, `@import url(http...)`, external URLs, italics, หรือ Thai letter-spacing ใน `frontend/` / `ui/`
- **LLM Gateway**: ทุก FastAPI endpoint ใน `api/` ที่เรียก narrative generation ต้องผ่าน `api/llm_service.py` (หรือ `allow_fallback_narrative=False`) เพื่อไม่ให้ fallback prose กลบ error จริง
- **Unit tests**: ห้ามแก้หรือลบ unit test เก่าเพื่อให้ผ่าน — เพิ่มเทสใหม่เท่านั้น (ถ้าขัดกับ spec ใหม่จริงต้องอธิบายและขออนุญาตผู้ใช้ก่อน)
- **Secrets**: ห้าม commit `data/gemini_config.json`, `data/groq_config.json`, `saves/`, `world_saves/`, `.agents/`
- **Windows PowerShell 5.1**: ใช้ `;` และตรวจ `$LASTEXITCODE` ห้ามใช้ `&&` หรือ `||`

### 4.3 คำสั่งตรวจสอบก่อน Commit ทุกครั้ง
```powershell
py -3.14 -X utf8 run_tests.py
npm --prefix frontend run build
py -3.14 -X utf8 scripts/scan_offline_ui.py
git status -s
```
และถ้าจะ push ขึ้น GitHub (รันจาก PowerShell เครื่องผู้ใช้):
```powershell
cd C:\DnD; git push
```

### 4.4 ลำดับงานแนะนำถ้าจะเริ่มแชทใหม่
1. Push โค้ดขึ้น GitHub (`cd C:\DnD; git push`) และแก้โมเดล Gemini ใน `/settings`
2. ไล่ทดสอบรายการ **หมวด B** ด้วยการเล่นจริง + ยิง Groq API จริง (สำคัญสุด: เช็ค `frequency_penalty`/`presence_penalty` กับ `qwen/qwen3.8-27b` และอาการเล่าวน)
3. แก้สาย fallback `extract_state_updates` ให้ใช้ cloud failover แทน Ollama เมื่อตั้งค่า cloud-first
4. ล้าง NPC ขยะเก่าใน `world_saves/STAR_world.json` หรือเริ่มตัวละครใหม่ด้วย Custom Opening Scenario
