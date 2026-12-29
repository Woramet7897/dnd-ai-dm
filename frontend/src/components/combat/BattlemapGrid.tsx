import { useMemo, useState } from 'react';
import {
  BattlemapDTO,
  BattlemapEntityDTO,
  BattlemapPropDTO,
  BattlemapReachableTileDTO,
} from '../../api/client';

interface BattlemapGridProps {
  guided?: boolean;
  danger?: { x?: number | null; y?: number | null; radius_ft?: number | null };
  battlemap: BattlemapDTO;
  selectedTargetId: string | null;
  busy: boolean;
  canMove: boolean;
  onMoveTile: (x: number, y: number) => void;
  onSelectTarget: (enemyId: string) => void;
  reachableOverride?: BattlemapReachableTileDTO[];
  movementRemainingOverride?: number;
  activeActorLabel?: string;
  actorId?: string;
  onActor?: (id: string) => void;
  onProp?: (id: string) => void;
}

const TERRAIN_LABEL_TH: Record<string, string> = {
  floor: 'พื้นปกติ',
  wall: 'กำแพง (เดินผ่านไม่ได้)',
  pillar: 'เสา / ที่กำบัง',
  chasm: 'เหวลึก (ตกตาย)',
  high_ground: 'พื้นที่สูง (+2 โจมตี / ได้เปรียบ)',
  water: 'น้ำตื้น (เดินยาก x2)',
};

const SURFACE_LABEL_TH: Record<string, string> = {
  fire: 'ไฟไหม้',
  grease: 'คราบน้ำมัน',
  ice: 'น้ำแข็งลื่น',
  water: 'น้ำขัง',
  acid: 'กรดกัดกร่อน',
};

function renderPropSvg(kind: string, biome: string) {
  switch (kind) {
    case 'brazier':
    case 'campfire': {
      const outer = biome === 'sanctum' && kind === 'brazier' ? '#a56be8' : biome === 'crypt' && kind === 'brazier' ? '#58c98a' : '#e89444';
      const inner = biome === 'sanctum' && kind === 'brazier' ? '#e1c2ff' : biome === 'crypt' && kind === 'brazier' ? '#c9ffe0' : '#ffd98a';
      return (
        <svg viewBox="0 0 24 24" className="bm-prop-svg" aria-hidden="true">
          <circle cx="12" cy="14" r="6" fill="#3a2f29" stroke="#8a6d4b" strokeWidth="1.5" />
          <path d="M12 4 C15 9 16 12 12 15 C8 12 9 9 12 4 Z" fill={outer} />
          <path d="M12 8 C13.5 11 13.5 12.8 12 14 C10.5 12.8 10.5 11 12 8 Z" fill={inner} />
        </svg>
      );
    }
    case 'altar':
    case 'sarcophagus':
      return (
        <svg viewBox="0 0 24 24" className="bm-prop-svg" aria-hidden="true">
          <rect x="4" y="6" width="16" height="12" rx="2" fill="#463e52" stroke="#9a8bb5" strokeWidth="1.4" />
          <line x1="7" y1="12" x2="17" y2="12" stroke="#c9a96a" strokeWidth="1.2" />
        </svg>
      );
    case 'boulder':
      return (
        <svg viewBox="0 0 24 24" className="bm-prop-svg" aria-hidden="true">
          <polygon points="6,17 4,11 9,6 16,7 20,13 15,18" fill="#7c7a74" stroke="#b8b3a8" strokeWidth="1.2" />
        </svg>
      );
    case 'chandelier':
      return (
        <svg viewBox="0 0 24 24" className="bm-prop-svg" aria-hidden="true">
          <circle cx="12" cy="12" r="7" fill="none" stroke="#c9a96a" strokeWidth="1.5" strokeDasharray="3 2" />
          <circle cx="12" cy="5" r="1.8" fill="#ffd98a" />
          <circle cx="19" cy="12" r="1.8" fill="#ffd98a" />
          <circle cx="12" cy="19" r="1.8" fill="#ffd98a" />
          <circle cx="5" cy="12" r="1.8" fill="#ffd98a" />
        </svg>
      );
    case 'cauldron':
      return (
        <svg viewBox="0 0 24 24" className="bm-prop-svg" aria-hidden="true">
          <circle cx="12" cy="13" r="7" fill="#2d2926" stroke="#857f78" strokeWidth="1.4" />
          <circle cx="12" cy="13" r="4.5" fill="#d96b38" />
        </svg>
      );
    case 'fountain':
      return (
        <svg viewBox="0 0 24 24" className="bm-prop-svg" aria-hidden="true">
          <circle cx="12" cy="12" r="8" fill="#2b4f68" stroke="#9db6c4" strokeWidth="1.4" />
          <circle cx="12" cy="12" r="3" fill="#7ac5e8" />
        </svg>
      );
    case 'barrel':
      return (
        <svg viewBox="0 0 24 24" className="bm-prop-svg" aria-hidden="true">
          <circle cx="12" cy="12" r="6.5" fill="#6b4a2e" stroke="#a67c52" strokeWidth="1.4" />
          <line x1="7" y1="12" x2="17" y2="12" stroke="#422c19" strokeWidth="1" />
        </svg>
      );
    case 'shrub':
      return (
        <svg viewBox="0 0 24 24" className="bm-prop-svg" aria-hidden="true">
          <circle cx="9" cy="13" r="5" fill="#2e5437" />
          <circle cx="15" cy="13" r="5" fill="#3a6b44" />
          <circle cx="12" cy="9" r="4.5" fill="#468050" />
        </svg>
      );
    case 'table':
      return (
        <svg viewBox="0 0 24 24" className="bm-prop-svg" aria-hidden="true">
          <rect x="4" y="7" width="16" height="10" rx="1.5" fill="#6b4c30" stroke="#9b7550" strokeWidth="1.2" />
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 24 24" className="bm-prop-svg" aria-hidden="true">
          <rect x="6" y="6" width="12" height="12" rx="2" fill="#5e4934" stroke="#a4845d" strokeWidth="1.2" />
          <line x1="6" y1="6" x2="18" y2="18" stroke="#3c2e20" strokeWidth="1" />
        </svg>
      );
  }
}

export function BattlemapGrid({
  battlemap, danger,
  selectedTargetId,
  busy,
  canMove,
  onMoveTile,
  onSelectTarget,
  reachableOverride,
  movementRemainingOverride,
  activeActorLabel, actorId, onActor, onProp, guided,
}: BattlemapGridProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [hoverInfo, setHoverInfo] = useState<{
    x: number;
    y: number;
    terrain: string;
    surface?: string;
    prop?: BattlemapPropDTO;
    entity?: BattlemapEntityDTO;
    reachable?: BattlemapReachableTileDTO;
  } | null>(null);

  const surfaceMap = useMemo(() => {
    const m = new Map<string, string>();
    for (const s of battlemap.surfaces) {
      m.set(`${s.x},${s.y}`, s.surface_type);
    }
    return m;
  }, [battlemap.surfaces]);

  const propMap = useMemo(() => {
    const m = new Map<string, BattlemapPropDTO>();
    for (const p of battlemap.props) {
      if (p.used) continue;
      m.set(`${p.x},${p.y}`, p);
    }
    return m;
  }, [battlemap.props]);

  const entityMap = useMemo(() => {
    const m = new Map<string, BattlemapEntityDTO>();
    for (const e of battlemap.entities) {
      if (!m.has(`${e.x},${e.y}`) || !e.downed) {
        m.set(`${e.x},${e.y}`, e);
      }
    }
    return m;
  }, [battlemap.entities]);

  const activeReachable = reachableOverride ?? battlemap.reachable_tiles;
  const shownMoveRem = movementRemainingOverride ?? battlemap.player_movement_remaining_ft;
  const reachableMap = useMemo(() => {
    const m = new Map<string, BattlemapReachableTileDTO>();
    for (const r of activeReachable) {
      m.set(`${r.x},${r.y}`, r);
    }
    return m;
  }, [activeReachable]);

  return (
    <section
      className={`battlemap-card bm-biome--${battlemap.biome}`}
      aria-label="แผนที่สนามรบ 2D"
    >
      <div className="battlemap-card__header">
        <div className="battlemap-card__title-row">
          <span className="battlemap-card__kicker">แผนที่ยุทธวิธี 10×8 (1 ช่อง = 5 ft)</span>
          <span className="tag-pill">{battlemap.biome_label_th}</span>
          <span className="tag-pill tabular-nums">
            {activeActorLabel ? `บังคับ ${activeActorLabel} · ` : ''}ระยะเดิน: {shownMoveRem} / {battlemap.player_movement_max_ft} ft
          </span>
        </div>
        {!guided && <button
          type="button"
          className="btn-ghost btn-sm"
          onClick={() => setCollapsed((v) => !v)}
        >
          {collapsed ? 'แสดงแผนที่' : 'ซ่อนแผนที่'}
        </button>}
      </div>

      {!collapsed && (
        <>
          <div className="battlemap-grid-wrap">
            <div
              className="battlemap-grid"
              style={{
                gridTemplateColumns: `repeat(${battlemap.width}, minmax(0, 1fr))`,
              }}
              role="grid"
              aria-label={`ตารางสนามรบ ${battlemap.biome_label_th}`}
            >
              {battlemap.terrain.map((row, y) =>
                row.map((tile, x) => {
                  const key = `${x},${y}`;
                  const surface = surfaceMap.get(key);
                  const prop = propMap.get(key);
                  const entity = entityMap.get(key);
                  const reachable = reachableMap.get(key);
                  const isMoveTarget = Boolean(canMove && !busy && reachable && !entity && !(prop?.interactive && onProp));
                  const isEnemyClickable = Boolean(entity && entity.side === 'enemy' && !entity.downed);
                  const isSelected = Boolean(entity && entity.id === selectedTargetId);
                  const hpPct = entity
                    ? Math.max(0, Math.min(100, Math.round((entity.hp_current / Math.max(1, entity.hp_max)) * 100)))
                    : 0;

                  const handleClick = () => {
                    if (busy) return;
                    if (entity && !entity.downed && entity.side !== 'enemy' && onActor) {
                      onActor(entity.id);
                      return;
                    }
                    if (prop?.interactive && onProp && !entity) {
                      onProp(prop.id);
                      return;
                    }
                    if (isEnemyClickable && entity) {
                      onSelectTarget(entity.id);
                    } else if (isMoveTarget) {
                      onMoveTile(x, y);
                    }
                  };

                  return (
                    <button
                      key={key}
                      type="button"
                      className={[
                        'bm-tile',
                        danger?.x != null && danger.y != null &&
                          Math.max(Math.abs(x - danger.x), Math.abs(y - danger.y)) * battlemap.tile_feet <= (danger.radius_ft ?? 0)
                          ? 'bm-tile--danger' : '',
                        `bm-tile--${tile}`,
                        surface ? `bm-surf--${surface}` : '',
                        isMoveTarget ? 'bm-tile--reachable' : '',
                        isSelected ? 'bm-tile--selected' : '',
                        actorId && entity?.id === actorId ? 'bm-tile--actor' : '',
                        isEnemyClickable ? 'bm-tile--enemy' : '',
                      ]
                        .filter(Boolean)
                        .join(' ')}
                      onMouseEnter={() =>
                        setHoverInfo({ x, y, terrain: tile, surface, prop, entity, reachable })
                      }
                      onFocus={() =>
                        setHoverInfo({ x, y, terrain: tile, surface, prop, entity, reachable })
                      }
                      onClick={handleClick}
                      aria-label={`ช่อง (${x},${y}) ${TERRAIN_LABEL_TH[tile] ?? tile}${
                        entity ? ` มี ${entity.name}` : prop?.interactive ? ` ใช้ ${prop.name}` : ''
                      }${isMoveTarget && reachable ? ` เดินได้ ${reachable.cost_ft} ft` : ''}`}
                    >
                      {/* High ground indicator (hidden when an entity stands here so token badge shows instead) */}
                      {tile === 'high_ground' && !entity && (
                        <span className="bm-tile__hg" aria-hidden="true">
                          ▲
                        </span>
                      )}

                      {/* Layer 3: Prop */}
                      {prop && !entity && (
                        <span
                          className={`bm-prop ${prop.interactive ? 'bm-prop--interactive' : ''}`}
                          title={prop.name}
                        >
                          {renderPropSvg(prop.kind, battlemap.biome)}
                        </span>
                      )}

                      {/* Layer 4: Entity token */}
                      {entity && (
                        <span
                          className={[
                            'bm-token',
                            `bm-token--${entity.side}`,
                            entity.downed ? 'bm-token--downed' : '',
                            isSelected ? 'bm-token--selected' : '',
                          ]
                            .filter(Boolean)
                            .join(' ')}
                        >
                          <span className="bm-token__text">
                            {entity.downed ? '×' : entity.initials}
                          </span>
                          {entity.has_high_ground && !entity.downed && (
                            <span className="bm-token__hg" aria-hidden="true">
                              ▲
                            </span>
                          )}
                          <span className="bm-token__hp-track">
                            <span
                              className="bm-token__hp-fill"
                              style={{ width: `${hpPct}%` }}
                            />
                          </span>
                        </span>
                      )}

                      {/* Reachable subtle dot */}
                      {isMoveTarget && !prop && !entity && (
                        <span className="bm-tile__move-dot" aria-hidden="true" />
                      )}
                    </button>
                  );
                }),
              )}
            </div>
          </div>

          <div className="battlemap-hover-bar" role="status">
            {hoverInfo ? (
              <>
                <span className="tabular-nums bm-hover-coord">
                  ({hoverInfo.x}, {hoverInfo.y})
                </span>
                <span>{TERRAIN_LABEL_TH[hoverInfo.terrain] ?? hoverInfo.terrain}</span>
                {hoverInfo.surface && (
                  <span className="bm-hover-warn">
                    · พื้นผิว: {SURFACE_LABEL_TH[hoverInfo.surface] ?? hoverInfo.surface}
                  </span>
                )}
                {hoverInfo.prop && (
                  <span className="bm-hover-prop">
                    · วัตถุ: {hoverInfo.prop.name}
                    {hoverInfo.prop.interactive ? ' (โต้ตอบได้)' : ''}
                  </span>
                )}
                {hoverInfo.entity && (
                  <span className="bm-hover-entity">
                    · {hoverInfo.entity.name} ({hoverInfo.entity.hp_current}/{hoverInfo.entity.hp_max} HP · AC{' '}
                    {hoverInfo.entity.ac})
                    {hoverInfo.entity.side === 'enemy' && !hoverInfo.entity.downed
                      ? ' · คลิกเพื่อเลือกเป้า'
                      : ''}
                  </span>
                )}
                {!hoverInfo.entity && !(hoverInfo.prop?.interactive && onProp) && hoverInfo.reachable && canMove && (
                  <span className="bm-hover-move">
                    · คลิกเพื่อเดิน ({hoverInfo.reachable.cost_ft} ft)
                  </span>
                )}
              </>
            ) : (
              <span>
                {onActor ? 'จุดทอง เดิน · แดง เลือกศัตรู · เขียว คุมสหาย · วัตถุเรืองแสง ดูวิธีใช้' : 'คลิกจุดทองเพื่อเดิน · คลิกศัตรูเพื่อเลือกเป้าหมาย'}
              </span>
            )}
          </div>

          <div className="battlemap-legend" aria-label="คำอธิบายสัญลักษณ์สนามรบ">
            <span className="bm-legend-item">
              <span className="bm-swatch bm-swatch--player" />
              ผู้เล่น
            </span>
            <span className="bm-legend-item">
              <span className="bm-swatch bm-swatch--ally" />
              พันธมิตร
            </span>
            <span className="bm-legend-item">
              <span className="bm-swatch bm-swatch--enemy" />
              ศัตรู
            </span>
            <span className="bm-legend-item">
              <span className="bm-swatch bm-swatch--hg" />
              พื้นที่สูง (▲)
            </span>
            <span className="bm-legend-item">
              <span className="bm-swatch bm-swatch--chasm" />
              เหวลึก
            </span>
            <span className="bm-legend-item">
              <span className="bm-swatch bm-swatch--pillar" />
              ที่กำบัง / กำแพง
            </span>
            <span className="bm-legend-item">
              <span className="bm-swatch bm-swatch--water" />
              น้ำตื้น
            </span>
          </div>
        </>
      )}
    </section>
  );
}
