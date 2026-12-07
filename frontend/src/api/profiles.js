import { requestJson } from './client.js';

export function createProfile(profile) {
  return requestJson('/api/profiles', { method: 'POST', body: JSON.stringify(profile) });
}

export function getProfile(profileId) {
  return requestJson(`/api/profiles/${encodeURIComponent(profileId)}`);
}

export function updateProfile(profileId, profile) {
  return requestJson(`/api/profiles/${encodeURIComponent(profileId)}`, {
    method: 'PATCH',
    body: JSON.stringify(profile),
  });
}
