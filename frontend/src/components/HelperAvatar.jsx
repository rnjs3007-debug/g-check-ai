import { maskSensitiveText } from '../utils/mask.js';

function subjectParticle(value) {
  const code = value?.charCodeAt(value.length - 1) ?? 0;
  return code >= 0xac00 && code <= 0xd7a3 && (code - 0xac00) % 28 === 0 ? '가' : '이';
}

export default function HelperAvatar({ state, plan, resolved = false, resolvedItemIds = [] }) {
  const steps = [...(plan?.steps ?? [])].sort((left, right) => left.order - right.order);
  const isResolved = (step) => resolved || step.resolved === true || resolvedItemIds.includes(step.item_id);
  const remaining = steps.filter((step) => !isResolved(step));
  const solved = steps.filter(isResolved);
  const aiVerified = plan?.source === 'ai' && plan?.verified === true;

  let message;
  if (state === 'upload') message = '서류를 올려 주세요. 올리면 내용을 읽고 확인할 값을 보여드려요.';
  else if (state === 'confirm') message = '읽은 값이 맞는지 확인해 주세요. 맞으면 [맞아요]를 눌러요.';
  else if (state === 'loading') message = 'AI가 보완 계획을 정리하고 있어요…';
  else if (steps.length > 0 && remaining.length === 0) message = '보완 항목이 모두 해결됐어요.';
  else if (solved.length > 0) {
    const title = maskSensitiveText(solved[solved.length - 1].title);
    message = `${title}${subjectParticle(title)} 해결됐어요. 이제 ${remaining.length}건 남았어요.`;
  }
  else if (plan) message = <>{maskSensitiveText(plan.summary)}<br />{maskSensitiveText(remaining[0]?.title)} · {maskSensitiveText(remaining[0]?.action)}</>;
  else return null;

  return (
    <details className="helper-avatar" open>
      <summary><span className="helper-avatar__icon" aria-hidden="true">🤖</span><strong>안내</strong>
        {state === 'plan' && plan && <span className="helper-avatar__badge">{aiVerified ? 'AI 검증' : '규칙'}</span>}
      </summary>
      <p>{message}</p>
    </details>
  );
}
