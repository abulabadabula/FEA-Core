import { AUTOMATIC_SECTION_VERSION, automaticSectionAnalysis } from './automaticSectionAnalysis.ts';
import type { SectionDimensions, SectionType } from './sectionGeometry.ts';

export interface ExplicitSectionProperty {
  unit: 'mm4'; J: number; source: string; method?: 'explicit'; version?: string;
}
export interface EffectiveShearAreas {
  unit: 'mm2'; Ay: number; Az: number; source: string;
  basis: 'effective_includes_shear_correction'; method?: 'explicit'; version?: string;
}
export interface SectionAnalysis { torsion?: ExplicitSectionProperty; shear?: EffectiveShearAreas }
export interface SectionAnalysisDraft { J: string; torsionSource: string; Ay: string; Az: string; shearSource: string; torsionVersion?: string; shearVersion?: string }
export const emptySectionAnalysis = (): SectionAnalysisDraft => ({ J: '', torsionSource: '', Ay: '', Az: '', shearSource: '' });
export function sectionAnalysisDraft(section: SectionAnalysis): SectionAnalysisDraft {
  return { J: section.torsion ? String(section.torsion.J) : '', torsionSource: section.torsion?.source ?? '',
    Ay: section.shear ? String(section.shear.Ay) : '', Az: section.shear ? String(section.shear.Az) : '', shearSource: section.shear?.source ?? '',
    ...(section.torsion?.version && section.torsion.version !== 'section-input/1' ? { torsionVersion: section.torsion.version } : {}),
    ...(section.shear?.version && section.shear.version !== 'section-input/1' ? { shearVersion: section.shear.version } : {}),
  };
}
function positive(value: unknown): boolean { return typeof value === 'number' && Number.isFinite(value) && value > 0; }
function provenance(value: { source: string; method?: string; version?: string }): boolean {
  return typeof value.source === 'string' && !!value.source.trim() && value.source.length <= 1000 &&
    (value.method === undefined || value.method === 'explicit') &&
    (value.version === undefined || typeof value.version === 'string' && !!value.version.trim() && value.version.length <= 128);
}
export function validateSectionAnalysis(section: SectionAnalysis): void {
  if (section.torsion !== undefined && (!section.torsion || !positive(section.torsion.J) || section.torsion.unit !== 'mm4' || !provenance(section.torsion))) {
    throw new Error('Torsion J requires a positive finite value in mm⁴ and a nonempty source.');
  }
  if (section.shear !== undefined && (!section.shear || !positive(section.shear.Ay) || !positive(section.shear.Az) || section.shear.unit !== 'mm2' ||
      section.shear.basis !== 'effective_includes_shear_correction' || !provenance(section.shear))) {
    throw new Error('Effective Ay/Az require positive finite values in mm², the shear-correction basis and a source.');
  }
}
export function parseSectionAnalysis(draft: SectionAnalysisDraft): SectionAnalysis {
  const torsion = draft.J.trim() || draft.torsionSource.trim() ? {
    J: Number(draft.J), unit: 'mm4' as const, source: draft.torsionSource.trim(), method: 'explicit' as const, version: draft.torsionVersion ?? 'section-input/1',
  } : undefined;
  const shear = draft.Ay.trim() || draft.Az.trim() || draft.shearSource.trim() ? {
    Ay: Number(draft.Ay), Az: Number(draft.Az), unit: 'mm2' as const, source: draft.shearSource.trim(),
    basis: 'effective_includes_shear_correction' as const, method: 'explicit' as const, version: draft.shearVersion ?? 'section-input/1',
  } : undefined;
  const result = { torsion, shear }; validateSectionAnalysis(result); return result;
}

/** Resolve the default geometry mode without effects or hidden form-state updates. */
export function withAutomaticSectionDraft(draft: SectionAnalysisDraft, type: SectionType, dimensions: SectionDimensions, nu?: number): SectionAnalysisDraft {
  const automatic = sectionAnalysisDraft(automaticSectionAnalysis(type, dimensions, nu));
  return {
    ...draft,
    ...(!draft.J.trim() && !draft.torsionSource.trim() || draft.torsionVersion === AUTOMATIC_SECTION_VERSION
      ? { J: automatic.J, torsionSource: automatic.torsionSource, torsionVersion: automatic.torsionVersion } : {}),
    ...(!draft.Ay.trim() && !draft.Az.trim() && !draft.shearSource.trim() || draft.shearVersion === AUTOMATIC_SECTION_VERSION
      ? { Ay: automatic.Ay, Az: automatic.Az, shearSource: automatic.shearSource, shearVersion: automatic.shearVersion } : {}),
  };
}
