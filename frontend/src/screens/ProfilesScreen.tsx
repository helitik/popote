import { useEffect, useRef, useState } from 'react';
import type { Dispatch, SetStateAction } from 'react';

import * as api from '../api';
import type { Theme } from '../App';
import type {
  Appetite,
  Diet,
  Household,
  HouseholdEquipment,
  InventoryItem,
  InventoryLocation,
  Member,
  MemberInput,
  Nomenclatures,
} from '../types';
import { APPETITES, DIETS, memberTone } from '../ui';

const TOXO_KEY = 'toxo_non_immunisee';
const PREGNANCY_KEY = 'grossesse';

interface Props {
  active: boolean;
  household: Household | null;
  members: Member[];
  onMembersChange: Dispatch<SetStateAction<Member[]>>;
  equipment: HouseholdEquipment[];
  onEquipmentChange: Dispatch<SetStateAction<HouseholdEquipment[]>>;
  theme: Theme;
  onSetTheme: (t: Theme) => void;
}

function InvChip({
  cls,
  label,
  on,
  onToggle,
  onDelete,
}: {
  cls: string;
  label: string;
  on: boolean;
  onToggle: () => void;
  onDelete: () => void;
}) {
  return (
    <span className={`inv-chip ${cls}${on ? '' : ' off'}`}>
      <button
        className="inv-tog"
        title={on ? 'Actif — cliquer pour désactiver' : 'Inactif — cliquer pour activer'}
        onClick={onToggle}
      >
        <span className="dot" />
        {label}
      </button>
      <button className="x" aria-label="Supprimer" onClick={onDelete}>
        ✕
      </button>
    </span>
  );
}

export function ProfilesScreen({
  active,
  household,
  members,
  onMembersChange,
  equipment,
  onEquipmentChange,
  theme,
  onSetTheme,
}: Props) {
  const [nomenclatures, setNomenclatures] = useState<Nomenclatures | null>(null);
  const [inventory, setInventory] = useState<InventoryItem[]>([]);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState('');
  const [freshDraft, setFreshDraft] = useState('');
  const [pantryDraft, setPantryDraft] = useState('');
  const [equipDraft, setEquipDraft] = useState('');
  const noteTimers = useRef(new Map<number, number>());

  useEffect(() => {
    api.getNomenclatures().then(setNomenclatures).catch(() => {});
    api.listInventory().then(setInventory).catch(() => {});
    const timers = noteTimers.current;
    return () => {
      timers.forEach((t) => window.clearTimeout(t));
      timers.clear();
    };
  }, []);

  const states = nomenclatures?.states ?? [];
  const goals = nomenclatures?.health_goals ?? [];
  const pregnancyId = states.find((s) => s.key === PREGNANCY_KEY)?.id;
  const toxoId = states.find((s) => s.key === TOXO_KEY)?.id;

  // ── Membres ────────────────────────────────────────────────────────────────

  const buildInput = (m: Member, patch: Partial<MemberInput>): MemberInput => ({
    name: m.name,
    diet: m.diet,
    appetite: m.appetite,
    free_notes: notes[m.id] ?? m.free_notes,
    state_ids: m.state_ids,
    goal_ids: m.goal_ids,
    ...patch,
  });

  const saveMember = (m: Member, patch: Partial<MemberInput>) => {
    const input = buildInput(m, patch);
    onMembersChange((prev) => prev.map((x) => (x.id === m.id ? { ...x, ...input } : x)));
    api.updateMember(m.id, input).catch(() => {
      // En cas d'échec on resynchronise depuis le serveur.
      api.listMembers().then(onMembersChange).catch(() => {});
    });
  };

  const toggleState = (m: Member, stateId: number) => {
    let next = m.state_ids.includes(stateId)
      ? m.state_ids.filter((i) => i !== stateId)
      : [...m.state_ids, stateId];
    // Décocher Grossesse retire aussi « Toxo non-immunisée » (le backend l'applique aussi).
    if (stateId === pregnancyId && !next.includes(stateId) && toxoId != null) {
      next = next.filter((i) => i !== toxoId);
    }
    saveMember(m, { state_ids: next });
  };

  const toggleGoal = (m: Member, goalId: number) => {
    const next = m.goal_ids.includes(goalId)
      ? m.goal_ids.filter((i) => i !== goalId)
      : [...m.goal_ids, goalId];
    saveMember(m, { goal_ids: next });
  };

  const onNoteChange = (m: Member, value: string) => {
    setNotes((prev) => ({ ...prev, [m.id]: value }));
    const timers = noteTimers.current;
    const pending = timers.get(m.id);
    if (pending != null) window.clearTimeout(pending);
    timers.set(
      m.id,
      window.setTimeout(() => saveMember(m, { free_notes: value }), 600),
    );
  };

  const removeMember = (m: Member) => {
    if (!window.confirm(`Supprimer ${m.name} du foyer ?`)) return;
    api
      .deleteMember(m.id)
      .then(() => onMembersChange((prev) => prev.filter((x) => x.id !== m.id)))
      .catch(() => {});
  };

  const submitNewMember = () => {
    const name = newName.trim();
    if (!name) return;
    api
      .createMember({ name })
      .then((created) => {
        onMembersChange((prev) => [...prev, created]);
        setNewName('');
        setAdding(false);
      })
      .catch(() => {});
  };

  // ── Inventaire (potager & stocks) ──────────────────────────────────────────

  const toggleInventory = (item: InventoryItem) => {
    const next = !item.available;
    setInventory((prev) =>
      prev.map((x) => (x.id === item.id ? { ...x, available: next } : x)),
    );
    api.patchInventoryItem(item.id, { available: next }).catch(() => {
      setInventory((prev) =>
        prev.map((x) => (x.id === item.id ? { ...x, available: !next } : x)),
      );
    });
  };

  const removeInventory = (item: InventoryItem) => {
    api
      .deleteInventoryItem(item.id)
      .then(() => setInventory((prev) => prev.filter((x) => x.id !== item.id)))
      .catch(() => {});
  };

  const addInventory = (location: InventoryLocation) => {
    const draft = location === 'fresh' ? freshDraft : pantryDraft;
    const label = draft.trim();
    if (!label) return;
    api
      .addInventoryItem(label, location)
      .then((item) => {
        setInventory((prev) => [...prev, item]);
        if (location === 'fresh') setFreshDraft('');
        else setPantryDraft('');
      })
      .catch(() => {});
  };

  // ── Appareils ──────────────────────────────────────────────────────────────

  const toggleEquipment = (item: HouseholdEquipment) => {
    const next = !item.active;
    onEquipmentChange((prev) =>
      prev.map((x) => (x.id === item.id ? { ...x, active: next } : x)),
    );
    api.patchEquipment(item.id, { active: next }).catch(() => {
      onEquipmentChange((prev) =>
        prev.map((x) => (x.id === item.id ? { ...x, active: !next } : x)),
      );
    });
  };

  const removeEquipment = (item: HouseholdEquipment) => {
    api
      .deleteEquipment(item.id)
      .then(() => onEquipmentChange((prev) => prev.filter((x) => x.id !== item.id)))
      .catch(() => {});
  };

  const addEquipmentByName = () => {
    const name = equipDraft.trim();
    if (!name) return;
    api
      .addEquipment(name)
      .then((item) => {
        onEquipmentChange((prev) => [...prev, item]);
        setEquipDraft('');
      })
      .catch(() => {});
  };

  // ── Rendu ──────────────────────────────────────────────────────────────────

  const fresh = inventory.filter((i) => i.location === 'fresh');
  const pantry = inventory.filter((i) => i.location === 'pantry');

  const emptyHint = (
    <span className="faint" style={{ fontSize: 12.5 }}>
      Vide — ajoute un élément ci-dessous.
    </span>
  );

  return (
    <section className={active ? 'screen active' : 'screen'} id="profils">
      <div className="screen-head">
        <div>
          <div className="eyebrow">{household ? `Foyer · ${household.name}` : 'Foyer'}</div>
          <h1>Les profils pilotent tout</h1>
          <p className="sub">
            Deux natures de réglage : des <b>contraintes codées</b> qu'on coche par personne
            (honorées par l'IA sous contrôle humain), et des <b>consignes libres</b> que l'IA suit
            au mieux.
          </p>
        </div>
      </div>

      <div className="card mobile-only" style={{ padding: '14px 16px', marginBottom: 16 }}>
        <div className="row between">
          <div>
            <div style={{ fontFamily: 'var(--serif)', fontSize: 15, fontWeight: 600 }}>
              Apparence
            </div>
            <div className="faint" style={{ fontSize: 12.5 }}>
              Thème clair ou sombre
            </div>
          </div>
          <div className="theme-seg" role="group" aria-label="Thème de l'application">
            <button type="button" aria-pressed={theme === 'light'} onClick={() => onSetTheme('light')}>
              ☀️ Clair
            </button>
            <button type="button" aria-pressed={theme === 'dark'} onClick={() => onSetTheme('dark')}>
              🌙 Sombre
            </button>
          </div>
        </div>
      </div>

      <div className="grid g-2">
        {members.map((m, idx) => {
          const tone = memberTone(idx);
          const hasPregnancy = pregnancyId != null && m.state_ids.includes(pregnancyId);
          const checkedStates = states.filter((s) => m.state_ids.includes(s.id));
          const statusLine =
            checkedStates.length > 0
              ? checkedStates.map((s) => s.label).join(' · ')
              : DIETS[m.diet];
          return (
            <div className={`card profile-card ${tone.cls}`} key={m.id}>
              <div className="profile-head">
                <div className="av" style={{ background: tone.fill }}>
                  {(m.name.trim()[0] ?? '?').toUpperCase()}
                </div>
                <div>
                  <h3 style={{ fontSize: 19 }}>{m.name}</h3>
                  <span className="faint">{statusLine}</span>
                </div>
              </div>

              <div className="constraint-group">
                <h4>État</h4>
                <div className="chips">
                  {states
                    .filter((s) => s.key !== TOXO_KEY || hasPregnancy)
                    .map((s) => (
                      <button
                        key={s.id}
                        className="cchip"
                        aria-pressed={m.state_ids.includes(s.id)}
                        onClick={() => toggleState(m, s.id)}
                      >
                        {s.label}
                      </button>
                    ))}
                </div>
              </div>

              <div className="constraint-group">
                <h4>Objectifs santé</h4>
                <div className="chips">
                  {goals.map((g) => (
                    <button
                      key={g.id}
                      className="cchip"
                      aria-pressed={m.goal_ids.includes(g.id)}
                      onClick={() => toggleGoal(m, g.id)}
                    >
                      {g.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="prof-selects">
                <div className="field">
                  <label htmlFor={`diet-${m.id}`}>Régime</label>
                  <select
                    id={`diet-${m.id}`}
                    className="prof-select"
                    value={m.diet}
                    onChange={(e) => saveMember(m, { diet: e.target.value as Diet })}
                  >
                    {(Object.keys(DIETS) as Diet[]).map((d) => (
                      <option key={d} value={d}>
                        {DIETS[d]}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor={`appetite-${m.id}`}>Appétit</label>
                  <select
                    id={`appetite-${m.id}`}
                    className="prof-select"
                    value={m.appetite}
                    onChange={(e) => saveMember(m, { appetite: e.target.value as Appetite })}
                  >
                    {(Object.keys(APPETITES) as Appetite[]).map((a) => (
                      <option key={a} value={a}>
                        {APPETITES[a]}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="constraint-group">
                <h4>📝 Consignes libres — suivies par l'IA</h4>
                <textarea
                  className="free-comment prof-consignes"
                  value={notes[m.id] ?? m.free_notes ?? ''}
                  onChange={(e) => onNoteChange(m, e.target.value)}
                />
              </div>

              <button className="member-del" onClick={() => removeMember(m)}>
                Supprimer le membre
              </button>
            </div>
          );
        })}

        <div className="add-member-card">
          {adding ? (
            <>
              <div className="free-input" style={{ width: '100%', maxWidth: 320 }}>
                <input
                  className="free-comment"
                  placeholder="Prénom…"
                  autoFocus
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      submitNewMember();
                    }
                    if (e.key === 'Escape') {
                      setAdding(false);
                      setNewName('');
                    }
                  }}
                />
                <button className="btn primary free-validate" onClick={submitNewMember}>
                  Ajouter
                </button>
              </div>
              <button
                className="btn ghost"
                onClick={() => {
                  setAdding(false);
                  setNewName('');
                }}
              >
                Annuler
              </button>
            </>
          ) : (
            <button className="btn ghost" onClick={() => setAdding(true)}>
              ➕ Ajouter un membre
            </button>
          )}
        </div>
      </div>

      <div className="card" style={{ padding: 18, marginTop: 16 }}>
        <h3 style={{ fontSize: 15, marginBottom: 4 }}>🌱 Le potager &amp; les stocks maison</h3>
        <p className="faint" style={{ fontSize: 13, marginBottom: 14 }}>
          Priorisés dans les propositions et le planning (anti-gaspi). Ajoute ce que vous cultivez
          et ce que vous conservez.
        </p>
        <div className="constraint-group">
          <h4>Potager &amp; frais</h4>
          <div className="inv-list">
            {fresh.length > 0
              ? fresh.map((item) => (
                  <InvChip
                    key={item.id}
                    cls="potager"
                    label={item.label}
                    on={item.available}
                    onToggle={() => toggleInventory(item)}
                    onDelete={() => removeInventory(item)}
                  />
                ))
              : emptyHint}
          </div>
          <div className="inv-add">
            <input
              className="free-comment"
              placeholder="Ajouter (ex. courgettes)…"
              value={freshDraft}
              onChange={(e) => setFreshDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  addInventory('fresh');
                }
              }}
            />
            <button className="btn" onClick={() => addInventory('fresh')}>
              Ajouter
            </button>
          </div>
        </div>
        <div className="constraint-group" style={{ marginTop: 16 }}>
          <h4>Conserves &amp; stocks maison</h4>
          <div className="inv-list">
            {pantry.length > 0
              ? pantry.map((item) => (
                  <InvChip
                    key={item.id}
                    cls="stock"
                    label={item.label}
                    on={item.available}
                    onToggle={() => toggleInventory(item)}
                    onDelete={() => removeInventory(item)}
                  />
                ))
              : emptyHint}
          </div>
          <div className="inv-add">
            <input
              className="free-comment"
              placeholder="Ajouter (ex. sauce tomate en bocaux)…"
              value={pantryDraft}
              onChange={(e) => setPantryDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  addInventory('pantry');
                }
              }}
            />
            <button className="btn" onClick={() => addInventory('pantry')}>
              Ajouter
            </button>
          </div>
        </div>
      </div>

      <div className="card" style={{ padding: 18, marginTop: 16 }}>
        <h3 style={{ fontSize: 15, marginBottom: 4 }}>🔧 Nos appareils</h3>
        <p className="faint" style={{ fontSize: 13, marginBottom: 14 }}>
          Servent à filtrer la bibliothèque et à adapter les techniques des recettes.
        </p>
        <div className="inv-list">
          {equipment.length > 0
            ? equipment.map((item) => (
                <InvChip
                  key={item.id}
                  cls="appareil"
                  label={item.name}
                  on={item.active}
                  onToggle={() => toggleEquipment(item)}
                  onDelete={() => removeEquipment(item)}
                />
              ))
            : emptyHint}
        </div>
        <div className="inv-add">
          <input
            className="free-comment"
            placeholder="Ajouter (ex. Cookeo)…"
            value={equipDraft}
            onChange={(e) => setEquipDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                addEquipmentByName();
              }
            }}
          />
          <button className="btn" onClick={addEquipmentByName}>
            Ajouter
          </button>
        </div>
      </div>
    </section>
  );
}
