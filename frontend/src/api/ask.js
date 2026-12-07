import { requestJson } from './client.js';

export function askApplication(applicationId, question) {
  return requestJson(`/api/applications/${encodeURIComponent(applicationId)}/ask`, {
    method: 'POST',
    body: JSON.stringify({ question }),
    timeoutMs: 30000,
  });
}
