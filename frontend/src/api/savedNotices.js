import { requestJson } from './client.js';

export function getSavedNotices(profileId) {
  return requestJson(`/api/profiles/${encodeURIComponent(profileId)}/saved-notices`);
}

export function setSavedNotice(profileId, noticeId, saved) {
  return requestJson(`/api/profiles/${encodeURIComponent(profileId)}/saved-notices/${encodeURIComponent(noticeId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ saved }),
  });
}
