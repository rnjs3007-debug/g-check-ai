import { requestJson } from './client.js';

export function getAiStatus() {
  return requestJson('/api/ai/status');
}
