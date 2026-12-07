import { requestJson } from './client.js';

export const noticeDraftMockEnabled = import.meta.env.VITE_NOTICE_DRAFT_MOCK === 'true';

const mockCandidates = [
  {
    candidate_id: 'c1', suggested_document_type: 'residence_record', page: 1,
    quote: '주민등록초본 발급일은 신청월이어야 한다.',
    validation_status: 'verified', validation_reason: null,
  },
  {
    candidate_id: 'c2', suggested_document_type: 'business_registration', page: 1,
    quote: '사업자등록증을 제출해야 한다.',
    validation_status: 'verified', validation_reason: null,
  },
  {
    candidate_id: 'c3', suggested_document_type: null, page: 2,
    quote: '시연용 합성 원문에 없는 문장',
    validation_status: 'failed', validation_reason: '지시문 형태의 문구(프롬프트 인젝션 의심)',
  },
];

const mockSteps = [
  { name: '공고 업로드', role: '사람', status: 'done', detail: '합성 PDF 접수' },
  { name: '텍스트 추출', role: '도구', status: 'done', detail: '쪽별 추출(mock)' },
  { name: '후보 제안', role: 'AI(LLM)', status: 'done', detail: '시연용 mock · 모델 실행 없음' },
  { name: '인용 검증', role: '검증', status: 'done', detail: '합성 원문 대조(mock)' },
  { name: '재시도', role: 'AI(LLM)', status: 'done', detail: '시연용 mock 재검증' },
  { name: '담당자 선택', role: '사람', status: 'waiting', detail: '' },
  { name: '초안 저장', role: '규칙', status: 'waiting', detail: '' },
];

let mockDraft = null;

export function uploadNoticeDraft(file, title) {
  if (noticeDraftMockEnabled) {
    mockDraft = {
      draft_id: 'd1', title, status: 'candidates_ready',
      candidates: mockCandidates.map((candidate) => ({ ...candidate })),
      steps: mockSteps.map((step) => ({ ...step })),
    };
    return Promise.resolve(mockDraft);
  }
  const body = new FormData();
  body.append('file', file);
  body.append('title', title);
  return requestJson('/api/admin/notice-drafts', { method: 'POST', body });
}

export function getNoticeDraft(draftId) {
  if (noticeDraftMockEnabled) {
    return mockDraft?.draft_id === draftId
      ? Promise.resolve(mockDraft)
      : Promise.reject(new Error('HTTP 404: 공고 초안을 찾을 수 없습니다.'));
  }
  return requestJson(`/api/admin/notice-drafts/${encodeURIComponent(draftId)}`);
}

export function saveNoticeDraft(draftId, selections) {
  if (noticeDraftMockEnabled) {
    if (mockDraft?.draft_id !== draftId) return Promise.reject(new Error('HTTP 404: 공고 초안을 찾을 수 없습니다.'));
    const verifiedIds = new Set(mockDraft.candidates.filter((candidate) => candidate.validation_status === 'verified').map((candidate) => candidate.candidate_id));
    if (selections.some((selection) => !verifiedIds.has(selection.candidate_id))) {
      return Promise.reject(new Error('검증을 통과하지 않은 후보는 저장할 수 없습니다.'));
    }
    const savedSelections = selections.map((selection) => {
      const candidate = mockDraft.candidates.find((item) => item.candidate_id === selection.candidate_id);
      return {
        candidate_id: selection.candidate_id,
        ai_suggested_type: candidate.suggested_document_type,
        selected_type: selection.document_type,
        changed_by_human: selection.document_type !== candidate.suggested_document_type,
      };
    });
    mockDraft = {
      ...mockDraft,
      saved_notice_id: 'synthetic-upload-mock',
      selections: savedSelections,
      steps: mockDraft.steps.map((step) => (
        step.name === '담당자 선택' || step.name === '초안 저장' ? { ...step, status: 'done' } : step
      )),
    };
    return Promise.resolve({
      notice_id: 'synthetic-upload-mock', approval_status: 'draft',
      check_supported: false, demo_only: true,
      selections: savedSelections,
      steps: mockDraft.steps,
    });
  }
  return requestJson(`/api/admin/notice-drafts/${encodeURIComponent(draftId)}/save`, {
    method: 'POST', body: JSON.stringify({ selections }),
  });
}
