import type { LocatedIssue } from './staticPlan';

export function diagnosticSeverity(issue: LocatedIssue): 'error' | 'warning' | 'info' {
  if (issue.severity) return issue.severity;
  // Compatibility with older servers that omitted severity in error responses.
  return issue.code === 'UNUSED_LIBRARY_SECTION_RETAINED' ? 'warning' : 'error';
}
export function groupAnalysisIssues(issues: LocatedIssue[]) {
  return {
    errors: issues.filter(issue => diagnosticSeverity(issue) === 'error'),
    notices: issues.filter(issue => diagnosticSeverity(issue) !== 'error'),
    unusedSections: issues.filter(issue => issue.code === 'UNUSED_LIBRARY_SECTION_RETAINED').length,
  };
}
export function analysisIssueMessage(issue: LocatedIssue): string | undefined {
  if (issue.code === 'GRAVITY_REQUIRED') return 'Self-weight is enabled, but model gravity is missing or zero. Open Gravity and mesh settings, enter all global components in m/s² and click Apply model gravity. Run Analysis again; the updated input will be saved and its plan checked automatically. Alternatively, set the load-pattern self-weight multiplier to 0 if you do not intend to include self-weight.';
  if (issue.code === 'SECTION_PROPERTY_MISSING' && /\/library\/sections\/\d+\/(?:torsion\/)?J$/.test(issue.pointer ?? '')) {
    return 'The assigned frame section is missing torsion constant J (mm⁴). Open its definition in the right Properties tab and check its shape and dimensions; supported standard sections calculate J automatically. Custom or thick-walled sections need a verified value and source. Save a new revision after updating the definition.';
  }
  if (issue.code === 'STIFFNESS_STABILITY_NOT_CHECKED') return 'Model validation does not establish stiffness stability. Stability is checked during the solve.';
  if (issue.code === 'ANALYSIS_NOT_READY') return 'Save the model, then review an analysis plan before submitting.';
  return issue.message;
}
