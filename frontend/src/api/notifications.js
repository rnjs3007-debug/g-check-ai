import { requestJson } from './client.js';

export function getNotifications(profileId, includeResolved = false) {
  const query = new URLSearchParams({ profile_id: profileId });
  if (includeResolved) query.set('include_resolved', 'true');
  return requestJson(`/api/notifications?${query}`);
}

export function refreshNotifications(profileId) {
  return requestJson('/api/notifications/refresh', {
    method: 'POST',
    body: JSON.stringify({ profile_id: profileId }),
  });
}

export function markNotificationRead(notificationId, profileId) {
  return requestJson(`/api/notifications/${encodeURIComponent(notificationId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ profile_id: profileId, read: true }),
  });
}
