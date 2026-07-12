import type { Grade } from '../ui';
import { GRADES } from '../ui';

/** Réglette A–E (équilibre global), identique à la maquette. */
export function Nutri({ grade, small, title }: { grade: Grade; small?: boolean; title?: string }) {
  return (
    <div
      className="nutri"
      title={title}
      style={small ? { transform: 'scale(.82)', transformOrigin: 'left' } : undefined}
    >
      {GRADES.map((g) => (
        <span key={g} className={g === grade ? `${g} on` : g}>
          {g.toUpperCase()}
        </span>
      ))}
    </div>
  );
}
