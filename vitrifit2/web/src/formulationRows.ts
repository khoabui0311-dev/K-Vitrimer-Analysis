// Pure formulation-table logic (CL-60), kept free of React so it can be unit-tested.
export type Kind = "theoretical" | "actual";
export type Component = { name: string; role: string; amount: number; unit: string; basis: string | null };
export type Row = { name: string; role: string; amount: string; unit: string; basis: string };

export const ROLES = ["monomer", "crosslinker", "hardener", "catalyst", "initiator", "solvent", "filler", "additive", "other"];
export const ABSOLUTE = ["g", "mg", "mol", "mmol"];
export const RELATIVE = ["eq", "wt%", "mol%", "phr"];
export const KIND_LABEL: Record<Kind, string> = { theoretical: "Theoretical formulation", actual: "Actual formulation" };
export const blankRow = (): Row => ({ name: "", role: "", amount: "", unit: "", basis: "" });

export function validateRows(rows: Row[]): string[] {
  const problems: string[] = [];
  if (!rows.length) problems.push("Add at least one component.");
  const seen = new Set<string>();
  const totals = new Map<string, number>();
  rows.forEach((r, i) => {
    const at = `Row ${i + 1}${r.name.trim() ? ` (${r.name.trim()})` : ""}`;
    const key = r.name.trim().toLowerCase();
    if (!key) problems.push(`${at}: enter the chemical name.`);
    else if (seen.has(key)) problems.push(`${at}: this component is listed twice.`);
    seen.add(key);
    if (!r.role) problems.push(`${at}: choose a role.`);
    if (!r.unit) problems.push(`${at}: choose a unit.`);
    const text = r.amount.trim();
    const value = Number(text);
    if (!text) problems.push(`${at}: enter the quantity.`);
    else if (!Number.isFinite(value)) problems.push(`${at}: quantity must be a number.`);
    else if (value <= 0) problems.push(`${at}: quantity must be positive (remove components that were not added).`);
    else if ((r.unit === "wt%" || r.unit === "mol%") && value > 100) problems.push(`${at}: ${r.unit} cannot exceed 100.`);
    if (RELATIVE.includes(r.unit) && !r.basis.trim()) problems.push(`${at}: ${r.unit} needs a calculation basis, e.g. “relative to epoxide groups”.`);
    if ((r.unit === "wt%" || r.unit === "mol%") && Number.isFinite(value) && value > 0) {
      const k = `${r.unit} on basis “${r.basis.trim()}”`;
      totals.set(k, (totals.get(k) ?? 0) + value);
    }
  });
  totals.forEach((total, k) => { if (total > 100 + 1e-9) problems.push(`${k} sums to ${total}, above 100.`); });
  return problems;
}

export const toRows = (components: Component[]): Row[] =>
  components.map(c => ({ name: c.name, role: c.role, amount: String(c.amount), unit: c.unit, basis: c.basis ?? "" }));
export const toComponents = (rows: Row[]) => rows.map(r => {
  const c: Record<string, unknown> = { name: r.name.trim(), role: r.role, amount: Number(r.amount.trim()), unit: r.unit };
  if (RELATIVE.includes(r.unit)) c.basis = r.basis.trim();
  return c;
});

