import { requestJson } from './client.js';

export function getRepairPlan(applicationId) {
  return requestJson(`/api/applications/${encodeURIComponent(applicationId)}/repair-plan`, {
    method: 'POST',
    timeoutMs: 90000,
  });
}
