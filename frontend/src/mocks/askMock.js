export const suggestedQuestions = [
  '왜 이 서류가 문제인가요?',
  '무엇부터 고쳐야 하나요?',
  '고친 뒤에 뭘 하면 되나요?',
];

export function getMockAskResponse(question, plan) {
  const first = [...(plan?.steps ?? [])].sort((a, b) => a.order - b.order).find((step) => !step.resolved);
  const citations = first?.item_id && first?.title
    ? [{ item_id: first.item_id, title: first.title, page: first.evidence?.page ?? null }]
    : [];
  const steps = [
    { order: 1, kind: 'tool', name: '목업용 확인 단계', summary: '시연용 보완 계획의 항목을 화면에서 참고했어요. 실제 도구 실행 결과가 아니에요.' },
    { order: 2, kind: 'ai', name: '목업용 설명 단계', summary: '예시 답변을 표시합니다. 실제 AI 모델을 실행하지 않았습니다.' },
    { order: 3, kind: 'verify', name: '목업용 근거 단계', summary: '예시 근거 항목을 화면에서 참고했어요. 실제 인용 검증 결과가 아니에요.' },
  ];
  if (question.includes('근거를 확인할 수 없') || question.includes('검증 실패 예시')) {
    return { source: 'ai', verified: false, scope: 'in_scope', answer: '', citations: [], steps };
  }
  if (!/서류|검수|보완|신청|근거|고치|다시 검사/.test(question)) {
    return { source: 'rule', verified: false, scope: 'out_of_scope', answer: '', citations: [], steps: [] };
  }
  if (question === suggestedQuestions[0]) {
    return { source: 'ai', verified: true, scope: 'in_scope',
      answer: first ? `시연용 보완 계획의 “${first.title}” 항목: ${first.reason}` : '현재 시연용 보완 계획에서 확인할 항목이 없습니다.',
      citations, steps };
  }
  if (question === suggestedQuestions[1]) {
    return { source: 'rule', verified: false, scope: 'in_scope',
      answer: first ? `시연용 보완 계획의 첫 항목은 “${first.title}”이에요. ${first.action}` : '현재 시연용 보완 계획에서 확인할 항목이 없어요.',
      citations, steps };
  }
  return { source: 'rule', verified: false, scope: 'in_scope',
    answer: first ? plan?.next_step || '보완 후 다시 검사하기를 실행해 주세요.' : '현재 시연용 보완 계획에서 해결할 항목이 없습니다.',
    citations, steps };
}
