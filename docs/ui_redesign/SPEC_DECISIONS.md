# SPEC_DECISIONS.md — Addendum & Resolved Design Decisions

วันที่: 2026-11-29 · สถานะ: บังคับใช้คู่กับ `UI_SPEC.md` (ห้ามแก้ `UI_SPEC.md` โดยตรง ให้ยึดไฟล์นี้แทนในข้อที่ทับซ้อน)

## ลำดับความสำคัญสูงสุด (เมื่อข้อมูลขัดกัน)
1. **โค้ดเกมจริง (Python engine)**
2. **`docs/ui_redesign/SPEC_DECISIONS.md` (ไฟล์นี้)**
3. **`docs/ui_redesign/UI_SPEC.md`**
4. **`docs/ui_redesign/mockup_final_55p.pdf`**
5. HTML เดิมใน `docs/ui_redesign/` (ดูโครง JSX/CSS เท่านั้น)

---

## รายการคำตัดสิน (D1 – D20)

- **D1**: ไม่มีสถานะ "ตายถาวร" ในเกม ผลแพ้มี 3 แบบตาม `resolve_downed_outcome()`:
  `robbed_and_left` / `captured` / `rescued_by_npc` (ฟื้น `max(1, max_hp//2)`)
  ตัดหน้า "ตายแล้ว" และ flag `isDead` ออกจากแผน; เพิ่มหน้า `rescued_by_npc` (ภาพไม่มี เขียนเป็นพฤติกรรม)
  `robbed`: แสดงทองที่เสีย (`penalty.gold_lost`) ของที่เสีย (`items_lost` เฉพาะที่ไม่ได้สวม)
  HP ตอนฟื้น = 1 (`penalty.relocated_to` = ห้องที่ไปฟื้น)

- **D2**: ความสัมพันธ์ NPC ช่วงจริง `-100..+100` (เริ่ม `0`) แสดงเป็นตัวเลขมีเครื่องหมาย `"ความสัมพันธ์ +0"`
  ถ้า NPC มีความลับ: แสดง `"ความลับเปิดที่ 15"` + หลอด `min(max(n,0),15)/15`; ค่า `15` ต้องมาจากโค้ด
  สหายในปาร์ตี้ใช้ `companions_approval` `0..100` แสดงแยก ห้ามปน

- **D3**: พักสั้น/พักยาว: คำอธิบายผลต้องสร้างจาก `preview_rest_time()` / `perform_short_rest()` ผ่าน serializer
  ห้ามฮาร์ดโค้ดข้อความ (พักสั้นจริง: HP 50%, รีชาร์จ Second Wind/Action Surge/Superiority/Channel\*, Warlock slots)
  ซุ่มโจมตี: พักยาวนอกเมือง 25% พักสั้น 15% (เฉพาะห้องที่ไม่ปลอดภัย) แสดงเป็นป้ายเตือนโดยดึงจากโค้ด

- **D4**: สายย่อยเลือกตอนสร้างตัวละคร Lv.1 ทุกคลาส (ขั้น 2) ไม่มีหน้าเลือกสายย่อยที่ Lv.3
  Level Up modal มีเฉพาะ: สรุปสิ่งที่ได้อัตโนมัติ + Lv.4 เลือก +2 ค่าพลัง (เพดาน 20 แบบ `+2` หรือ `+1/+1`) หรือ Feat 1 จาก `BG3_FEATS` (6 รายการ)
  ทริกเกอร์ทันทีเมื่อ XP ถึงเกณฑ์ ไม่ต้องพัก

- **D5**: ความเร็ว (ft) ต้องมาจาก `races_catalog.json` ผ่าน serializer (Dwarf/Halfling = 25) ห้ามฮาร์ดโค้ด 30

- **D6**: ขั้น 4 สร้างตัวละคร: เพดาน Cantrip = `cantrips_known` จาก `classes_catalog.json`
  เวท Lv.1: โค้ดไม่มีเพดานเลือก → แสดงรายการเริ่มต้นแบบอ่านอย่างเดียว (ตามที่ `derive_stats()` ให้จริง) ยังไม่ทำ picker
  ก่อนทำ ตรวจว่า `derive_stats()` ให้เวทอะไรบ้างจริง แล้วรายงานให้ Met ตัดสินว่าจะเพิ่ม picker (ต้องแก้กฎเกม) หรือไม่

- **D7**: ไม่สร้างปุ่ม "หนี" และกล่องยืนยันหนี จนกว่า Met อนุมัติเพิ่มกฎหนีใน `combat/` (ตัดสินตอนเริ่มช่วง 4)
  เว้นช่องในแผงปุ่ม combat ไว้

- **D8**: อนุมัติ: เพิ่ม `pending_state_extraction {user_input, narrative}` ในเซสชัน/`world_state` เมื่อสตรีมเนื้อเรื่องจบ
  สำหรับ `POST /api/scene/retry-state` (ยิงเฉพาะ `extract_state_updates`) ต้องย้อนกลับไปใช้กับเซฟเก่าได้ (ค่าเริ่มต้น `None`)
  ทำในช่วง 3 พร้อมเทส

- **D9**: ติดคุก/ถูกจับ ใช้ชื่อและ flow ตามโค้ด:
  - คดีเมือง (`captivity_reason=="crime"`): `serve_prison_time()` / `attempt_lockpick_escape()` (2 ทอยต่อกัน SoH DC14 → Stealth DC13)
  - เชลยหลังแพ้ไฟต์: `attempt_escape()` DEX DC15 (ใช้ Heroic Inspiration ทอยซ้ำได้ตามโค้ด)
  - ก่อนเข้าคุก (ยามเข้าจับ): `attempt_guard_persuasion()` CHA DC15 / `pay_bounty()`
  เมื่ออยู่ในห้องขังแล้วของถูกยึด (`confiscated_items`) ไม่มี "จ่ายค่าหัว" ในห้องขัง

- **D10**: ฟังก์ชันที่ทอยและแก้ state ทันที (`attempt_pickpocket`, `attempt_lockpick_escape`, Death Save ใน `resolve_round`)
  ห้ามแก้กฎเกมให้ผ่าน `RollModal` ตอนนี้: ใช้ "การ์ดผลทอย" หลังทอย (แสดง `d20+โบนัส=รวม` ผ่าน/พลาด DC) ไม่มีปุ่มทอยซ้ำ
  ยกเว้นฟังก์ชันที่โค้ดรองรับ reroll อยู่แล้ว (`attempt_escape`) ให้ใช้ปุ่ม Heroic Inspiration ตามเดิม
  Death Save: ปุ่ม "ทอย Death Save" เรียกรอบต่อสู้ที่ `resolve_death_save()` แล้วแสดงผลจาก log

- **D11**: Nat 20/Nat 1 ในทักษะ ผ่าน/พลาดอัตโนมัติจริง (`resolve_check`) ให้แสดงป้ายได้ แต่ใช้คำว่า
  `"Natural 20 · ผ่านอัตโนมัติ"` / `"Natural 1 · พลาดอัตโนมัติ"` (ไม่ใช้ "สำเร็จขั้นสูงสุด/พลาดอย่างหนัก")
  และยังต้องมีบรรทัด `"รวม ... · ผ่าน/พลาด DC"` เหมือนสถานะอื่น

- **D12**: กระดานภารกิจ: การ์ดปกติ 3 ใบ (`bounty`, `delivery`, `rumor`) งานไกล่เกลี่ยสร้างเมื่อกดขอ (`post_mediation_quest`)
  ดังนั้นเป็นปุ่ม `"ขอรับงานไกล่เกลี่ยข้อพิพาท"` เมื่อกดแล้วค่อยปรากฏการ์ด (mockup 4 ใบเป็นภาพรวม ไม่ใช่สถานะเริ่มต้น)

- **D13**: การ์ดข่าวลือ: แสดงชื่อ + คำอธิบาย ไม่มีแถวรางวัล ห้ามบอกว่ามีขุมทรัพย์/เท่าไร

- **D14**: แท็บภารกิจ: แสดง `status` (`active`/`completed`) + `objectives` เป็น checklist (`done`) ไม่มีระบบปักหมุด/ติดตาม

- **D15**: `"รีเซ็ตค่าแนะนำ"`: กล่องยืนยันต้องบอกว่า ล้างสถานะระงับ/คูลดาวน์ของ Gemini และ Groq, ไม่ลบ API key,
  และจะสลับ engine ที่ใช้ตามลำดับ `gemini→groq→ollama` เท่าที่มีคีย์

- **D16**: SSE `done` ต้องส่ง `suggestions_status: "ok" | "missing" | "malformed"` และใช้ `raw_suggestions` (ไม่ใช้ `suggestions` default 3 อัน)
  ถ้าไม่ `ok` → แสดง `"ไม่มีตัวเลือกแนะนำ พิมพ์เองได้"` ช่องพิมพ์เปิด

- **D17**: เวทที่ร่ายนอกไฟต์ได้: จำแนกใน `api/serializers.py` จาก `type in (heal,buff,utility)` และ `target_type` ไม่ใช่ศัตรู + เทสครอบ

- **D18**: อัปคาสต์รองรับแล้ว (`cast_spell` `upcast_level`) → UI ร่ายเวทต้องมีตัวเลือกสล็อต (ค่าเริ่มต้น = ต่ำสุดที่ใช้ได้)

- **D19**: เกณฑ์ `long_wait` = 8 วินาที (ชั่วคราว ปรับเมื่อวัด TTFT จริง) TTFT Ollama: ยังไม่ได้วัด ห้ามประมาณ

- **D20**: ชื่อ Defense/Defence: แสดงตามที่ catalog ให้ ห้ามฮาร์ดโค้ดการสะกด

---

## บันทึกแนวทางที่จดไว้สำหรับเฟสถัดไป (Deferred / Backlog)

- **D21 (Deferred — จดไว้ก่อน ยังไม่ลงโค้ดจนกว่าจบงาน UI หลัก):**
  - **ทิศทาง LLM Engine:** เลิกบังคับ Ollama 100% offline (ข้อจำกัด RTX 3050 Laptop 4GB VRAM) เปลี่ยนเป็น **Cloud-First / Multi-Provider** โดยเก็บ Ollama ไว้เป็นทางเลือกเสริม (ไม่ลบโค้ดหรือเทสเดิม) ส่วน UI/ฟอนต์/เซฟ/กฎ 5e ยังคง offline-local 100%
  - **ภาษา:** ใช้โมเดลที่คุยและเล่าเรื่องภาษาไทยได้โดยตรง (ไม่ใช้แนวทาง LLM อังกฤษ + แปล)
  - **โทนเนื้อหา:** รองรับการสนทนาและบทบาทสมมติแนว **18+ / Mature (รวมเรื่องเพศ/ความสัมพันธ์ผู้ใหญ่)** ได้ในลักษณะเดียวกับ Groq
  - **การคุมค่าใช้จ่าย & เล่นได้ยาวไม่ติดโควต้า:** เป้าหมายคือ **ฟรีหรือประหยัดที่สุด** แนวทางที่จดไว้คือ:
    1. ใช้ **Single-Pass** (`SINGLE_PASS_DIRECTIVE`) ลดจำนวน call ต่อเทิร์นลง 50%
    2. เพิ่ม **OpenAI-Compatible Provider** + **Failover Chain** (เช่น Groq / OpenRouter / โมเดลไทยหรือโมเดลฟรี-ราคาถูกที่รองรับเนื้อหาผู้ใหญ่) เพื่อสลับอัตโนมัติเมื่อติด rate limit

- **D22 (Deferred — ทำหลังจบงาน UI หลักและระบบอื่นๆ เสร็จแล้ว):**
  - **โหมดเสริม "Prologue / Level 0 Mode":** โหมดเริ่มเกมแยกจากการสร้างตัวละคร Lv.1 ปกติ — ผู้เล่นเริ่มจากคนธรรมดาที่ยังไม่มีคลาส แล้วเล่นผ่านฉากนำเรื่อง (Prologue) ให้เหตุการณ์และการตัดสินใจในเนื้อเรื่องเป็นตัวปลดล็อก/กำหนดคลาส Lv.1 (ต้องออกแบบกฎและสเปกย่อยแยกต่างหากในอนาคต ไม่แก้ระบบสร้างตัวละคร Lv.1 ปัจจุบัน)

- **D23 (Deferred — Phase 7: Top-Down Procedural Tilemap Battlemap & World Node Map):**
  - แยกหน้าที่ตามจังหวะการเล่นเพื่อให้ AI เล่าเรื่องและสร้างห้องใหม่ได้ไม่จำกัด ไม่ถูกขังด้วยแผนที่ตายตัว:
    - `/scene`: ใช้ **Theater of the Mind** (เล่าเรื่องอิสระ 100%) — อนาคตหลัง **D21** สามารถเสริมภาพปกบรรยากาศห้องแบบแคชในเครื่องได้
    - `/travel`: **World Node Map** วาดจุดเชื่อมต่อห้องอัตโนมัติจาก `visited_rooms` + `dynamic_rooms` ขยายตามโลกที่ AI สร้าง
    - `/combat`: **Full 2D Grid Procedural Tilemap Battlemap (`10×8` ช่อง, 5ft/ช่อง)** แบบ Top-Down คล้าย Unity 2D Tilemap แบ่ง 4 Layer: (1) Ground Tilemap (2) Hazard & Terrain Tilemap (`chasm`, `high_ground`, `surface`, กำแพง) (3) Props & Interactive Objects (`loose_boulder`, ต้นไม้, คบเพลิง) (4) Entities & VFX — ใช้ Tile Palette แบบ Offline ~8–10 ธีม ประกอบใหม่ตามแท็กของห้อง/AI (`biome`, `near_chasm`, `acid_pool`, `high_ground`, `room_surface`, `interactive_objects`) โดยเพิ่มโมดูล `combat/grid.py` แบบ opt-in / backward-compatible ไม่กระทบเทสเดิม
