/** Compare the complete section definition, excluding library identity and material. */
export function sameSectionGeometry(a: object, b: object): boolean {
  const metadata = new Set(['id', 'name', 'materialId', 'source', 'createdAt']);
  const canonical = (value: unknown): unknown => {
    if (Array.isArray(value)) return value.map(canonical);
    if (value && typeof value === 'object') {
      return Object.fromEntries(Object.entries(value).sort(([a],[b])=>a.localeCompare(b)).map(([key,item])=>[key,canonical(item)]));
    }
    return value;
  };
  const definition=(value:object)=>Object.fromEntries(Object.entries(value).filter(([key])=>!metadata.has(key)));
  return JSON.stringify(canonical(definition(a))) === JSON.stringify(canonical(definition(b)));
}
