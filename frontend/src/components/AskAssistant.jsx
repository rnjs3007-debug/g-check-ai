import { useEffect, useRef, useState } from 'react';
import { askApplication } from '../api/ask.js';
import { getMockAskResponse, suggestedQuestions } from '../mocks/askMock.js';
import { maskSensitiveText } from '../utils/mask.js';

const useMockAsk = import.meta.env.VITE_USE_MOCK_ASK === 'true';
const kindLabels = { tool: '도구', ai: 'AI', verify: '검증' };
const stepNames = {
  get_check_summary: '서류 상태 조회',
  get_item_detail: '점검 항목 조회',
  get_repair_plan: '보완 순서 조회',
  get_previous_result: '이전 결과 조회',
  '답변 검증': 'AI 답변 검증',
  '규칙 답변 대체': '규칙 문장으로 대체',
  '키워드 라우터 대체': '규칙으로 도구 선택',
};
const displayMessage = (value) => maskSensitiveText(value ?? '').split(/(「[^」]*」)/).map((part, index) => index % 2
  ? part : part.replaceAll('문서', '서류').replaceAll('자료', '서류')
    .replaceAll('했습니다', '했어요').replaceAll('다릅니다', '달라요')
    .replaceAll('없습니다', '없어요').replaceAll('입니다', '이에요')).join('');

function AnswerText({ answer }) {
  const text = displayMessage(answer.answer);
  const sentences = text.match(/[^.!?。]+[.!?。]?/g)?.map((part) => part.trim()).filter(Boolean) ?? [];
  return Array.isArray(answer.citations) && answer.citations.length > 1 && sentences.length > 1
    ? <ul className="ask-assistant__answer-list">{sentences.map((sentence, index) => <li key={`${index}-${sentence}`}>{sentence}</li>)}</ul>
    : <p>{text}</p>;
}

export default function AskAssistant({ applicationId, plan, hasUnresolvedItems = true }) {
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [suggestionsOpen, setSuggestionsOpen] = useState(true);
  const requestId = useRef(0);

  useEffect(() => {
    if (!loading) return undefined;
    setElapsedSeconds(0);
    const timer = window.setInterval(() => setElapsedSeconds((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, [loading]);

  async function submit(value) {
    const trimmed = value.trim();
    if (!trimmed || loading) return;
    const current = ++requestId.current;
    setQuestion(trimmed);
    setSuggestionsOpen(false);
    setAnswer(null);
    setError('');
    setLoading(true);
    try {
      const result = useMockAsk
        ? await new Promise((resolve) => setTimeout(() => resolve(getMockAskResponse(trimmed, plan)), 180))
        : await askApplication(applicationId, trimmed);
      if (current === requestId.current) setAnswer(result);
    } catch (caught) {
      if (current === requestId.current) setError(`지금은 답변을 불러오지 못했어요. ${caught.message}`);
    } finally {
      if (current === requestId.current) setLoading(false);
    }
  }

  const showAnswer = answer?.scope === 'in_scope' && !(answer.source === 'ai' && answer.verified === false);
  const privacyRefusal = answer?.scope === 'out_of_scope'
    && /주민등록번호|사업자등록번호|계좌번호|전화번호|개인정보/.test(question);
  const questions = (hasUnresolvedItems ? [...new Set([
    ...(Array.isArray(answer?.suggested_questions) ? answer.suggested_questions : []),
    ...suggestedQuestions,
  ].filter((value) => typeof value === 'string' && value.trim() && value !== question))] : [suggestedQuestions[2]])
    .filter((value) => value !== question).slice(0, 3);
  const planOrder = new Map((plan?.steps ?? []).filter((step) => step.item_id != null).map((step) => [step.item_id, step.order]));

  return <section className="ask-assistant" aria-label="질문과 답변">
    {useMockAsk && <p className="hint">시연용 예시 답변이에요. 실제 AI·도구를 실행하지 않아요.</p>}
    <details className="ask-assistant__suggestions" open={suggestionsOpen} onToggle={(event) => setSuggestionsOpen(event.currentTarget.open)}>
      <summary>추천 질문 보기</summary>
      <div className="ask-assistant__suggestion-buttons">
      {questions.map((suggestion) => <button className="button button--secondary" type="button" key={suggestion}
        disabled={loading} onClick={() => submit(suggestion)}>{suggestion}</button>)}
      </div>
    </details>
    <form className="ask-assistant__form" onSubmit={(event) => { event.preventDefault(); submit(question); }}>
      <label htmlFor="ask-question">질문</label>
      <input id="ask-question" type="text" value={question} maxLength={200} placeholder="궁금한 내용을 입력하세요"
        onChange={(event) => setQuestion(event.target.value)} onKeyDown={(event) => {
          if (event.key === 'Enter' && event.nativeEvent.isComposing) event.preventDefault();
        }} disabled={loading} />
      <button className="button" type="submit" disabled={loading || !question.trim()}>질문하기</button>
    </form>
    {loading && <p role="status" aria-live="polite">답변을 확인 중이에요… {elapsedSeconds}초</p>}
    {error && <p className="feedback feedback--error" role="alert">{error}</p>}
    {answer && <div className="ask-assistant__answer" aria-live="polite">
      {answer.scope === 'out_of_scope' ? <><span className="repair-plan-source__badge repair-plan-source__badge--rule">규칙 답변</span>{privacyRefusal && <p><strong>개인정보는 안내할 수 없어요.</strong></p>}<AnswerText answer={answer} /></>
        : answer.source === 'ai' && answer.verified === false ? <p>근거를 확인하지 못해 답변을 표시하지 않았어요.</p>
          : <>
            <span className={answer.source === 'ai' ? 'ai-badge' : 'repair-plan-source__badge repair-plan-source__badge--rule'}>
              {answer.source === 'ai' ? 'AI' : '규칙 답변'}
            </span>
            <AnswerText answer={answer} />
            {showAnswer && Array.isArray(answer.citations) && answer.citations.length > 0 && <div className="ask-assistant__citations" aria-label="근거 항목">
              {answer.citations.map((citation, index) => <span className="ask-assistant__citation" key={`${citation.item_id}-${index}`}>
                {planOrder.has(citation.item_id) && `항목 ${planOrder.get(citation.item_id)} · `}{maskSensitiveText(citation.title)}
                {citation.page != null && ` · ${citation.page}쪽`}
              </span>)}
            </div>}
            {answer.source === 'rule' && answer.fallback_reason && <p className="hint">AI 답변을 확인하지 못해 규칙 답변을 보여드려요.</p>}
          </>}
      {showAnswer && Array.isArray(answer.steps) && answer.steps.length > 0 && <details className="ask-assistant__details">
        <summary>답변에 사용한 단계</summary>
        <h4>어떤 도구로 확인했는지</h4>
        <ol>{[...answer.steps].sort((a, b) => a.order - b.order).map((step, index) => <li key={`${step.order}-${index}`}>
          <strong>[{kindLabels[step.kind] ?? step.kind}] {maskSensitiveText(stepNames[step.name] ?? step.name)}</strong>
          <p>{displayMessage(step.summary)}</p>
        </li>)}</ol>
      </details>}
    </div>}
  </section>;
}
