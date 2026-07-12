export function WeekScreen({ active }: { active: boolean }) {
  return (
    <section className={active ? 'screen active' : 'screen'} id="semaine">
      <div className="screen-head">
        <div>
          <div className="eyebrow">Planning</div>
          <h1>La semaine du foyer</h1>
          <p className="sub">On cuisine une fois par jour, le soir — le midi suivant, c'est les restes.</p>
        </div>
      </div>
      <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
        <p className="muted">Le planning de la semaine arrive dans une prochaine version.</p>
      </div>
    </section>
  );
}
