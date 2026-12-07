// Preview-only view model. Replace this adapter with backend explanation fields after integration.
const preview = {
  steps: [
    { name: '신청 정보 확인', tool: 'Profile DB', status: '예시 완료', duration_ms: 80 },
    { name: '제출서류 추출값 확인', tool: 'Document Parser', status: '예시 완료', duration_ms: 230 },
    { name: '규칙 검수', tool: 'Rule Engine', status: '예시 완료', duration_ms: 50 },
    { name: '설명 생성', tool: 'AI Explanation', status: '예시', duration_ms: 310 },
  ],
  evidence: [
    { quote: '예시 문장: 제출서류의 정보와 신청 정보를 확인합니다.', page: 2, source: '가상 공고문 (실제 원문 아님)' },
  ],
  explanation: {
    type: 'ai',
    text: '예시 설명: 제출서류의 확인 결과를 읽고 필요한 보완 사항을 살펴보세요. 실제 판정은 규칙 검수 결과를 기준으로 합니다.',
  },
  fallback: {
    type: 'default',
    text: '예시 기본 문장: 제출서류 검수 결과의 항목별 상태와 다음 행동을 확인하세요.',
  },
  priority: [
    { order: 1, title: '보완이 필요한 제출서류 확인', description: '실제 검수 결과의 누락·불일치 항목을 먼저 확인합니다.' },
    { order: 2, title: '수정 후 재검수', description: '서류를 교체하거나 확인한 뒤 재검수를 실행해요.' },
  ],
};

export function getExplainViewModel() {
  return preview;
}
