import { requestJson } from './client.js';

export function getCheckItemGuidance(checkId, ruleId) {
  return requestJson(`/api/checks/${encodeURIComponent(checkId)}/items/${encodeURIComponent(ruleId)}/guidance`, {
    method: 'POST',
    timeoutMs: 30000,
  });
}
