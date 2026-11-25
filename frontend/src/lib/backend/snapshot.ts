import { APIError } from './api.ts';
import type { CreatedModel, SavedSnapshot } from './contracts';

const uuid=/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
export async function checkSavedSnapshot(value:SavedSnapshot,expected:CreatedModel,project:string,dimension:2|3,source:string,profile:string):Promise<void>{
  const {binding,revision}=value, metadata=revision?.metadata;
  if(!binding||!metadata||!uuid.test(metadata.revision_id)||metadata.source_profile!==profile||binding.model.project_id!==project||binding.model.model_id!==expected.model.model_id||
    binding.model.dimension!==dimension||binding.branch.model_id!==expected.model.model_id||binding.branch.branch_id!==expected.branch.branch_id||
    binding.branch.head_revision_id!==metadata.revision_id||metadata.model_id!==binding.model.model_id||metadata.branch_id!==binding.branch.branch_id||
    !Number.isSafeInteger(binding.branch.version)||binding.branch.version<expected.branch.version||binding.etag!==`"branch:${binding.branch.branch_id}:${binding.branch.version}"`||
    revision.canonical_model?.dimension!==dimension||revision.source_document!==source)throw new APIError('API_MODEL_BINDING_INVALID');
  const hash='sha256:'+Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(source))),b=>b.toString(16).padStart(2,'0')).join('');
  if(metadata.source_hash!==hash)throw new APIError('SERVER_MODEL_SOURCE_CHECKSUM_INVALID');
}
