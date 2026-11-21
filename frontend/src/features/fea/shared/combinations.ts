export type LoadCombination = { id: number; name: string; method: 'Linear Add' | 'Envelope'; cases: { caseId: number; factor: number }[] };

export function validateCombinations(items: LoadCombination[], cases: { id: number }[]) {
  if (!Array.isArray(items)) throw new Error('Invalid load combinations.');
  const ids = new Set<number>(), names = new Set<string>();
  for (const item of items) {
    if (!item || !Number.isSafeInteger(item.id) || item.id < 1 || ids.has(item.id) || typeof item.name !== 'string' || !item.name.trim() || names.has(item.name.trim().toLowerCase())) throw new Error('Invalid or duplicate load combination name or ID.');
    ids.add(item.id); names.add(item.name.trim().toLowerCase());
    if (!['Linear Add', 'Envelope'].includes(item.method) || !Array.isArray(item.cases) || !item.cases.length || new Set(item.cases.map(c => c.caseId)).size !== item.cases.length || item.cases.some(c => !cases.some(existing => existing.id === c.caseId) || !Number.isFinite(c.factor)) || item.cases.every(c => c.factor === 0)) throw new Error('A load combination needs unique existing load cases and nonzero finite factors.');
  }
}
