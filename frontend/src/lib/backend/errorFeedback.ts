const feedback: Record<string, string> = {
  RESOURCE_CONFLICT: 'The server rejected a duplicate saved resource. Saving stopped; keep your local edits. No automatic overwrite or retry was attempted.',
  PRECONDITION_FAILED: 'The server model changed since it was last read. Saving stopped to preserve both versions. Export your local edits before opening the latest server model; no automatic overwrite was attempted.',
  PLAN_INPUT_BINDING_INVALID: 'The server plan does not match the latest saved model. Analysis stopped before submission. Your local model is kept.',
  MODEL_CHECK_FAILED: 'Model checks found errors. Review the analysis log, correct the model and run again. No task was submitted.',
  MODEL_LOCKED: 'The model is locked. View its results or confirm unlocking before editing or starting a new analysis.',
  MESH_SETTINGS_REQUIRED: 'Define a mesh size for the model openings before running analysis.',
  MESH_VALIDATION_FAILED: 'Mesh validation failed. Review the analysis log and correct the mesh definition. No task was submitted.',
  GRAVITY_REQUIRED: 'Self-weight needs explicit model gravity. Apply all global acceleration components, then Run Analysis again to save and check the updated model; use a zero self-weight multiplier if self-weight is not intended.',
  PLAN_MODEL_INVALID: 'The selected analysis cannot use this saved input. Review the field diagnostics, correct the model and Run Analysis again to save and check the updated input. No solve was submitted by this review.',
  PINNED_POSTPROCESSOR_UNAVAILABLE: 'The execution package differs from the reviewed plan. After the deployment fix, review a new plan before submitting again; your model is retained.',
  REVISION_INPUT_INVALID: 'The revision could not be published. Your draft is retained; review the field diagnostics below.',
  FREE_TIER_QUOTA_EXHAUSTED: 'Free-tier request quota reached. Wait before retrying; automatic upgrades are disabled.',
  FREE_TIER_CAPACITY_REACHED: 'Free storage capacity reached. Existing data is retained; contact the workspace owner.',
  FREE_TIER_GUARD_UNAVAILABLE: 'Free-tier admission is unavailable. Requests are paused to protect the free quota.',
  CLOUD_STREAM_DISABLED: 'Use bounded status refresh on the cloud site.',
  JOB_WATCH_PAUSED: 'Live updates paused to conserve the free quota. Select the saved task again to refresh its status.',
  CLOUD_QUOTA_EXHAUSTED: 'Cloud analysis quota reached. Retry after the quota resets; your saved model is retained.',
  CLOUD_ANALYSIS_PAUSED: 'Cloud analysis is paused. You can continue editing and saving your model.',
  CLOUD_PLAN_UNSUPPORTED: 'This case exceeds the scope or limits of the deployed free analysis profile.',
  NONLINEAR_CASE_REQUIRES_TYPED_JOB: 'Select the saved case under Nonlinear Static in Run Analysis.',
  PDELTA_PENDING_REQUIRES_RECOVERY: 'Recover the previous P-Delta submission before starting another task.',
  PDELTA_REVIEW_CONFLICT: 'The nonlinear case could not be reviewed. Check the listed issues and its Load Case settings.',
  PDELTA_SPATIAL_MESH_SCOPE_REQUIRED: 'Review the mesh using the spatial constraint policy required by P-Delta.',
  CLOUD_MODEL_LIMIT: 'Free cloud allows at most 1000 source and meshed nodes, 2000 elements and 6000 spatial DOFs. Use a coarser mesh or a smaller model; your saved model is retained.',
  PINNED_RUNTIME_UNAVAILABLE: 'The approved execution package is unavailable or differs from this release. Computation is stopped before VM allocation; ask the owner to review the deployment.',
  OUTPUT_LIMIT: 'The aggregate result exceeds the free cloud 1 MiB budget. Reduce the mesh or requested outputs before reviewing a new plan. No automatic capacity purchase is allowed.',
  CLOUD_RESOURCE_QUOTA_EXHAUSTED: 'The free compute reservation is exhausted. No new VM will be created. Your model is retained.',
  CLOUD_MODAL_LIMIT: 'Free cloud modal: at most 6 modes, 600 reduced DOFs, dense reciprocal solve and dense spectral verification. Review the modal inputs.',
  CLOUD_PROFILE_MISMATCH: 'Cloud compute approval expired or changed. The owner must review free Usage before re-enabling it.',
  CLOUD_ALLOCATION_DENIED: 'This attempt has already reserved its VM or is no longer current. Refresh the existing task; do not create another submission.',
  CLOUD_BUSY: 'Another cloud analysis is running or finishing cleanup. The queued task will retry automatically.',
  INPUT_TOO_LARGE: 'The model exceeds this service’s input limit. Reduce the model before retrying.',
  ARTIFACT_TOO_LARGE: 'The result file exceeds the cloud demo’s 1 MiB limit. Reduce the model or requested output.',
  DB_UNAVAILABLE: 'The data service is temporarily unavailable. Keep your local edits and retry shortly.',
  IDENTITY_UNAVAILABLE: 'The sign-in service is temporarily unavailable. Keep your local edits and retry shortly.',
  RESOLVE_PENDING_SUBMISSION_FIRST: 'The previous submission is not yet confirmed. Retry it with the saved request before starting another analysis.',
};

export function analysisErrorFeedback(code: string): string {
  return feedback[code] ? `${feedback[code]} (${code})` : code;
}

export const unknownSubmissionFeedback = 'The request could not be confirmed. Keep your local edits and retry; the saved request key prevents duplicate analysis.';
