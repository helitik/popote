export function IdeasScreen({ active }: { active: boolean }) {
  return (
    <section className={active ? 'screen active' : 'screen'} id="idees">
      <div className="screen-head">
        <div>
          <div className="eyebrow">✨ Propositions</div>
          <h1>De nouvelles idées à approuver</h1>
          <p className="sub">Popote propose, vous décidez.</p>
        </div>
      </div>
      <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
        <p className="muted">Les propositions IA arrivent bientôt.</p>
      </div>
    </section>
  );
}
