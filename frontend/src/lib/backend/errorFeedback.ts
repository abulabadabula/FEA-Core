const feedback: Record<string, string> = {
  PINNED_POSTPROCESSOR_UNAVAILABLE: 'The execution package differs from the reviewed plan. After the deployment fix, review a new plan before submitting again; your model is retained.',
  REVISION_INPUT_INVALID: 'The revision could not be published. Your draft is retained; review the field diagnostics below.',
  FREE_TIER_QUOTA_EXHAUSTED: 'Free-tier request quota reached. Wait before retrying; automatic upgrades are disabled.',
  FREE_TIER_CAPACITY_REACHED: 'Free storage capacity reached. Existing data is retained; contact the workspace owner.',
  FREE_TIER_GUARD_UNAVAILABLE: 'Free-tier admission is unavailable. Requests are paused to protect the free quota.',
  CLOUD_STREAM_DISABLED: 'Use bounded status refresh on the cloud site.',
  JOB_WATCH_PAUSED: 'Live updates paused to conserve the free quota. Select the saved task again to refresh its status.',
  CLOUD_QUOTA_EXHAUSTED: 'Cloud analysis quota reached. Retry after the quota resets; your saved model is retained.',
  CLOUD_ANALYSIS_PAUSED: 'Cloud analysis is paused. You can continue editing and saving your model.',
  CLOUD_PLAN_UNSUPPORTED: 'This cloud demo supports small native 2D linear static models only: up to 300 DOFs, 30 seconds and 512 MiB.',
  CLOUD_RESOURCE_QUOTA_EXHAUSTED: 'The free compute reservation is exhausted. No new VM will be created. Your model is retained.',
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
