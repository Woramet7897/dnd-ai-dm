# Dev-Only Scaffolding Cleanup Checklist (Delete Before Final Release)

The following Phase 1B development preview items MUST be deleted once `/scene` is implemented in Phase 3:

1. **`frontend/src/App.tsx`**:
   - Delete `ShellLoadedPlaceholder` component and `<Route path="/shell-preview" ... />`.
2. **`frontend/src/pages/StartLoadPage.tsx`**:
   - Replace `if (devShellPreviewEnabled) navigate('/shell-preview')` with `navigate('/scene')` (or `/combat` when `is_combat_active` is true).
3. **`frontend/src/context/GameContext.tsx`**:
   - Remove `devShellPreviewEnabled` / `setDevShellPreviewEnabled` and `VITE_DEV_SHELL_PREVIEW`.
4. **`api/routers/engine.py` & `api/schemas.py` & `frontend/src/api/client.ts`**:
   - Remove `is_dev_shell_preview_enabled()`, `DND_DEV_SHELL_PREVIEW`, `DND_DEV_MOCK_ENGINE_STATUS`, and `dev_shell_preview_enabled` field on `EngineStatusDTO`.
5. **Delete this file (`api/DEV_CLEANUP_TODO.md`)** once items 1–4 are removed.
