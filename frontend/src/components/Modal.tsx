import { useEffect, useId, useRef } from 'react';
import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';

interface Props {
  title: string;
  onClose: () => void;
  maxWidth?: number;
  /** Popin à listes longues : sur mobile elle prend toute la hauteur de l'écran
      et devient la zone de défilement (cf. `.as-sheet` dans styles.css). */
  sheet?: boolean;
  children: ReactNode;
}

/** Popin générique : fermeture par ✕, clic hors de la boîte ou touche Escape. */
export function Modal({ title, onClose, maxWidth, sheet = false, children }: Props) {
  const titleId = useId();
  const overlayRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  // Clavier virtuel mobile : le clavier réduit le *visual viewport* mais pas le
  // *layout viewport* ni les éléments `position: fixed`. Sans ça, l'overlay
  // garde toute la hauteur de l'écran et la popin, centrée, se retrouve à moitié
  // sous le clavier. On calque donc l'overlay sur le visual viewport (hauteur +
  // décalage) pour que la popin se recentre dans la zone réellement visible.
  useEffect(() => {
    const vv = window.visualViewport;
    const overlay = overlayRef.current;
    if (!vv || !overlay) return;
    const apply = () => {
      overlay.style.height = `${vv.height}px`;
      overlay.style.top = `${vv.offsetTop}px`;
      overlay.style.bottom = 'auto';
    };
    apply();
    vv.addEventListener('resize', apply);
    vv.addEventListener('scroll', apply);
    return () => {
      vv.removeEventListener('resize', apply);
      vv.removeEventListener('scroll', apply);
    };
  }, []);

  // Verrou de scroll de l'arrière-plan tant que la popin est ouverte. On fige le
  // body en `position: fixed` décalé de la position courante : l'arrière-plan
  // reste immobile (y compris au toucher sur mobile, où `overflow: hidden` ne
  // suffit pas) et on restaure la position exacte à la fermeture. La largeur de
  // scrollbar est compensée pour éviter un saut de mise en page sur desktop.
  useEffect(() => {
    const body = document.body;
    const scrollY = window.scrollY;
    const scrollbarW = window.innerWidth - document.documentElement.clientWidth;
    const prev = {
      position: body.style.position,
      top: body.style.top,
      left: body.style.left,
      right: body.style.right,
      paddingRight: body.style.paddingRight,
    };
    body.style.position = 'fixed';
    body.style.top = `-${scrollY}px`;
    body.style.left = '0';
    body.style.right = '0';
    if (scrollbarW > 0) body.style.paddingRight = `${scrollbarW}px`;
    return () => {
      body.style.position = prev.position;
      body.style.top = prev.top;
      body.style.left = prev.left;
      body.style.right = prev.right;
      body.style.paddingRight = prev.paddingRight;
      window.scrollTo(0, scrollY);
    };
  }, []);

  // Rendu via portal sur <body> : l'overlay `position: fixed` s'ancre ainsi au
  // viewport, hors de portée d'un ancêtre transformé (`.screen` conserve une
  // matrice de transform après son animation d'entrée, ce qui en ferait sinon
  // le bloc conteneur et décalerait la popin quand la page est défilée).
  return createPortal(
    <div
      ref={overlayRef}
      className={sheet ? 'overlay open as-sheet' : 'overlay open'}
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className={sheet ? 'modal as-sheet' : 'modal'}
        style={maxWidth != null ? { maxWidth } : undefined}
      >
        <div className="modal-head">
          <h3 id={titleId}>{title}</h3>
          <button className="x" aria-label="Fermer" onClick={onClose}>
            ✕
          </button>
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </div>,
    document.body,
  );
}
