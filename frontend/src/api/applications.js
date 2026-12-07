import { requestJson } from './client.js';

export function getRecommendations(profileId, mode) {
  return requestJson('/api/recommendations', {
    method: 'POST',
    body: JSON.stringify({ profile_id: profileId, mode }),
  });
}

export function createApplication(profileId, noticeId) {
  return requestJson('/api/applications', {
    method: 'POST',
    body: JSON.stringify({ profile_id: profileId, notice_id: noticeId }),
  });
}

export function getApplication(applicationId) {
  return requestJson(`/api/applications/${encodeURIComponent(applicationId)}`);
}

export function confirmApplicationFacts(applicationId, applicantName, applicationDate) {
  return requestJson(`/api/applications/${encodeURIComponent(applicationId)}/facts`, {
    method: 'PATCH',
    body: JSON.stringify({
      applicant_name: applicantName.trim() || null,
      application_date: applicationDate || null,
      confirmed: true,
    }),
  });
}

export function attachApplicationDocument(applicationId, documentId) {
  return requestJson(`/api/applications/${encodeURIComponent(applicationId)}/documents`, {
    method: 'PATCH',
    body: JSON.stringify({ document_id: documentId }),
  });
}

export function runApplicationCheck(applicationId) {
  return requestJson(`/api/applications/${encodeURIComponent(applicationId)}/checks`, {
    method: 'POST',
    timeoutMs: 90000,
  });
}

export function getCheck(checkId) {
  return requestJson(`/api/checks/${encodeURIComponent(checkId)}`);
}
