import { useState } from 'react';
import { getNoticeDraft, noticeDraftMockEnabled, saveNoticeDraft, uploadNoticeDraft } from '../api/noticeDrafts.js';

const documentTypes = [
  ['business_registration', '사업자등록증'],
  ['business_certificate', '사업자등록증명'],
  ['exam_proof', '응시확인서'],
  ['exam_receipt', '응시료 영수증'],
  ['residence_record', '주민등록 초본'],
  ['health_insurance_record', '건강보험 자격 확인서'],
  ['bank_account_copy', '통장 사본'],
];
const stepStatusLabels = { done: '완료', skipped: '건너뜀', waiting: '대기', failed: '실패' };
const managerSteps = [
  ['① 공고 올리기', '공고 이름을 쓰고 PDF 파일을 올려 주세요.'],
  ['② AI가 찾은 점검 항목 확인', 'AI가 찾은 항목과 공고 근거를 확인해 주세요.'],
  ['③ 저장할 항목 선택', '실제 점검에 사용할 항목을 선택해 주세요.'],
  ['④ 임시 저장(승인 전)', '선택한 항목을 확인한 뒤 임시 저장하세요.'],
];

function documentTypeLabel(type) {
  return documentTypes.find(([id]) => id === type)?.[1] ?? '서류 종류 확인 필요';
}

function validationReason(reason) {
  if (reason === '공고에 해당 서류 이름이 없음' || reason === '인용문에 해당 서류 이름이 없음') {
    return '공고에서 서류 이름을 찾지 못함';
  }
  return reason;
}

function friendlySteps(steps, candidates) {
  const labels = {
    '공고 업로드': '공고 파일 올리기',
    '텍스트 추출': '공고 내용 읽기',
    '후보 제안': 'AI가 점검 항목 찾기',
    '담당자 선택': '저장할 항목 선택',
    '초안 저장': '임시 저장(승인 전)',
  };
  return steps.flatMap((step, index) => {
    if (step.name === '재시도' && steps[index - 1]?.name === '인용 검증') return [];
    if (step.name === '인용 검증') {
      const retry = steps[index + 1]?.name === '재시도' ? steps[index + 1] : null;
      const status = step.status === 'failed' || retry?.status === 'failed' ? 'failed'
        : step.status === 'done' && (!retry || ['done', 'skipped'].includes(retry.status)) ? 'done'
          : retry?.status === 'waiting' ? 'waiting' : step.status;
      const verified = candidates.filter((candidate) => candidate.validation_status === 'verified').length;
      const failed = candidates.filter((candidate) => candidate.validation_status === 'failed').length;
      return [{ name: '공고 문장에서 근거 확인', status,
        detail: status === 'done' ? `근거 확인 ${verified}건 · 제외 ${failed}건` : '' }];
    }
    return [{ name: labels[step.name] ?? step.name, status: step.status, detail: '' }];
  });
}

function statusMessage(status) {
  if (status === 'ai_unavailable') return 'AI를 사용할 수 없어 점검 항목을 찾지 못했어요.';
  if (status === 'no_text') return '글자를 읽을 수 없는 PDF예요.';
  return null;
}

function requestError(error) {
  const message = error instanceof Error ? error.message : String(error);
  if (message.startsWith('HTTP 404')) return '지금은 공고 임시 저장 기능을 사용할 수 없어요. 서버 설정을 확인해 주세요.';
  if (message.startsWith('HTTP 400')) return `공고 PDF를 처리하지 못했어요. ${message}`;
  return message;
}

export default function NoticeDraftUpload() {
  const [title, setTitle] = useState('');
  const [file, setFile] = useState(null);
  const [fileInputKey, setFileInputKey] = useState(0);
  const [draft, setDraft] = useState(null);
  const [selectedTypes, setSelectedTypes] = useState({});
  const [includedIds, setIncludedIds] = useState([]);
  const [saved, setSaved] = useState(null);
  const [reloaded, setReloaded] = useState(false);
  const [pending, setPending] = useState('');
  const [error, setError] = useState('');

  async function upload(event) {
    event.preventDefault();
    setError('');
    setDraft(null);
    setSaved(null);
    setReloaded(false);
    if (!file || !/\.pdf$/i.test(file.name) || (file.type && file.type !== 'application/pdf')) {
      setError('PDF 파일만 선택해 주세요.');
      return;
    }
    if (!title.trim()) {
      setError('공고 이름을 입력해 주세요.');
      return;
    }
    setPending('upload');
    try {
      const created = await uploadNoticeDraft(file, title.trim());
      const result = created.draft_id && !statusMessage(created.status)
        ? await getNoticeDraft(created.draft_id) : created;
      setDraft(result);
      setSelectedTypes(Object.fromEntries((result.candidates ?? [])
        .filter((candidate) => candidate.suggested_document_type)
        .map((candidate) => [candidate.candidate_id, candidate.suggested_document_type])));
      setIncludedIds([]);
    } catch (cause) {
      setError(requestError(cause));
    } finally {
      setPending('');
    }
  }

  async function save() {
    setError('');
    const selections = (draft.candidates ?? [])
      .filter((candidate) => candidate.validation_status === 'verified' && includedIds.includes(candidate.candidate_id) && selectedTypes[candidate.candidate_id])
      .map((candidate) => ({ candidate_id: candidate.candidate_id, document_type: selectedTypes[candidate.candidate_id] }));
    if (new Set(selections.map((selection) => selection.document_type)).size !== selections.length) {
      setError('같은 서류 종류는 하나만 선택할 수 있어요.');
      return;
    }
    setPending('save');
    try {
      const result = await saveNoticeDraft(draft.draft_id, selections);
      setSaved(result);
      const latest = await getNoticeDraft(draft.draft_id);
      setDraft(latest);
      setReloaded(true);
    } catch (cause) {
      setError(requestError(cause));
    } finally {
      setPending('');
    }
  }

  const candidates = draft?.candidates ?? [];
  const verifiedCandidates = candidates.filter((candidate) => candidate.validation_status === 'verified');
  const failedCandidates = candidates.filter((candidate) => candidate.validation_status === 'failed');
  const steps = saved?.steps ?? draft?.steps ?? [];
  const visibleSteps = friendlySteps(steps, candidates);
  const canSave = includedIds.length > 0 && includedIds.every((id) =>
    candidates.some((candidate) => candidate.candidate_id === id && candidate.validation_status === 'verified')
    && selectedTypes[id])
    && new Set(includedIds.map((id) => selectedTypes[id])).size === includedIds.length;
  const currentStep = saved || pending === 'save' ? 3 : !draft ? 0 : includedIds.length === 0 ? 1 : 2;
  const typeChosenByOther = (type, candidateId) => Boolean(type) && includedIds.some((id) =>
    id !== candidateId && selectedTypes[id] === type);
  const conflictingItem = (type, candidateId) => {
    const otherId = includedIds.find((id) => id !== candidateId && selectedTypes[id] === type);
    return otherId ? verifiedCandidates.findIndex((candidate) => candidate.candidate_id === otherId) + 1 : 0;
  };
  const saveDisabledReason = pending ? '처리 중이에요.' : saved ? '이미 임시 저장했어요.'
    : includedIds.length === 0 ? '항목을 1개 이상 선택하세요.'
      : !canSave ? '선택한 항목의 서류 종류를 선택하세요.' : null;

  function candidateCard(candidate, index) {
    const verified = candidate.validation_status === 'verified';
    const savedSelection = saved?.selections?.find((item) => item.candidate_id === candidate.candidate_id);
    const selected = savedSelection?.selected_type ?? selectedTypes[candidate.candidate_id] ?? '';
    const changedByHuman = saved
      ? savedSelection?.changed_by_human === true
      : candidate.changed_by_human === true || (selected && selected !== candidate.suggested_document_type);
    const injectionWarning = candidate.validation_reason === '지시문 형태의 문구(프롬프트 인젝션 의심)';
    const duplicateType = typeChosenByOther(selected, candidate.candidate_id);
    return <article className={`guidance-box guidance-box--${verified ? 'ai' : 'fallback'}${injectionWarning ? ' notice-draft-warning' : ''}`} key={candidate.candidate_id}>
      <h4><span className="ai-badge">AI</span> {index == null ? '제외된 항목' : `점검 항목 ${index + 1}`}{candidate.page != null && ` · 공고 ${candidate.page}쪽`}</h4>
      <p><strong>제출 서류:</strong> {selected ? documentTypeLabel(selected) : candidate.suggested_document_type ? documentTypeLabel(candidate.suggested_document_type) : '서류 종류 확인 필요'}</p>
      <p><strong>점검:</strong> {candidate.quote || '공고 문구 없음'}</p>
      <p><span className={`notice-draft-badge notice-draft-badge--${verified ? 'verified' : 'failed'}`}>
        {verified ? '공고 원문에서 이 문장을 찾았어요.' : '공고 원문에서 근거를 찾지 못했어요.'}
      </span>{!verified && candidate.validation_reason ? ` · ${validationReason(candidate.validation_reason)}` : ''}</p>
      {verified && <>
        <label className="notice-draft-choice">
          <input type="checkbox" checked={includedIds.includes(candidate.candidate_id)} onChange={(event) => {
            setIncludedIds((previous) => event.target.checked
              ? [...previous, candidate.candidate_id] : previous.filter((id) => id !== candidate.candidate_id));
            setSaved(null);
            setReloaded(false);
          }} disabled={Boolean(pending) || Boolean(saved) || duplicateType} /> 저장할 항목으로 선택
        </label>
        {duplicateType && <p className="hint">{documentTypeLabel(selected)}는 이미 점검 항목 {conflictingItem(selected, candidate.candidate_id)}을 선택했어요. 시연 범위에서는 서류 종류마다 점검 항목 1개만 저장해요.</p>}
        <label>서류 종류
          <select value={selected} onChange={(event) => {
            setSelectedTypes((previous) => ({ ...previous, [candidate.candidate_id]: event.target.value }));
            setSaved(null);
            setReloaded(false);
          }} disabled={Boolean(pending)}>
            <option value="">선택하세요</option>
            {documentTypes.map(([id, label]) => <option value={id} key={id} disabled={typeChosenByOther(id, candidate.candidate_id)}>{label}</option>)}
          </select>
        </label>
        {changedByHuman && <p className="hint">담당자가 수정함</p>}
      </>}
    </article>;
  }

  return (
    <section className="panel notice-draft-panel" aria-label="공고 임시 저장 작업">
      <p className="notice-draft-intro">합성(가짜) 공고만 올리세요. AI가 점검할 서류·조건 후보를 찾으면 담당자가 확인한 항목만 임시 저장해요.</p>
      <nav className="manager-steps" aria-label="공고 임시 저장 진행 단계">
        <ol>{managerSteps.map(([label], index) => {
          const state = saved || index < currentStep ? 'complete' : index === currentStep ? 'current' : 'upcoming';
          return <li className={`manager-steps__item manager-steps__item--${state}`} key={label} aria-current={state === 'current' ? 'step' : undefined}>
            {label}<small>{state === 'complete' ? '완료' : state === 'current' ? '현재' : '예정'}</small>
          </li>;
        })}</ol>
      </nav>
      {!saved && <p className="manager-steps__hint">{managerSteps[currentStep][1]}</p>}
      <form className="notice-draft-form" onSubmit={upload}>
        <label>공고 이름 *
          <input value={title} onChange={(event) => setTitle(event.target.value)} required disabled={Boolean(pending)} />
        </label>
        <label>공고 PDF *
          <input key={fileInputKey} type="file" accept=".pdf,application/pdf" onChange={(event) => setFile(event.target.files?.[0] ?? null)} required disabled={Boolean(pending)} />
        </label>
        <p className="hint">PDF 파일만, 10MB·20쪽 이하로 올려 주세요.</p>
        <button className="button" type="submit" disabled={Boolean(pending)}>{pending === 'upload' ? '업로드·AI 분석 중…' : '업로드·AI 분석'}</button>
      </form>

      {error && <p className="feedback feedback--error" role="alert">{error}</p>}
      {draft && statusMessage(draft.status) && <p role="status">{statusMessage(draft.status)}</p>}
      {noticeDraftMockEnabled && draft && <p className="hint">시연용 예시 화면이에요. 실제 공고나 AI 분석 결과가 아니에요.</p>}
      {candidates.length > 0 && (
        <div className="notice-draft-candidates">
          <h3>AI가 찾은 점검 항목 {verifiedCandidates.length}건</h3>
          {verifiedCandidates.map((candidate, index) => candidateCard(candidate, index))}
          {failedCandidates.length > 0 && <details className="notice-draft-excluded">
            <summary>제외된 항목(공고에서 근거를 찾지 못함) {failedCandidates.length}건</summary>
            {failedCandidates.map((candidate) => candidateCard(candidate, null))}
          </details>}
          <button className="button" type="button" onClick={save} disabled={!canSave || Boolean(pending) || Boolean(saved)}>
            {pending === 'save' ? '임시 저장 중…' : saved ? '임시 저장됨' : '임시 저장(승인 전)'}
          </button>
          {saveDisabledReason && <p className="hint">{saveDisabledReason}</p>}
          {!saved && <p className="hint">승인 전에는 신청자 점검에 쓰이지 않아요.</p>}
        </div>
      )}
      {saved && (
        <div className="status status--success" role="status">
          <p>임시 저장했어요. 승인 전에는 신청자 점검에 쓰이지 않아요.</p>
          <p>저장한 항목 {saved.selections?.length ?? 0}건{reloaded && ' · 저장된 내용을 다시 불러와 확인했어요.'}</p>
          {(saved.selections ?? []).map((selection) => <p key={selection.candidate_id}>
            저장된 서류: {documentTypeLabel(selection.selected_type)}{selection.changed_by_human === true && ' · 담당자가 수정함'}
          </p>)}
          <button className="button button--secondary" type="button" onClick={() => {
            setTitle(''); setFile(null); setDraft(null); setSelectedTypes({}); setIncludedIds([]);
            setSaved(null); setReloaded(false); setError(''); setFileInputKey((value) => value + 1);
          }}>다른 공고 올리기</button>
        </div>
      )}
      {steps.length > 0 && (
        <details className="explain-detail notice-draft-steps">
          <summary>진행 과정 {visibleSteps.length}단계 보기</summary>
          <ol>{visibleSteps.map((step, index) => <li key={`${step.name}-${index}`}>
            <strong>{step.name}</strong> · {stepStatusLabels[step.status] ?? '상태 확인 필요'}{step.detail && ` · ${step.detail}`}
          </li>)}</ol>
        </details>
      )}
    </section>
  );
}
