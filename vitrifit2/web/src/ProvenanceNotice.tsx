// CL-62B (owner decision D-5): non-blocking provenance notice for a saved result.
// The server derives it only from fields the saved record contains; nothing is recalculated.
export type Provenance = { units_status: string; units_verified: boolean | null; notices: string[] };

export function ProvenanceNotice({ provenance }: { provenance?: Provenance | null }) {
  if (!provenance?.notices?.length) return null;
  return <div className="provenance-notice" role="note" aria-label="Record provenance">
    <strong>Provenance</strong>
    <ul>{provenance.notices.map((n, i) => <li key={i}>{n}</li>)}</ul>
    {provenance.units_verified !== true && <p className="hint">Units not verified: this result is excluded from automatic aggregation. It can still be viewed, exported and compared descriptively.</p>}
  </div>;
}
