import { maskSensitiveText } from '../utils/mask.js';
import { repairNames } from '../utils/repairNames.js';
import { fallbackReasonText } from '../utils/aiDisplay.js';

const stepRoles = {
  '서류 추출': '도구',
  '규칙 판정': '규칙',
  '근거 검색': '도구',
  '승인 규칙 근거 조회': '규칙',
  '설명 생성·검증': 'AI 설명 + 코드 검증',
  '우선순위 계산': '규칙',
};

const stepStatusLabels = { done: '완료', skipped: '건너뜀', waiting: '대기', failed: '실패', fallback: '기본 안내' };
const explanationSourceLabels = { llm: 'AI 설명', fallback: '기본 안내' };

export function EvidenceDetails({ evidence }) {
  return (
    <details className="explain-detail">
      <summary id="evidence-title">공고 근거 {evidence.length}건 보기</summary>
      {evidence.map((item, index) => <p key={`${item.ruleId}-${index}`}>“{maskSensitiveText(item.quote)}”<br />{item.noticeId || '공고 미확인'} · {item.page ? `${item.page}쪽` : '쪽 미확인'}{item.ruleId ? ` · ${item.ruleId}` : ''}</p>)}
      {evidence.length === 0 && <p>표시할 공고 근거가 없습니다.</p>}
    </details>
  );
}

export default function ExplainPreview({ view, showPriority = true, issueCount = 0 }) {
  const { steps, explanation, priority, isMock } = view;
  const friendlyText = (value) => String(value ?? '').split(/(「[^」]*」)/).map((part, index) => index % 2
    ? part : part.replaceAll('자료', '서류').replaceAll('문서', '서류').replaceAll('했습니다', '했어요')
      .replaceAll('없습니다', '없어요').replaceAll('불일치입니다', '불일치예요')
      .replaceAll('입니다', '이에요').replaceAll('올려주세요', '올려 주세요').replaceAll('교체해주세요', '교체해 주세요')
      .replaceAll('해주세요', '해 주세요').replaceAll('해줘요', '해 줘요')).join('');
  function priorityTitle(item) {
    const matched = view.items.find((entry) => entry.rule_id === item.ruleId);
    return repairNames[item.ruleId] ?? (matched?.message ? maskSensitiveText(matched.message) : '보완 항목');
  }
  return (
    <div className="explain-preview">
      {isMock && <p className="preview-badge">미리보기 · 아래 내용은 예시 데이터이며 현재 검수 응답이 아닙니다.</p>}
      <details className="explain-detail" open>
        <summary id="steps-title">점검이 진행된 과정</summary>
        <p>서류를 확인하고, 승인된 공고 규칙으로 판단한 뒤 결과를 살펴봤어요.</p>
        <ol>{steps.map((step) => {
          const role = step.name === '공고 선택' ? '규칙' : step.name === '설명 생성·검증' && explanation.source !== 'llm' ? '규칙 안내'
            : step.role?.trim() ? step.role : stepRoles[step.name];
          const detail = step.name === '설명 생성·검증' && explanation.source === 'llm'
            ? 'AI 설명에 쓴 공고 문장이 실제 공고에 있는지 확인했어요.'
            : step.name === '승인 규칙 근거 조회' && role === '규칙'
              ? step.detail.replace(/^\[규칙\]\s*/, '') : step.detail;
          return <li key={step.name}>
            <strong>{step.name}</strong>{role && <small> [{role}]</small>}{step.status !== 'done' && <> · 상태: {stepStatusLabels[step.status] ?? step.status}</>}{detail && <> · {friendlyText(detail)}</>}
          </li>;
        })}</ol>
        {steps.length === 0 && <p>표시할 단계 로그가 없습니다.</p>}
      </details>
      <details className={`explanation-box explanation-box--${explanation.source === 'llm' ? 'ai' : 'fallback'}`} open>
        <summary id="explanation-title">{explanation.source === 'llm' ? <><span className="ai-badge">AI</span> {issueCount > 1 ? '대표 항목 설명' : '설명'}</> : issueCount > 1 ? '대표 항목 규칙 안내' : '규칙 안내'}</summary>
        <p>{friendlyText(maskSensitiveText(explanation.text)) || '표시할 설명이 없어요.'}</p>
        {explanation.source === 'fallback' && fallbackReasonText(explanation.fallbackReason) && (
          <p className="hint">{fallbackReasonText(explanation.fallbackReason)}</p>
        )}
        {!isMock && <details className="explain-detail"><summary>설명 출처 확인</summary>
          <p className="hint">출처: {explanationSourceLabels[explanation.source] ?? explanation.source} · 공고 문장 확인: {explanation.citationVerified ? '확인됨' : '확인 필요'}{explanation.model ? ` · 모델: ${explanation.model}` : ''}</p>
        </details>}
      </details>
      {showPriority && <section aria-labelledby="priority-title">
        <h4 id="priority-title">보완 우선순위</h4>
        <p className="hint">규칙 판정에 따른 보완 순서예요.</p>
        <ol>{priority.map((item, index) => <li key={`${item.ruleId}-${index}`}><strong>{priorityTitle(item)}</strong> · {item.reason?.replaceAll('자료', '서류')}</li>)}</ol>
        {priority.length === 0 && <p>보완 우선순위 항목이 없습니다.</p>}
      </section>}
    </div>
  );
}
