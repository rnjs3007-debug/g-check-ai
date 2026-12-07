import { useState } from 'react';
import ExplainPreview from './ExplainPreview.jsx';
import { getCheckItemGuidance } from '../api/guidance.js';
import { maskSensitiveText, maskSensitiveValue } from '../utils/mask.js';
import { getExplainViewModel } from '../utils/explainAdapter.js';
import { repairNames } from '../utils/repairNames.js';
import { documentTypes } from '../utils/documentTypes.js';
import { fallbackReasonText } from '../utils/aiDisplay.js';

const statusLabels = {
  ok: '확인 완료',
  missing: '누락 · 보완 필요',
  mismatch: '기준과 다름',
  needs_review: '확인 필요',
  manual_review: '확인 필요',
};
const statusIcons = { ok: '✓', missing: '!', mismatch: '≠', needs_review: '?', manual_review: '?' };

function StatusText({ status }) {
  return <><span className="check-status-icon" aria-hidden="true">{statusIcons[status] ?? '•'}</span>{statusLabels[status] ?? status}</>;
}

function Evidence({ title, evidence }) {
  if (!evidence) return null;
  return (
    <div className="check-evidence">
      <strong>{title}</strong>
      {evidence.quote && <p>“{maskSensitiveText(evidence.quote)}”</p>}
      {evidence.basis && <p>{evidence.basis === 'user_corrected' ? '사용자가 확인·수정한 값' : maskSensitiveText(evidence.basis)}</p>}
      {(evidence.file_name || evidence.page != null) && <small>{evidence.file_name ? maskSensitiveText(evidence.file_name) : '공고'}{evidence.page != null && ` · ${evidence.page}쪽`}</small>}
    </div>
  );
}

function GuidanceButton({ checkId, ruleId, nextAction }) {
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);

  async function loadGuidance() {
    setLoading(true);
    setResult(null);
    try {
      const response = await getCheckItemGuidance(checkId, ruleId);
      if (typeof response.guidance?.text !== 'string') throw new Error('안내 문장을 받지 못했어요.');
      setResult({ guidance: response.guidance });
    } catch {
      setResult({ failed: true });
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="guidance-result">
      <button className="button button--secondary" type="button" onClick={loadGuidance} disabled={loading}>
        {loading ? 'AI 확인 안내 생성 중…' : '확인 방법 보기'}
      </button>
      {result?.guidance && (
        <div className={`guidance-box guidance-box--${result.guidance.source === 'llm' ? 'ai' : 'fallback'}`} role="status">
          {result.guidance.source === 'llm' ? (
            <strong><span className="ai-badge">AI</span> 안내 · 공고 문장 {result.guidance.citation_verified ? '확인됨' : '확인 필요'}{result.guidance.model ? ` · ${result.guidance.model}` : ''} (판정 아님)</strong>
          ) : (
            <strong>안내 · 판정 아님</strong>
          )}
          <p>{maskSensitiveText(result.guidance.text)}</p>
          {result.guidance.source === 'fallback' && fallbackReasonText(result.guidance.fallback_reason) && (
            <p className="hint">{fallbackReasonText(result.guidance.fallback_reason)}</p>
          )}
        </div>
      )}
      {result?.failed && <p role="status">{maskSensitiveText(nextAction)}</p>}
    </div>
  );
}

export default function CheckResults({ check, showExplainPreview = true, showPriority = true, onGoToUpload }) {
  if (!check) return null;
  const view = getExplainViewModel(check);
  const titleId = `check-title-${check.check_id}`;
  const priorityOrder = new Map(view.priority.map((item, index) => [item.ruleId, index]));
  const repairItems = view.items.filter((item) => item.status === 'missing' || item.status === 'mismatch')
    .sort((left, right) => (priorityOrder.get(left.rule_id) ?? Infinity) - (priorityOrder.get(right.rule_id) ?? Infinity));
  const reviewItems = view.items.filter((item) => item.status === 'needs_review' || item.status === 'manual_review');
  const resolvedItems = view.items.filter((item) => item.resolved === true && item.status === 'ok');
  const otherItems = view.items.filter((item) => !repairItems.includes(item) && !reviewItems.includes(item) && !resolvedItems.includes(item));
  const repairIds = new Set(repairItems.map((item) => item.rule_id));
  const repairPriority = view.priority.filter((item) => repairIds.has(item.ruleId));
  const prioritizedIds = new Set(repairPriority.map((item) => item.ruleId));
  for (const item of repairItems) {
    if (!prioritizedIds.has(item.rule_id)) {
      repairPriority.push({ ruleId: item.rule_id, level: item.status, reason: item.next_action ?? '' });
      prioritizedIds.add(item.rule_id);
    }
  }
  const examProofMissing = check.notice_id === 'synthetic-demo-personal'
    ? repairItems.filter((item) => item.status === 'missing' && ['exam-date', 'exam-name'].includes(item.rule_id)) : [];
  const groupExamProof = examProofMissing.length === 2;
  const displayedRepairItems = groupExamProof
    ? repairItems.filter((item) => !examProofMissing.includes(item)) : repairItems;
  const allConfirmed = view.items.length > 0 && view.items.every((item) => item.status === 'ok');

  function renderItem(item, isReview = false) {
    const knownName = repairNames[item.rule_id];
    const quote = String(item.notice_evidence?.quote ?? '').replace(/\s+/g, '');
    const documentName = [...documentTypes].sort((a, b) => b[1].length - a[1].length)
      .find(([, label]) => quote.includes(label.replace(/\s+/g, '')))?.[1];
    const displayTitle = knownName ?? documentName ?? (isReview ? '공고 조건' : '서류 점검 항목');
    const comparison = item.compared_values ?? {};
    const hasCutoff = Object.hasOwn(comparison, 'cutoff') && Object.hasOwn(comparison, 'actual');
    const hasExpected = Object.hasOwn(comparison, 'expected') && Object.hasOwn(comparison, 'actual');
    const concreteAction = item.rule_id === 'exam-date' && item.status === 'mismatch'
      && typeof comparison.cutoff === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(comparison.cutoff)
      ? `${comparison.cutoff} 이후에 응시한 확인서로 교체하세요.` : item.next_action;
    const visibleMessage = typeof item.message === 'string' && item.message.trim()
      && item.message.trim() !== String(item.notice_evidence?.quote ?? '').trim();
    const changeLabel = item.previous_status == null ? '' : item.previous_status !== 'ok' && item.status === 'ok'
      ? '해결됨' : item.previous_status !== 'ok' && item.status !== 'ok'
        ? '계속 남음' : item.previous_status === 'ok' && item.status !== 'ok' ? '새로 발견됨' : '';
    return (
      <article key={item.rule_id} className={`check-item check-item--${statusIcons[item.status] ? item.status : 'unknown'}`}>
        <h4>{displayTitle}</h4>
        <span className={`check-status check-status--${item.status}`}><StatusText status={item.status} /></span>
        <small className="hint">판정: 규칙</small>
        {item.status === 'missing' ? <p>점검에 필요한 서류나 값을 확인하지 못했어요.</p> : visibleMessage && (isReview
          ? <p>확인할 공고 조건: {maskSensitiveText(item.message.replace(/^확인할 공고 조건:\s*/, ''))}</p>
          : <p>{maskSensitiveText(item.message.replaceAll('문서', '서류').replaceAll('자료', '서류')
            .replaceAll('빠릅니다', '빨라요').replaceAll('다릅니다', '달라요').replaceAll('없습니다', '없어요')
            .replaceAll('아닙니다', '아니에요').replaceAll('이후입니다', '이후예요').replaceAll('일치합니다', '일치해요'))}</p>)}
        {item.status === 'missing' ? <p>해야 할 일: 서류와 읽은 값을 확인한 뒤 재검수하세요.</p>
          : !item.resolved && item.status !== 'ok' && concreteAction && <p>해야 할 일: {maskSensitiveText(concreteAction.replaceAll('자료', '서류').replaceAll('수정해주세요', '수정해 주세요').replaceAll('올려주세요', '올려 주세요').replaceAll('교체해주세요', '교체해 주세요'))}</p>}
        {(item.status === 'missing' || item.status === 'mismatch') && onGoToUpload && <button className="button button--secondary" type="button" onClick={onGoToUpload}>서류 올리기 단계로 이동</button>}
        {item.status === 'mismatch' && hasExpected && <p>신청 정보가 틀렸다면 새 신청으로 다시 시작하세요.</p>}
        {isReview && import.meta.env.VITE_ENABLE_GUIDANCE === 'true' && check.check_id && item.rule_id && (
          <GuidanceButton key={`${check.check_id}-${item.rule_id}`} checkId={check.check_id} ruleId={item.rule_id} nextAction={item.next_action} />
        )}
        <Evidence title="공고가 요구하는 것" evidence={item.notice_evidence} />
        {(item.document_evidence ?? []).map((evidence, index) => (
          <Evidence key={`${item.rule_id}-${index}`} title="서류에 적힌 내용" evidence={evidence} />
        ))}
        {(hasCutoff || hasExpected) && <dl className="check-comparison">
          <div><dt>{hasCutoff ? '공고 기준' : '신청 정보'}</dt><dd>{maskSensitiveValue(hasCutoff ? 'cutoff' : 'expected', hasCutoff ? comparison.cutoff : comparison.expected) ?? '미확인'}</dd></div>
          <div><dt>내 서류</dt><dd>{maskSensitiveValue('actual', comparison.actual) ?? '미확인'}</dd></div>
        </dl>}
        {changeLabel && <p className="check-change"><span className="resolved-badge">{changeLabel}</span> 이전: {statusLabels[item.previous_status] ?? item.previous_status} → 지금: {statusLabels[item.status] ?? item.status}</p>}
      </article>
    );
  }

  return (
    <section className="check-results" aria-labelledby={titleId}>
      <h3 id={titleId}>제출서류 검수 결과</h3>
      {allConfirmed && <p className="feedback feedback--success">이 공고의 점검 규칙 {view.items.length}건을 모두 통과했어요. 합격·선정 판단은 아니에요. 접수 기간과 제출 방법은 공고문에서 직접 확인하세요.</p>}
      {check.comparison_summary && <p className="check-comparison-summary">이전 점검: 보완 필요 {check.comparison_summary.previous_issue_count}건 → 이번: {check.comparison_summary.current_issue_count}건</p>}
      <p>보완 필요 <strong>{repairItems.length}건</strong>{reviewItems.length > 0 && ` · 직접 확인할 조건 ${reviewItems.length}건`}</p>
      {resolvedItems.length > 0 && <p className="resolved-badge">✓ 해결됨 {resolvedItems.length}건</p>}
      <div className="check-groups">
        {repairItems.length > 0 && (
          <details className="check-group" open>
            <summary>보완할 서류 {repairItems.length}건</summary>
            <div className="check-items">
              {groupExamProof && <article className="check-item check-item--missing">
                <h4>응시확인서</h4>
                <span className="check-status check-status--missing"><StatusText status="missing" /></span>
                <p>응시확인서가 없어 응시일과 성명을 확인할 수 없어요.</p>
                {examProofMissing.map((item) => <Evidence key={item.rule_id} title="공고가 요구하는 것" evidence={item.notice_evidence} />)}
                {onGoToUpload && <button className="button button--secondary" type="button" onClick={onGoToUpload}>서류 올리기 단계로 이동</button>}
              </article>}
              {displayedRepairItems.map((item) => renderItem(item))}
            </div>
          </details>
        )}
        {reviewItems.length > 0 && (
          <details className="check-group">
            <summary>직접 확인할 공고 조건 {reviewItems.length}건</summary>
            <div className="check-items">{reviewItems.map((item) => renderItem(item, true))}</div>
          </details>
        )}
        {resolvedItems.length > 0 && (
          <details className="check-group check-group--other" open>
            <summary>✓ 해결된 항목 {resolvedItems.length}건</summary>
            <div className="check-items">{resolvedItems.map((item) => renderItem(item))}</div>
          </details>
        )}
        {otherItems.length > 0 && (
          <details className="check-group check-group--other">
            <summary>확인 완료 항목 {otherItems.length}건</summary>
            <div className="check-items">{otherItems.map((item) => renderItem(item))}</div>
          </details>
        )}
      </div>
      {showExplainPreview && <ExplainPreview view={{ ...view, priority: repairPriority }} showPriority={showPriority} issueCount={repairItems.length + reviewItems.length} />}
    </section>
  );
}
