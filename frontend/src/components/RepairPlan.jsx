import { maskSensitiveText } from '../utils/mask.js';
import { replacementTypeForStep } from '../utils/documentTypes.js';

export default function RepairPlan({ plan, noticeId, resolved = false, resolvedItemIds = [], isMock = true, onReplaceDocument }) {
  const spacedRequest = (value) => String(maskSensitiveText(value) ?? '').replaceAll('해주세요', '해 주세요').replaceAll('해줘요', '해 줘요');
  const aiVerified = plan.source === 'ai' && plan.verified === true;
  const steps = [...(plan.steps ?? [])].sort((left, right) => left.order - right.order);
  const isResolved = (step) => (isMock && (resolved || resolvedItemIds.includes(step.item_id))) || step.resolved === true;
  const pendingCount = steps.filter((step) => !isResolved(step)).length;
  const nextAction = pendingCount === 0 ? '모두 해결됐어요' : '점검 결과를 바탕으로 보완 순서를 정리했어요';

  function stepDetails(step) {
    return <>
      <div className="repair-plan-action"><strong>해야 할 일</strong><p>{spacedRequest(step.action)}</p></div>
      {step.category === 'mismatch' && Array.isArray(step.documents) && step.documents.length >= 2
        && step.documents.every((document) => typeof document === 'string' && document.trim()) && (
        <div className="repair-plan-documents" aria-label="비교 서류">
          {step.documents.map((document, index) => (
            <span className="repair-plan-document-part" key={`${step.item_id}-${index}`}>
              {index > 0 && <span aria-hidden="true">↔</span>}
              <span className="repair-plan-document">{maskSensitiveText(document)}</span>
            </span>
          ))}
        </div>
      )}
      {step.evidence && <p className="repair-plan-evidence">근거: “{maskSensitiveText(step.evidence.quote)}”{step.evidence.page != null && ` · ${step.evidence.page}쪽`}</p>}
    </>;
  }

  return (
    <section className="repair-plan-card" aria-labelledby="repair-plan-title">
      <h3 id="repair-plan-title">보완 계획</h3>
      {isMock && <p className="hint">시연용 합성 보완 계획</p>}
      <div className="repair-plan-headline"><span>다음에 할 일</span><strong>{nextAction}</strong></div>
      <p className="repair-plan-summary">{isMock && resolved ? '현재 보완이 필요한 항목이 없습니다.'
        : isMock && resolvedItemIds.length > 0 ? `남은 보완 항목은 ${pendingCount}건이에요.` : spacedRequest(plan.summary)}</p>
      <p className="repair-plan-source">
        <span className={`repair-plan-source__badge ${aiVerified ? 'repair-plan-source__badge--ai' : 'repair-plan-source__badge--rule'}`}>
          {aiVerified ? 'AI 작성' : '규칙 계획'}
        </span>
        {aiVerified && <span>형식과 근거를 확인했어요</span>}
      </p>
      <ol className="repair-plan-steps">
        {steps.map((step) => {
          const done = isResolved(step);
          const replacementType = replacementTypeForStep(step, noticeId);
          const replaceable = ['missing', 'mismatch', 'date'].includes(step.category);
          return <li className={`repair-plan-step ${done ? 'repair-plan-step--resolved' : ''}`} key={step.item_id}>
            {done ? <details><summary>✓ {maskSensitiveText(step.title)} · 해결됨</summary>{stepDetails(step)}</details> : <>
              <h4>{step.order}. {maskSensitiveText(step.title)}</h4>
              {stepDetails(step)}
              {replaceable && <button className="button repair-plan-replace" type="button" disabled={!replacementType || !onReplaceDocument}
                onClick={() => onReplaceDocument?.(replacementType, step.item_id)}>이 서류 다시 올리기</button>
              }
              {replaceable && !replacementType && <p className="repair-plan-blocker">서류 종류를 알 수 없어요. 제출 서류 올리기 단계에서 직접 골라 주세요.</p>}
              <span className="repair-plan-status">해결 필요</span>
            </>}
          </li>;
        })}
      </ol>
    </section>
  );
}
