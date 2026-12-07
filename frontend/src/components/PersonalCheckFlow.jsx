import { useEffect, useRef, useState } from 'react';
import {
  attachApplicationDocument,
  confirmApplicationFacts,
  createApplication,
  getApplication,
  getCheck,
  getRecommendations,
  runApplicationCheck,
} from '../api/applications.js';
import { getRepairPlan } from '../api/repairPlan.js';
import CheckResults from './CheckResults.jsx';
import CopyId from './CopyId.jsx';
import RepairPlan from './RepairPlan.jsx';
import AskAssistant from './AskAssistant.jsx';
import { aiRepairPlanMock, ruleRepairPlanMock } from '../mocks/repairPlanMock.js';
import { getExplainViewModel } from '../utils/explainAdapter.js';
import { documentTypes } from '../utils/documentTypes.js';

const documentTypeLabels = Object.fromEntries(documentTypes);
const noticeDocumentTypeLabels = {
  admin_consent: '행정정보 공동이용 사전동의서',
  building_ledger: '건축물대장',
  business_application_form: '사업신청서',
  business_plan: '사업계획서',
  local_tax_clearance: '지방세 완납증명서',
  national_tax_clearance: '국세 완납증명서',
  privacy_consent: '개인정보 수집·이용 동의서',
  quotation: '견적서',
};
const documentTypeLabel = (value) => documentTypeLabels[value] ?? noticeDocumentTypeLabels[value] ?? value;
const repairPlanEnabled = import.meta.env.VITE_ENABLE_REPAIR_PLAN === 'true';
const useMockRepairPlan = import.meta.env.VITE_USE_MOCK_REPAIR_PLAN === 'true';

export default function PersonalCheckFlow({ profile, confirmedDocument, onProgressChange, onCandidatesChange, onEvidenceChange, onRepairDocumentRequest, onGoToApplication, onGoToUpload, repairConfirmation, onRepairResult, documentPanel, stepViewStage }) {
  const handledRepairSequence = useRef(null);
  const lastConfirmedDocumentId = useRef(confirmedDocument?.document_id);
  const [mode, setMode] = useState('demo');
  const [recommendations, setRecommendations] = useState(null);
  const [noticeId, setNoticeId] = useState('');
  const [application, setApplication] = useState(null);
  const [applicationLookupId, setApplicationLookupId] = useState('');
  const [applicantName, setApplicantName] = useState('');
  const [applicationDate, setApplicationDate] = useState('');
  const [check, setCheck] = useState(null);
  const [previousChecks, setPreviousChecks] = useState([]);
  const [checkStale, setCheckStale] = useState(false);
  const [replacement, setReplacement] = useState(null);
  const [pending, setPending] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [repairScenario, setRepairScenario] = useState('ai');
  const [repairPlanState, setRepairPlanState] = useState(null);
  const [mockResolvedItemIds, setMockResolvedItemIds] = useState([]);
  const [autoRepairStatus, setAutoRepairStatus] = useState('');
  const [autoRepairError, setAutoRepairError] = useState('');
  const [autoRepairRetry, setAutoRepairRetry] = useState(null);
  const [assistantOpen, setAssistantOpen] = useState(false);

  async function act(label, operation) {
    setPending(label);
    setFeedback(null);
    try {
      await operation();
    } catch (error) {
      setFeedback({ kind: 'error', message: `${label} 실패: ${error.message}` });
    } finally {
      setPending('');
    }
  }

  function changeMode(next) {
    sessionStorage.removeItem('gcheck_application');
    setMode(next);
    setRecommendations(null);
    setNoticeId('');
    setApplication(null);
    setCheck(null);
    setPreviousChecks([]);
    setReplacement(null);
    setCheckStale(false);
    setFeedback(null);
    setMockResolvedItemIds([]);
    setAutoRepairStatus('');
    setAutoRepairError('');
  }

  const selectedNotice = recommendations?.items?.find((item) => item.notice_id === noticeId);
  const canCreateApplication = profile?.confirmed && recommendations?.mode === mode
    && selectedNotice?.demo_only === (mode === 'demo') && selectedNotice?.check_supported === true;
  const attachable = confirmedDocument?.purpose === 'application'
    && confirmedDocument?.state === 'succeeded'
    && confirmedDocument?.fields_confirmed === true;
  const hasApplicationDocument = (application?.documents ?? []).some((item) => item.active);
  const progressStages = [
    { label: '프로필', complete: profile?.confirmed === true },
    { label: '공고 선택', complete: Boolean(selectedNotice || application?.application_id) },
    { label: '신청 정보', complete: Boolean(application?.facts?.confirmed) },
    { label: '서류 업로드', complete: hasApplicationDocument },
    { label: '검수', complete: Boolean(check) },
    { label: '재검수', complete: Boolean(check?.previous_check_id) && !checkStale },
  ];
  const recheckOptional = check?.overall_status === 'ok' && !check?.previous_check_id && !checkStale;
  const currentProgressIndex = progressStages.findIndex((stage, index) => !stage.complete && !(index === 5 && recheckOptional));
  const applicationId = application?.application_id;
  const checkId = check?.check_id;

  useEffect(() => {
    const profileId = profile?.profile_id;
    if (!profileId) return;
    let saved;
    try {
      saved = JSON.parse(sessionStorage.getItem('gcheck_application') || 'null');
    } catch {
      sessionStorage.removeItem('gcheck_application');
      return;
    }
    if (saved?.profile_id !== profileId || typeof saved.application_id !== 'string') return;
    let active = true;
    const savedMode = saved.mode === 'current' ? 'current' : 'demo';
    setMode(savedMode);
    getRecommendations(profileId, savedMode).then((result) => {
      if (active) setRecommendations(result);
    }).catch(() => {});
    getApplication(saved.application_id).then(async (result) => {
      if (!active || result.profile_id !== profileId) return;
      setApplication(result);
      setApplicationLookupId(result.application_id);
      setNoticeId(result.notice_id);
      setCheckStale(saved.check_stale === true);
      if (result.latest_check_id) {
        const latest = await getCheck(result.latest_check_id);
        if (active) setCheck(latest);
      }
    }).catch(() => {
      if (active) sessionStorage.removeItem('gcheck_application');
    });
    return () => { active = false; };
  }, [profile?.profile_id]);

  useEffect(() => {
    if (!profile?.profile_id || !applicationId) return;
    sessionStorage.setItem('gcheck_application', JSON.stringify({
      profile_id: profile.profile_id, application_id: applicationId, mode, check_stale: checkStale,
    }));
  }, [profile?.profile_id, applicationId, mode, checkStale]);

  useEffect(() => {
    const documentId = confirmedDocument?.document_id;
    if (!documentId || documentId === lastConfirmedDocumentId.current) return;
    lastConfirmedDocumentId.current = documentId;
    if (!applicationId || !attachable || repairConfirmation?.documentResult?.document_id === documentId) return;
    let active = true;
    setPending('서류 연결');
    attachApplicationDocument(applicationId, documentId).then((updated) => {
      if (!active) return;
      setApplication(updated);
      setReplacement({ after: documentId, documentType: confirmedDocument.document_type });
      if (check) setCheckStale(true);
      setFeedback({ kind: 'success', message: '서류가 신청에 연결됐어요. [재검수 실행]을 눌러 점검해 주세요.' });
    }).catch((error) => {
      if (active) setFeedback({ kind: 'error', message: `서류를 연결하지 못했어요: ${error.message}` });
    }).finally(() => { if (active) setPending(''); });
    return () => { active = false; };
  }, [confirmedDocument?.document_id, applicationId]);

  useEffect(() => {
    if (!repairPlanEnabled || useMockRepairPlan || !applicationId || !checkId || checkStale) return;

    let active = true;
    setRepairPlanState({ applicationId, checkId, status: 'loading', plan: null });
    getRepairPlan(applicationId).then((plan) => {
      if (active) setRepairPlanState({ applicationId, checkId, status: 'ready', plan });
    }).catch(() => {
      if (active) setRepairPlanState({ applicationId, checkId, status: 'failed', plan: null });
    });

    return () => { active = false; };
  }, [applicationId, checkId, checkStale]);

  async function attachRepairDocument(documentResult, request) {
    if (!applicationId || request.applicationId !== applicationId) return;
    setAutoRepairError('');
    setAutoRepairRetry(null);
    setAutoRepairStatus('새 서류를 신청에 연결하고 있어요…');
    setPending('서류 연결');
    try {
      const prior = (application.documents ?? []).find((item) => item.active && item.document_type === documentResult.document_type);
      const updated = await attachApplicationDocument(applicationId, documentResult.document_id);
      setApplication(updated);
      setReplacement({ before: prior?.document_id ?? null, after: documentResult.document_id, documentType: documentResult.document_type });
      if (check) setCheckStale(true);
      setAutoRepairStatus('새 서류를 연결했어요. [재검수 실행]을 눌러 결과를 확인하세요.');
      onRepairResult?.();
    } catch (error) {
      setAutoRepairStatus('');
      setAutoRepairError(`서류 연결에 실패했어요: ${error.message} 다시 시도해 주세요.`);
      setAutoRepairRetry({ documentResult, request });
    } finally {
      setPending('');
    }
  }

  useEffect(() => {
    const request = repairConfirmation?.request;
    if (!request || handledRepairSequence.current === request.sequence || request.applicationId !== applicationId) return;
    handledRepairSequence.current = request.sequence;
    attachRepairDocument(repairConfirmation.documentResult, request);
  }, [repairConfirmation?.request?.sequence, applicationId]);

  useEffect(() => {
    onProgressChange?.(progressStages, currentProgressIndex, recheckOptional);
  }, [onProgressChange, profile?.confirmed, selectedNotice?.notice_id, application?.application_id, hasApplicationDocument, check?.check_id, check?.previous_check_id, checkStale, recheckOptional]);

  useEffect(() => {
    onCandidatesChange?.(recommendations?.items ?? []);
  }, [onCandidatesChange, recommendations]);

  useEffect(() => {
    onEvidenceChange?.(check ? getExplainViewModel(check).evidence : null);
  }, [onEvidenceChange, check]);

  return (
    <>
    <section className="panel flow-panel" id="stage-flow" aria-labelledby="flow-title">
      <h2 id="flow-title">공고 선택 · 제출서류 점검</h2>
      <p className="description">공고를 고르고 서류를 올린 뒤, 제출 전에 점검해 보세요.</p>
      {!profile && <p>위에서 프로필을 생성하거나 ID로 조회하세요.</p>}
      {profile && <p>신청 유형: {profile.applicant_type === 'individual' ? '개인' : '사업자'}</p>}

      {profile && (
        <>
          <div className="flow-block" id="stage-recommendation">
            <h3>공고 선택</h3>
            <label>공고 범위
              <select value={mode} onChange={(event) => changeMode(event.target.value)} disabled={Boolean(pending)}>
                <option value="demo">시연용 보기</option>
                <option value="current">현재 접수 중 보기</option>
              </select>
            </label>
            <button className="button button--secondary" type="button" disabled={Boolean(pending)} onClick={() => act('공고 조회', async () => {
              const result = await getRecommendations(profile.profile_id, mode);
              setRecommendations(result);
              setNoticeId('');
              setApplication(null);
              setCheck(null);
              setPreviousChecks([]);
              setReplacement(null);
              setCheckStale(false);
              setMockResolvedItemIds([]);
              setAutoRepairStatus('');
              setAutoRepairError('');
            })}>목록 불러오기</button>
            {recommendations && (
              <div>
                {recommendations.items.length === 0 && <>
                  <p>{recommendations.mode === 'current' ? '현재 접수 중인 공고가 없습니다.' : '입력한 신청 유형·지역에 맞는 시연용 합성 공고가 없습니다. 프로필을 확인해 주세요.'}</p>
                  {recommendations.mode === 'current' && <button className="button button--secondary" type="button" onClick={() => changeMode('demo')}>시연용 합성 공고로 보기</button>}
                </>}
                {recommendations.items.length > 0 && <p>점검할 공고를 아래에서 선택하세요.</p>}
                {recommendations.items.map((item) => (
                  <label className="notice-choice" key={item.notice_id}>
                    <input type="radio" name="selected-notice" value={item.notice_id} checked={noticeId === item.notice_id}
                      onChange={() => { sessionStorage.removeItem('gcheck_application'); setNoticeId(item.notice_id); setApplication(null); setCheck(null); setPreviousChecks([]); setReplacement(null); setCheckStale(false); setMockResolvedItemIds([]); setAutoRepairStatus(''); setAutoRepairError(''); }} disabled={Boolean(pending)} />
                    <span><strong>{item.title}</strong>
                      {item.applicant_type && <small>대상: {item.applicant_type === 'individual' ? '개인' : item.applicant_type === 'business' ? '사업자' : item.applicant_type}</small>}
                      {item.demo_only === true && <small>구분: 시연용 합성 공고</small>}
                      <small>접수 기간: {item.opens_on || item.closes_on || item.deadline ? `${item.opens_on || '시작일 미확인'} ~ ${item.closes_on || item.deadline || '종료일 미확인'}` : '공고에 명시 없음'}</small>
                      {(item.region?.province || item.region?.city) && <small>지역: {[item.region.province, item.region.city].filter(Boolean).join(' ')}</small>}
                      {Array.isArray(item.rule_document_types) && item.rule_document_types.some((type) => documentTypeLabels[type] || noticeDocumentTypeLabels[type])
                        && <small>점검하는 서류: {item.rule_document_types.filter((type) => documentTypeLabels[type] || noticeDocumentTypeLabels[type]).map(documentTypeLabel).join(', ')}</small>}
                    </span>
                  </label>
                ))}
                {selectedNotice && <><p>선택한 공고: {selectedNotice.title}</p>
                  {onGoToApplication && <button className="button" type="button" onClick={onGoToApplication}>신청 정보 입력으로 이동</button>}</>}
              </div>
            )}
          </div>

          <div className="flow-block" id="stage-application">
            <h3>신청 정보 입력</h3>
            <p>선택한 공고에 제출할 신청을 만들어요. 시연에서는 가상 정보만 입력해 주세요.</p>
            {!profile.confirmed && <p>프로필 정보를 먼저 확인해 주세요.</p>}
            {!application?.facts?.confirmed && <>
              <p className="hint">서류의 이름·발급월이 신청 정보와 맞는지 확인할 때 사용해요.</p>
              <label>신청서에 적을 이름 <input value={applicantName} onChange={(event) => setApplicantName(event.target.value)} disabled={Boolean(pending)} /></label>
              <label>신청일 (시연용 기준일) <input type="date" value={applicationDate} onChange={(event) => setApplicationDate(event.target.value)} disabled={Boolean(pending)} /></label>
              <p className="hint">이 날짜는 날짜 조건 점검에 쓰여요.</p>
            </>}
            {!application && <button className="button" type="button" disabled={!canCreateApplication || !applicantName.trim() || !applicationDate || Boolean(pending)} onClick={() => act('신청', async () => {
              const created = await createApplication(profile.profile_id, noticeId);
              setApplication(created);
              setApplicationLookupId(created.application_id);
              const result = await confirmApplicationFacts(created.application_id, applicantName.trim(), applicationDate);
              setApplication(result);
              setCheck(null);
              setPreviousChecks([]);
              setReplacement(null);
              setCheckStale(false);
              setMockResolvedItemIds([]);
              setAutoRepairStatus('');
              setAutoRepairError('');
            })}>신청 만들기</button>}
            {application && !application.facts?.confirmed && <button className="button" type="button" disabled={!applicantName.trim() || !applicationDate || Boolean(pending)} onClick={() => act('신청 정보 저장', async () => {
              setApplication(await confirmApplicationFacts(application.application_id, applicantName.trim(), applicationDate));
            })}>신청 정보 저장</button>}
            {application?.facts?.confirmed && <><p className="feedback feedback--success">신청 정보 저장됨</p>
              {onGoToUpload && <button className="button" type="button" onClick={onGoToUpload}>제출 서류 올리기로 이동</button>}</>}
            {import.meta.env.VITE_SHOW_DEBUG === 'true' && <details className="explain-detail"><summary>기존 신청 조회</summary>
            <label>기존 신청 ID
              <input value={applicationLookupId} onChange={(event) => setApplicationLookupId(event.target.value)} disabled={Boolean(pending)} />
            </label>
            <button className="button button--secondary" type="button" disabled={!applicationLookupId.trim() || Boolean(pending)} onClick={() => act('기존 신청 조회', async () => {
              const result = await getApplication(applicationLookupId.trim());
              if (result.profile_id !== profile.profile_id || result.demo_only !== (mode === 'demo')) {
                throw new Error('현재 프로필과 조회 모드에 맞는 신청만 조회할 수 있습니다.');
              }
              const latest = result.latest_check_id ? await getCheck(result.latest_check_id) : null;
              setApplication(result);
              setApplicantName(result.facts?.applicant_name ?? '');
              setApplicationDate(result.facts?.application_date ?? '');
              setCheck(latest);
              setPreviousChecks([]);
              setReplacement(null);
              setCheckStale(false);
              setMockResolvedItemIds([]);
              setAutoRepairStatus('');
              setAutoRepairError('');
            })}>기존 신청 조회</button></details>}
            {application && (
              <>
                 <p>{application.demo_only ? '시연용 합성 공고' : '현재 공고'} · 연결된 서류: {(application.documents ?? []).filter((item) => item.active).map((item) => documentTypeLabel(item.document_type)).join(', ') || '없음'}</p>
                {import.meta.env.VITE_SHOW_DEBUG === 'true' && <details className="explain-detail"><summary>신청 기록</summary>
                  <p><CopyId label="신청 ID" value={application.application_id} /></p>
                  <p>연결 서류 상세: {(application.documents ?? []).filter((item) => item.active).map((item) => `${documentTypeLabel(item.document_type)} (${item.document_id}, 교체 차수 ${item.revision})`).join(', ') || '없음'}</p>
                </details>}
                {import.meta.env.VITE_SHOW_DEBUG === 'true' && <button className="button button--secondary" type="button" disabled={Boolean(pending)} onClick={() => act('신청 조회', async () => {
                  setApplication(await getApplication(application.application_id));
                })}>신청 다시 조회</button>}
              </>
            )}
          </div>

        </>
      )}
    </section>
    {typeof documentPanel === 'function' ? documentPanel({ selectedNotice, application }) : documentPanel}
    {application && (
      <section className="panel flow-panel" id="stage-review-flow" aria-label="신청 서류 연결 및 검수">
              <div className="flow-block" id="stage-connect">
                <h3>연결된 서류</h3>
                 <p>읽은 값을 확인하고 [맞아요, 저장]을 누르면 이 신청에 연결돼요.</p>
                 <p>최근 확인한 서류: {attachable ? documentTypeLabel(confirmedDocument.document_type) : '없음'}</p>
                {attachable && !(application.documents ?? []).some((item) => item.active && item.document_id === confirmedDocument.document_id) && <button className="button button--secondary" type="button" disabled={Boolean(pending)} onClick={() => act('서류 연결', async () => {
                  const prior = (application.documents ?? []).find((item) => item.active && item.document_type === confirmedDocument.document_type);
                  const updated = await attachApplicationDocument(application.application_id, confirmedDocument.document_id);
                  setApplication(updated);
                  setReplacement({ before: prior?.document_id ?? null, after: confirmedDocument.document_id, documentType: confirmedDocument.document_type });
                  if (check) setCheckStale(true);
                  requestAnimationFrame(() => document.getElementById('stage-check')?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
                })}>서류 연결 다시 시도</button>}
                {replacement && <><p>연결됨: {documentTypeLabel(replacement.documentType)}</p>
                  {import.meta.env.VITE_SHOW_DEBUG === 'true' && <details className="explain-detail"><summary>연결 서류 기록</summary><p>연결 서류 ID: <code>{replacement.after}</code></p></details>}</>}
              </div>

              <div className="flow-block" id="stage-check">
                {!check && <h3>{stepViewStage === 5 ? '재검수·결과 확인' : '검수 결과'}</h3>}
                {autoRepairStatus && <p className={pending === '서류 연결' ? 'repair-plan-loading' : 'feedback feedback--success'} role="status">
                  {pending === '서류 연결' && <span className="repair-plan-spinner" aria-hidden="true" />}{autoRepairStatus}</p>}
                {autoRepairError && <p className="feedback feedback--error" role="alert">{autoRepairError} <button className="button button--secondary" type="button" disabled={Boolean(pending)}
                  onClick={() => autoRepairRetry && attachRepairDocument(autoRepairRetry.documentResult, autoRepairRetry.request)}>다시 시도</button></p>}
                {!(application.documents ?? []).some((item) => item.active) && (
                  <p className="hint">서류를 연결해야 검수에 반영됩니다</p>
                )}
                 <div className="recheck-action"><button className="button" id="stage-recheck" type="button" disabled={!profile.confirmed || Boolean(pending)} onClick={() => act('검수', async () => {
                  const result = await runApplicationCheck(application.application_id);
                  if (check) setPreviousChecks((items) => [check, ...items]);
                  setCheck(result);
                  setCheckStale(false);
                  setApplication(await getApplication(application.application_id));
                  setMockResolvedItemIds([]);
                  setAutoRepairStatus('');
                  setAutoRepairError('');
                 })}>{check ? '재검수 실행' : '검수 실행'}</button>{check && <span className="hint">서류를 바꾼 뒤 누르면 다시 점검해요.</span>}</div>
                {pending === '검수' && <p role="status" aria-live="polite">규칙 판정과 근거 설명을 확인 중이에요. 로컬 AI 설명은 최대 90초 걸릴 수 있어요.</p>}
                {check && import.meta.env.VITE_SHOW_DEBUG === 'true' && <details className="explain-detail"><summary>검수 기록</summary>
                  <button className="button button--secondary" type="button" disabled={Boolean(pending)} onClick={() => act('결과 조회', async () => {
                    setCheck(await getCheck(check.check_id));
                  })}>검수 결과 다시 조회</button>
                </details>}
                {previousChecks.length > 0 && <details className="explain-detail"><summary>지난 검수 기록 ({previousChecks.length}건)</summary>
                  {previousChecks.map((previousCheck) => <div key={previousCheck.check_id}><CheckResults check={previousCheck} showExplainPreview={false} /></div>)}
                </details>}
                 {checkStale && <p className="feedback feedback--error">서류 연결이 바뀌었어요. 아래 결과는 이전 검수예요. 재검수를 실행하세요.</p>}
                 <CheckResults check={check} onGoToUpload={onGoToUpload}
                   showPriority={!repairPlanEnabled || (!useMockRepairPlan && repairPlanState?.status !== 'ready')} />
                {repairPlanEnabled && check && !checkStale && useMockRepairPlan && (
                  <>
                    <label className="repair-plan-mock-control">보완 계획 목업 상태
                      <select value={repairScenario} onChange={(event) => setRepairScenario(event.target.value)}>
                        <option value="ai">AI 성공</option>
                        <option value="fallback">Fallback</option>
                        <option value="resolved">모두 해결됨</option>
                      </select>
                    </label>
                    <RepairPlan plan={repairScenario === 'fallback' ? ruleRepairPlanMock : aiRepairPlanMock} noticeId={application.notice_id} resolved={repairScenario === 'resolved'}
                       resolvedItemIds={mockResolvedItemIds} onReplaceDocument={(type, itemId) => onRepairDocumentRequest?.(type, itemId, applicationId)}
                       />
                  </>
                )}
                {repairPlanEnabled && check && !checkStale && !useMockRepairPlan
                  && repairPlanState?.applicationId === applicationId && repairPlanState?.checkId === checkId && (
                    repairPlanState.status === 'loading'
                       ? <p role="status">보완 계획을 작성하고 있어요…</p>
                      : repairPlanState.status === 'ready' && repairPlanState.plan
                         ? <><RepairPlan plan={repairPlanState.plan} noticeId={application.notice_id} isMock={false}
                             onReplaceDocument={(type, itemId) => onRepairDocumentRequest?.(type, itemId, applicationId)}
                             /></>
                         : repairPlanState.status === 'failed' ? <p className="hint">보완 계획을 불러오지 못했어요. 위 규칙 우선순위를 확인해 주세요.</p> : null
                  )}
              </div>
      </section>
    )}
      {feedback && <p className={`feedback feedback--${feedback.kind}`} role="status" aria-live="polite">{feedback.message}</p>}
      <aside className="applicant-assistant-widget" aria-label="안내 도우미">
         {!assistantOpen && <button className="button applicant-assistant-widget__toggle" type="button" aria-expanded={false} onClick={() => setAssistantOpen(true)}>AI에게 물어보기</button>}
         {assistantOpen && <div className="applicant-assistant-widget__panel">
           <div className="applicant-assistant-widget__heading"><strong>AI에게 물어보기</strong><button className="button button--secondary" type="button" onClick={() => setAssistantOpen(false)} aria-label="AI 질문 닫기">닫기</button></div>
           <strong className="helper-label">안내</strong>
          <p>{!profile ? '프로필을 먼저 만들어 주세요.' : !selectedNotice && !application ? '점검할 공고를 선택해 주세요.'
            : !application ? '신청 정보와 제출 예정일을 입력해 주세요.'
              : checkStale ? '서류를 바꿔 올렸다면 [재검수 실행]을 눌러 주세요.'
                : !check ? '서류를 올린 뒤 [검수 실행]을 눌러 주세요.'
                  : (check.items ?? []).some((item) => item.status !== 'ok' && item.resolved !== true)
                    ? '보완할 항목을 확인하고 서류를 교체해 주세요.'
                    : '보완할 항목이 없어요. 접수 기간과 제출 방법은 공고문에서 직접 확인하세요.'}</p>
          {application && check && !checkStale && <AskAssistant key={`${applicationId}-${checkId}`} applicationId={applicationId}
            hasUnresolvedItems={(check.items ?? []).some((item) => item.status !== 'ok' && item.resolved !== true)}
            plan={useMockRepairPlan ? (repairScenario === 'fallback' ? ruleRepairPlanMock : aiRepairPlanMock) : repairPlanState?.plan} />}
        </div>}
      </aside>
    </>
  );
}
