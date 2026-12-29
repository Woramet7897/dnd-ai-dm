import { gameLabel } from '../../gameLabels';

function change(line: string) {
  const delta = line.match(/^AC .* \(([+-]\d+)\)$/) ?? line.match(/^เซฟ ([+-]\d+)$/);
  if (delta) return Number(delta[1]);
  if (line === 'ได้เปรียบการลอบเร้น') return 1;
  if (line === 'เสียความได้เปรียบการลอบเร้น') return -1;
  return 0;
}

export function GearComparison({ text }: { text: string }) {
  if (!text) return null;
  return <div className="gear-comparison">
    {text.split('\n').map((line, index) => {
      const delta = change(line);
      const attacks = line.match(/^โจมตี ([+-]\d+) · ดาเมจ (.+) → โจมตี ([+-]\d+) · ดาเมจ (.+)$/);
      if (attacks) return <div key={index}>
        <span data-delta={Math.sign(Number(attacks[3]) - Number(attacks[1]))}>
          โบนัสโจมตี {attacks[1]} → {attacks[3]}
        </span>
        <div>ความเสียหาย {attacks[2]} → {attacks[4]}</div>
      </div>;
      return <div key={index} data-delta={Math.sign(delta)}>
        {line.startsWith('แทน ') ? 'แทน ' + gameLabel(line.slice(4))
          : line.replace(/^AC /, 'ค่าป้องกัน (AC) ').replace(/^เซฟ /, 'ทอยป้องกัน ').replace('ดาเมจ', 'ความเสียหาย')}
      </div>;
    })}
  </div>;
}
