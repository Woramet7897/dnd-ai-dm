import { gameLabel } from '../../gameLabels';
import { useState } from 'react';
import { WorldMapDTO, WorldMapNodeDTO } from '../../api/client';

interface WorldNodeMapProps {
  worldMap: WorldMapDTO;
  canTravel: boolean;
  busy: boolean;
  onSelectDirection: (direction: string) => void;
}

const NODE_W = 168;
const NODE_H = 56;

function nodeTypeClass(roomType: string): string {
  if (roomType === 'town') return 'wnm-node--town';
  if (roomType === 'dungeon') return 'wnm-node--dungeon';
  return 'wnm-node--wild';
}

function truncateName(name: string, maxLen = 25): string {
  const clean = name.trim();
  if (clean.length <= maxLen) return clean;
  return `${clean.slice(0, maxLen - 1)}…`;
}

function visibilityLabelTh(node: WorldMapNodeDTO): string {
  if (node.is_current) return 'ตำแหน่งปัจจุบัน';
  if (node.visibility === 'visited') return node.is_cleared ? 'สำรวจแล้ว · เคลียร์' : 'เคยไปมาแล้ว';
  if (node.visibility === 'adjacent') {
    return node.direction_from_current ? 'ติดกับที่นี่ · คลิกเพื่อเดินทาง' : 'พื้นที่ใกล้เคียง';
  }
  return 'ข่าวลือ / เป้าหมายภารกิจ';
}

export function WorldNodeMap({
  worldMap,
  canTravel,
  busy,
  onSelectDirection,
}: WorldNodeMapProps) {
  const [hovered, setHovered] = useState<WorldMapNodeDTO | null>(null);

  if (!worldMap.nodes.length) {
    return null;
  }

  const vw = Math.max(360, worldMap.width);
  const vh = Math.max(220, worldMap.height);

  const handleNodeClick = (node: WorldMapNodeDTO) => {
    if (!canTravel || busy || !node.direction_from_current) return;
    onSelectDirection(node.direction_from_current);
  };

  return (
    <section className="panel-card world-map-card" aria-label="แผนที่โหนดโลก">
      <div className="world-map-card__header">
        <div>
          <h2 className="panel-card__section-title">แผนที่เชื่อมโยงพื้นที่</h2>
          <div className="world-map-card__hint">
            คลิกโหนดที่มีกรอบทองเพื่อเดินทางทันที · วางเมาส์เพื่อดูรายละเอียด
          </div>
        </div>
        <div className="world-map-compass" aria-hidden="true">
          <span>เหนือ ↑</span>
          <span>ออก →</span>
          <span>ใต้ ↓</span>
          <span>ตก ←</span>
        </div>
      </div>

      <div className="world-map-svg-wrap">
        <svg
          className="world-map-svg"
          viewBox={`0 0 ${vw} ${vh}`}
          role="img"
          aria-label="แผนที่โหนดเชื่อมต่อระหว่างห้องและพื้นที่"
        >
          <defs>
            <pattern id="wnm-grid" width="32" height="32" patternUnits="userSpaceOnUse">
              <path
                d="M 32 0 L 0 0 0 32"
                fill="none"
                stroke="rgba(255,255,255,0.035)"
                strokeWidth="1"
              />
            </pattern>
          </defs>

          <rect x="0" y="0" width={vw} height={vh} rx="10" fill="url(#wnm-grid)" />

          {/* Edges */}
          {worldMap.edges.map((edge) => {
            const cls = edge.is_direct_from_current
              ? 'wnm-edge wnm-edge--direct'
              : edge.is_explored
                ? 'wnm-edge wnm-edge--explored'
                : 'wnm-edge wnm-edge--fog';
            return (
              <line
                key={`${edge.from_room_id}-${edge.to_room_id}`}
                x1={edge.x1}
                y1={edge.y1}
                x2={edge.x2}
                y2={edge.y2}
                className={cls}
              />
            );
          })}

          {/* Nodes */}
          {worldMap.nodes.map((node) => {
            const clickable = Boolean(canTravel && !busy && node.direction_from_current);
            const left = node.x - NODE_W / 2;
            const top = node.y - NODE_H / 2;
            const statusText = node.is_current
              ? 'ที่นี่'
              : node.visibility === 'rumored'
                ? 'ข่าวลือ'
                : node.is_safe
                  ? 'ปลอดภัย'
                  : node.is_cleared
                    ? 'เคลียร์แล้ว'
                    : node.room_type_th;
            return (
              <g
                key={node.room_id}
                className={[
                  'wnm-node',
                  nodeTypeClass(node.room_type),
                  `wnm-vis--${node.visibility}`,
                  node.is_current ? 'wnm-node--current' : '',
                  clickable ? 'wnm-node--clickable' : '',
                ]
                  .filter(Boolean)
                  .join(' ')}
                role={clickable ? 'button' : undefined}
                tabIndex={clickable ? 0 : undefined}
                aria-label={`${gameLabel(node.name)} (${visibilityLabelTh(node)})`}
                onMouseEnter={() => setHovered(node)}
                onMouseLeave={() => setHovered((prev) => (prev?.room_id === node.room_id ? null : prev))}
                onFocus={() => setHovered(node)}
                onBlur={() => setHovered((prev) => (prev?.room_id === node.room_id ? null : prev))}
                onClick={() => handleNodeClick(node)}
                onKeyDown={(e) => {
                  if (clickable && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault();
                    handleNodeClick(node);
                  }
                }}
              >
                <rect
                  x={left}
                  y={top}
                  width={NODE_W}
                  height={NODE_H}
                  rx="10"
                  className="wnm-node__rect"
                />
                {node.is_current && (
                  <rect
                    x={left - 4}
                    y={top - 4}
                    width={NODE_W + 8}
                    height={NODE_H + 8}
                    rx="13"
                    className="wnm-node__current-ring"
                  />
                )}
                <text x={node.x} y={node.y - 6} textAnchor="middle" className="wnm-node__title">
                  {truncateName(gameLabel(node.name))}
                </text>
                <text x={node.x} y={node.y + 13} textAnchor="middle" className="wnm-node__meta">
                  {statusText}
                </text>
                {node.has_quest && (
                  <g className="wnm-node__quest">
                    <circle cx={left + NODE_W - 8} cy={top + 8} r="9" />
                    <text x={left + NODE_W - 8} y={top + 12} textAnchor="middle">
                      !
                    </text>
                  </g>
                )}
                {node.is_dynamic && (
                  <circle
                    cx={left + 10}
                    cy={top + NODE_H - 10}
                    r="3.2"
                    className="wnm-node__dynamic-dot"
                  />
                )}
              </g>
            );
          })}
        </svg>
      </div>

      <div className="world-map-status-bar" role="status">
        {hovered ? (
          <>
            <strong>{gameLabel(hovered.name)}</strong>
            <span> · {hovered.room_type_th}</span>
            <span> · {visibilityLabelTh(hovered)}</span>
            {hovered.has_quest && hovered.quest_titles.length > 0 && (
              <span className="world-map-status-bar__quest">
                {' '}· ภารกิจ: {hovered.quest_titles.join(', ')}
              </span>
            )}
          </>
        ) : (
          <span>
            มองเห็น {worldMap.nodes.length} พื้นที่ (สำรวจแล้ว + ทางออกที่เชื่อมต่อ + เป้าหมายภารกิจ)
          </span>
        )}
      </div>

      <div className="world-map-legend" aria-label="คำอธิบายสัญลักษณ์แผนที่">
        <span className="wnm-legend-item">
          <span className="wnm-swatch wnm-swatch--current" />
          ตำแหน่งปัจจุบัน
        </span>
        <span className="wnm-legend-item">
          <span className="wnm-swatch wnm-swatch--town" />
          เมือง / ปลอดภัย
        </span>
        <span className="wnm-legend-item">
          <span className="wnm-swatch wnm-swatch--wild" />
          ป่า / กลางแจ้ง
        </span>
        <span className="wnm-legend-item">
          <span className="wnm-swatch wnm-swatch--dungeon" />
          ดันเจี้ยน
        </span>
        <span className="wnm-legend-item">
          <span className="wnm-swatch wnm-swatch--rumored" />
          ข่าวลือ / หมอก
        </span>
        <span className="wnm-legend-item">
          <span className="wnm-swatch wnm-swatch--quest">!</span>
          เป้าหมายภารกิจ
        </span>
      </div>
    </section>
  );
}
