import { useEffect, useState } from 'react';
import { getAiStatus } from '../api/aiStatus.js';

const stateLabels = {
  warming: '준비 중',
  ready: '준비 완료',
  unavailable: '사용 불가',
  disabled: '사용 불가',
};

export default function AiStatus() {
  const [state, setState] = useState(null);

  useEffect(() => {
    let active = true;
    getAiStatus()
      .then((response) => { if (active) setState(response.state); })
      .catch(() => { if (active) setState('unknown'); });
    return () => { active = false; };
  }, []);

  const label = state === null ? '상태 확인 중…' : stateLabels[state] ?? '상태 미확인';
  const tone = Object.hasOwn(stateLabels, state) ? state : 'unknown';
  return <span className={`ai-status ai-status--${tone}`} role="status">AI {label}</span>;
}
