export const aiRepairPlanMock = {
  source: 'ai',
  verified: true,
  summary: '제출 전에 해결할 항목이 3건 있습니다.',
  fallback_reason: null,
  next_step: '서류 내용을 확인하고 신청에 연결한 뒤 재검수를 실행하세요.',
  steps: [
    {
      order: 1,
      item_id: 'doc-missing-1',
      category: 'missing',
      title: '주민등록등본 제출',
      reason: '필수 서류가 없어 가장 먼저 준비해야 합니다.',
      action: '주민등록등본을 발급받아 업로드하세요.',
      evidence: { quote: '공고 원문 문구', page: 3 },
    },
    {
      order: 2,
      item_id: 'biz-name-mismatch',
      category: 'mismatch',
      title: '상호 불일치',
      reason: '서류마다 상호가 달라 접수 때 확인이 필요합니다.',
      action: '어느 쪽이 맞는지 확인하고 틀린 서류를 바로잡아 다시 업로드하세요.',
      documents: ['신청서', '사업자등록증'],
      evidence: { quote: '공고 원문 문구', page: 4 },
    },
    {
      order: 3,
      item_id: 'biz-date',
      category: 'date',
      title: '사업자등록증 발급일',
      reason: '발급일이 공고 기준보다 오래되어 새 서류가 필요합니다.',
      action: '기준에 맞는 새 사업자등록증으로 교체하세요.',
      evidence: { quote: '공고 원문 문구', page: 3 },
    },
  ],
};

export const ruleRepairPlanMock = {
  ...aiRepairPlanMock,
  source: 'rule',
  verified: false,
  fallback_reason: '검증 실패',
  steps: aiRepairPlanMock.steps.map((step) => ({
    ...step,
    reason: '규칙에 따라 정리한 보완 항목이에요.',
  })),
};
