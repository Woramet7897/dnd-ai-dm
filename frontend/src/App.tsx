import { Navigate, Route, Routes } from 'react-router-dom';
import { AppShell } from './components/layout/AppShell';
import { GameProvider } from './context/GameContext';
import { CharacterCreatePage } from './pages/CharacterCreatePage';
import { CombatPage } from './pages/CombatPage';
import { NpcPage } from './pages/NpcPage';
import { PrisonPage } from './pages/PrisonPage';
import { RestPage } from './pages/RestPage';
import { ScenePage } from './pages/ScenePage';
import { SettingsPage } from './pages/SettingsPage';
import { StartLoadPage } from './pages/StartLoadPage';
import { TownPage } from './pages/TownPage';
import { TravelPage } from './pages/TravelPage';

export default function App() {
  return (
    <GameProvider>
      <Routes>
        <Route element={<AppShell />}>
          <Route path="/" element={<Navigate to="/start" replace />} />
          <Route path="/start" element={<StartLoadPage />} />
          <Route path="/create" element={<CharacterCreatePage />} />
          <Route path="/scene" element={<ScenePage />} />
          <Route path="/combat" element={<CombatPage />} />
          <Route path="/prison" element={<PrisonPage />} />
          <Route path="/npc/:id" element={<NpcPage />} />
          <Route path="/town" element={<TownPage />} />
          <Route path="/travel" element={<TravelPage />} />
          <Route path="/rest" element={<RestPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/start" replace />} />
        </Route>
      </Routes>
    </GameProvider>
  );
}
