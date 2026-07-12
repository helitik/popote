/** Icônes SVG inline de la barre d'onglets mobile (reprises de la maquette). */

const common = {
  className: 'ti',
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
  'aria-hidden': true,
} as const;

export function BookIcon() {
  return (
    <svg {...common}>
      <path d="M12 6.6C10.4 5.1 7.8 4.6 4 5.1v13c3.8-.5 6.4 0 8 1.5 1.6-1.5 4.2-2 8-1.5v-13c-3.8-.5-6.4 0-8 1.5Z" />
      <path d="M12 6.6v12.5" />
    </svg>
  );
}

export function BulbIcon() {
  return (
    <svg {...common}>
      <path d="M9.5 18h5M10.5 21h3" />
      <path d="M12 3a6 6 0 0 0-3.6 10.8c.5.4.9 1 1 1.7h5.2c.1-.7.5-1.3 1-1.7A6 6 0 0 0 12 3Z" />
    </svg>
  );
}

export function PeopleIcon() {
  return (
    <svg {...common}>
      <circle cx="9" cy="8" r="3" />
      <path d="M3.5 19a5.5 5.5 0 0 1 11 0" />
      <path d="M15.8 5.6a3 3 0 0 1 0 5.8M20.5 19a5.5 5.5 0 0 0-4.2-5.4" />
    </svg>
  );
}
