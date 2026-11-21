// Shared by SVG continuum areas and WebGL shells.
const idle = { fill:'#d1d5db', opacity:0.25, edge:'#9ca3af' } as const;
const selected = { fill:'#d1fae5', opacity:0.6, edge:'#059669' } as const;
export function surfaceStyle(isSelected:boolean) { return isSelected ? selected : idle; }
