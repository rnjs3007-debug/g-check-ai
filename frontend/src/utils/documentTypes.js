// 문서 업로드 화면에서 사용하는 서류 종류와 표시 이름을 함께 재사용합니다.
export const documentTypes = [
  ['business_registration', '사업자등록증'],
  ['business_certificate', '사업자등록증명'],
  ['exam_proof', '응시확인서'],
  ['exam_receipt', '응시료 영수증'],
  ['residence_record', '주민등록 초본'],
  ['health_insurance_record', '건강보험 자격 확인서'],
  ['bank_account_copy', '통장 사본'],
];

// 합성 공고의 승인 규칙-서류 연결은 backend/scripts/seed_demo.py의 고정 시연 자료와 같다.
const syntheticRuleDocumentTypes = {
  'synthetic-demo-personal': { 'exam-date': 'exam_proof', 'exam-name': 'exam_proof', 'residence-month': 'residence_record' },
  'synthetic-demo-business': { 'registration-number': 'business_registration', 'opened-date': 'business_registration' },
};

export function replacementTypeForStep(step, noticeId) {
  const normalize = (value) => String(value ?? '').replace(/\s+/g, '');
  const documents = Array.isArray(step.documents) ? step.documents : [];
  const matches = new Set(documents.flatMap((name) =>
    documentTypes.filter(([, label]) => normalize(name) === normalize(label)).map(([type]) => type),
  ));
  // 날짜 항목에는 documents가 없으므로 서버가 반환한 항목명에서 서류명을 찾는다.
  if (matches.size === 0 && typeof step.title === 'string') {
    const title = normalize(step.title);
    for (const [type, label] of [...documentTypes].sort((a, b) => b[1].length - a[1].length)) {
      if (title.includes(normalize(label))) {
        matches.add(type);
        break;
      }
    }
  }
  if (matches.size === 0 && syntheticRuleDocumentTypes[noticeId]?.[step.item_id]) {
    matches.add(syntheticRuleDocumentTypes[noticeId][step.item_id]);
  }
  return matches.size === 1 ? [...matches][0] : null;
}
