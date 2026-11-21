import type { SpectrumSettings } from './contracts';
import { parseSpectrum } from './spectrumView.ts';

export function spectrumDefinitions(value: unknown): SpectrumSettings[] {
  if (value === undefined) return [];
  if (!Array.isArray(value) || value.length > 32 || new TextEncoder().encode(JSON.stringify(value)).length > 1048576) throw new Error('SPECTRUM_DEFINITION_BUDGET');
  const definitions = value.map(s => parseSpectrum(JSON.stringify(s)));
  if (new TextEncoder().encode(JSON.stringify(definitions)).length > 1048576) throw new Error('SPECTRUM_DEFINITION_BUDGET');
  if (new Set(definitions.map(s => s.id)).size !== definitions.length) throw new Error('SPECTRUM_DEFINITION_DUPLICATE');
  return definitions;
}
export function saveSpectrumDefinition(value: unknown, definition: SpectrumSettings): SpectrumSettings[] {
  const before = spectrumDefinitions(value), next = parseSpectrum(JSON.stringify(definition));
  return spectrumDefinitions(before.some(s => s.id === next.id) ? before.map(s => s.id === next.id ? next : s) : [...before, next]);
}
