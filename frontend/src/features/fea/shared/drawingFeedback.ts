export type DrawingPoint = { x: number; y: number };
export type DrawingCandidate = DrawingPoint & { id: number };
export const NODE_PICK_RADIUS = 12;

/** Screen-pixel distance keeps node picking consistent at every zoom level. */
export function nearbyNode(nodes: DrawingCandidate[], pointer: DrawingPoint, radius = NODE_PICK_RADIUS) {
  let nearest: DrawingCandidate | undefined;
  let distance = radius * radius;
  for (const node of nodes) {
    const squared = (node.x-pointer.x)**2 + (node.y-pointer.y)**2;
    if (squared <= distance) { nearest=node; distance=squared; }
  }
  return nearest;
}

export function previewPoints(points: DrawingPoint[], pointer: DrawingPoint | null, area: boolean) {
  if (!points.length) return [];
  const result = pointer ? [...points,pointer] : [...points];
  if (area && result.length > 2) result.push(points[0]);
  return result;
}
