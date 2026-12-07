import { requestJson } from './client.js';

export function uploadDocument(file, purpose, documentType) {
  const body = new FormData();
  body.append('file', file);
  body.append('purpose', purpose);
  body.append('document_type', documentType);
  return requestJson('/api/documents', { method: 'POST', body });
}

export function getJob(jobId) {
  return requestJson(`/api/jobs/${encodeURIComponent(jobId)}`);
}

export function confirmBusinessFields(documentId, fields) {
  return requestJson(`/api/documents/${encodeURIComponent(documentId)}/fields`, {
    method: 'PATCH',
    body: JSON.stringify({ fields, confirmed: true }),
  });
}

export function reviewDocumentType(documentId, documentType) {
  return requestJson(`/api/documents/${encodeURIComponent(documentId)}/review`, {
    method: 'PATCH',
    body: JSON.stringify({ document_type: documentType, confirmed: true }),
  });
}

export function confirmDocumentContent(documentId, fields) {
  return requestJson(`/api/documents/${encodeURIComponent(documentId)}/content`, {
    method: 'PATCH',
    body: JSON.stringify({ fields, confirmed: true }),
  });
}
