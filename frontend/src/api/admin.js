import { requestJson } from './client.js';

export function getAdminNotices() {
  return requestJson('/api/admin/notices');
}

export function getAdminRules(noticeId) {
  return requestJson(`/api/admin/notices/${encodeURIComponent(noticeId)}/rules`);
}
