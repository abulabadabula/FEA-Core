export type DrawingGeometry = 'frame' | 'area';
export type NodePick = { pending: number[]; segment?: [number, number]; closeArea?: boolean; ignored?: boolean };

// A pick can only reference a real node. This layer never creates geometry/nodes.
export function pickExistingNode(kind: DrawingGeometry, pending: number[], id: number | undefined, existing: number[], maxAreaNodes = Infinity): NodePick {
  if (id === undefined || !existing.includes(id)) return { pending, ignored: true };
  if (kind === 'frame') {
    const start = pending[pending.length - 1];
    if (start === undefined) return { pending: [id] };
    if (id === start) return { pending, ignored: true };
    return { pending: [id], segment: [start, id] };
  }
  if (pending.length >= 3 && id === pending[0]) return { pending, closeArea: true };
  if (pending.includes(id) || pending.length >= maxAreaNodes) return { pending, ignored: true };
  return { pending: [...pending, id] };
}
