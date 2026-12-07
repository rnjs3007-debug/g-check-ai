import { useEffect, useRef, useState } from 'react';
import {
  confirmBusinessFields,
  confirmDocumentContent,
  getJob,
  reviewDocumentType,
  uploadDocument,
} from '../api/documents.js';
import { maskSensitiveText, maskSensitiveValue } from '../utils/mask.js';
import { documentTypes } from '../utils/documentTypes.js';

const businessFields = [
  ['name', '상호'],
  ['registration_number', '사업자등록번호'],
  ['address', '사업장 주소'],
  ['opened_on', '개업일'],
  ['business_type', '업태'],
  ['business_item', '종목'],
];
const fieldLabels = {
  ...Object.fromEntries(businessFields.map(([key, label]) => [key, label])),
  issued_on: '발급일',
  applicant_name: '성명',
  exam_name: '시험명',
  exam_date: '응시일',
  paid_amount: '결제금액',
  account_holder: '예금주',
};
const stateLabels = {
  queued: '대기 중',
  running: '처리 중',
  succeeded: '처리 완료',
  failed: '처리 실패',
};
const confirmationSourceLabels = {
  user_document_type_review: '서류 종류 확인',
  user_field_review: '추출 내용 확인',
};
const fieldSourceLabels = { extracted: '서류에서 읽음', user_corrected: '사용자 수정' };

function draftFromJob(job) {
  return Object.fromEntries(Object.entries(job.fields ?? {}).map(([key, value]) => [key, value ?? '']));
}

function evidenceText(evidence) {
  if (!evidence) return '원문 근거 없음';
  return `${evidence.file_name ?? '파일명 없음'} · ${evidence.page == null ? '쪽 미확인' : `${evidence.page}쪽`} · ${maskSensitiveText(evidence.quote) ?? '원문 없음'}`;
}

function FieldEditor({ fields, draft, onChange, disabled, sources = {} }) {
  const [showRegistrationNumber, setShowRegistrationNumber] = useState(false);
  return (
    <div className="field-grid document-fields">
      {Object.keys(fields).map((key) => {
        const source = draft[key] !== (fields[key] ?? '') ? 'user' : sources[key];
        return <label key={key}>
          <span>{fieldLabels[key] ?? key} {source === 'local_llm' ? <span className="ai-badge">AI</span>
            : source === 'label_parser' ? <span className="repair-plan-source__badge repair-plan-source__badge--rule">규칙</span> : null}</span>
          <span className="document-field-input"><input
            type={key === 'registration_number' && showRegistrationNumber ? 'text'
              : ['registration_number', 'account_number', 'bank_account_number', 'account_no'].includes(key) ? 'password' : 'text'}
            autoComplete="off"
            value={draft[key] ?? ''}
            onChange={(event) => onChange(key, event.target.value)}
            placeholder="직접 입력"
            disabled={disabled}
          />{key === 'registration_number' && <button className="button button--secondary" type="button"
            aria-label={showRegistrationNumber ? '사업자등록번호 가리기' : '사업자등록번호 보기'}
            aria-pressed={showRegistrationNumber} onClick={() => setShowRegistrationNumber((shown) => !shown)}>
            {showRegistrationNumber ? '가리기' : '보기'}
          </button>}</span>
          {source === 'local_llm' && <small className="hint">AI가 채웠어요. 저장 전에 직접 확인하세요.</small>}
          {!draft[key] && <small className="hint">찾지 못했어요. 아는 값이 있으면 입력하세요. 비워 둬도 돼요.</small>}
        </label>;
      })}
    </div>
  );
}

function uploadErrorMessage(error) {
  const status = Number(/HTTP\s+(\d{3})/.exec(error?.message ?? '')?.[1]);
  if (status === 415) return '지원하지 않는 파일 형식이에요. PDF, JPG, PNG만 올릴 수 있어요.';
  if (status === 413) return '파일이 너무 커요. 10MB 이하로 올려 주세요.';
  if (status === 400 || status === 422) return '입력한 내용을 확인해 주세요.';
  return '서버와 연결되지 않았어요. 잠시 뒤 다시 시도해 주세요.';
}

export default function DocumentManager({ onDocumentConfirmed, repairUploadRequest, onRepairDocumentConfirmed, applicantType = 'individual', noticeDocumentTypes, linkedDocuments }) {
  const fileInputRef = useRef(null);
  const [file, setFile] = useState(null);
  const [purpose, setPurpose] = useState('application');
  const [documentType, setDocumentType] = useState('exam_proof');
  const [upload, setUpload] = useState(null);
  const [job, setJob] = useState(null);
  const [draft, setDraft] = useState({});
  const [pending, setPending] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [activeRepairRequest, setActiveRepairRequest] = useState(null);

  function scrollAfterUpdate(targetId) {
    requestAnimationFrame(() => {
      const target = document.getElementById(targetId) ?? document.getElementById('stage-flow');
      target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }

  function clearResult() {
    onDocumentConfirmed?.(null);
    setUpload(null);
    setJob(null);
    setDraft({});
    setFeedback(null);
  }

  useEffect(() => {
    if (!upload && !repairUploadRequest) setDocumentType(applicantType === 'individual' ? 'exam_proof' : 'business_registration');
  }, [applicantType]);

  useEffect(() => {
    if (!repairUploadRequest) return;
    setActiveRepairRequest(repairUploadRequest);
    setPurpose('application');
    setDocumentType(repairUploadRequest.documentType);
    setFile(null);
    if (fileInputRef.current) fileInputRef.current.value = '';
    clearResult();
    requestAnimationFrame(() => {
      fileInputRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      fileInputRef.current?.focus();
    });
  }, [repairUploadRequest]);

  function acceptJob(result) {
    setJob(result);
    setDraft(draftFromJob(result));
  }

  async function submitUpload(event) {
    event.preventDefault();
    if (!file) return;
    clearResult();
    setPending('upload');
    try {
      const result = await uploadDocument(file, purpose, documentType);
      setUpload(result);
      const latest = await getJob(result.job_id);
      acceptJob(latest);
      if (latest.state === 'succeeded') {
        setFeedback(null);
        scrollAfterUpdate('stage-document-result');
      } else {
        setFeedback({ kind: 'success', message: '서류를 올렸어요. 처리가 끝나면 상태를 새로고침해 주세요.' });
      }
    } catch (error) {
      setFeedback({ kind: 'error', message: uploadErrorMessage(error) });
    } finally {
      setPending('');
    }
  }

  async function refreshJob() {
    if (!upload) return;
    setPending('refresh');
    setFeedback(null);
    try {
      const latest = await getJob(upload.job_id);
      acceptJob(latest);
      if (latest.state === 'succeeded' && job?.state !== 'succeeded') scrollAfterUpdate('stage-document-result');
    } catch (error) {
      setFeedback({ kind: 'error', message: uploadErrorMessage(error) });
    } finally {
      setPending('');
    }
  }

  function confirmationFields(kind) {
    const keys = kind === 'fields' ? businessFields.map(([key]) => key) : Object.keys(job.fields ?? {});
    return Object.fromEntries(keys.map((key) => [key, draft[key]?.trim() || null]));
  }

  function saveConfirmation(kind, currentJob) {
    if (kind === 'fields') return confirmBusinessFields(currentJob.document_id, confirmationFields(kind));
    if (kind === 'review') return reviewDocumentType(currentJob.document_id, currentJob.document_type);
    return confirmDocumentContent(currentJob.document_id, confirmationFields(kind));
  }

  async function confirmDocument() {
    if (!job || job.state !== 'succeeded') return;
    setPending('confirm');
    setFeedback(null);
    try {
      let currentJob = job;
      if (currentJob.document_type !== 'business_registration' && !currentJob.fields_confirmed
        && currentJob.confirmation_source !== 'user_document_type_review') {
        currentJob = await saveConfirmation('review', currentJob);
      }
      const result = currentJob.fields_confirmed ? currentJob
        : await saveConfirmation(currentJob.document_type === 'business_registration' ? 'fields' : 'content', currentJob);
      acceptJob(result);
      onDocumentConfirmed?.(result);
      if (activeRepairRequest) {
        onRepairDocumentConfirmed?.(result, activeRepairRequest);
        setActiveRepairRequest(null);
      }
      setFeedback({ kind: 'success', message: '저장됨. 신청에 서류를 연결합니다.' });
    } catch (error) {
      setFeedback({ kind: 'error', message: `서류 확인에 실패했어요: ${error.message} 다시 확인해 주세요.` });
    } finally {
      setPending('');
    }
  }

  const availableNoticeTypes = Array.isArray(noticeDocumentTypes)
    ? [...new Set(noticeDocumentTypes)].filter((type) => documentTypes.some(([key]) => key === type)
      && (applicantType !== 'individual' || ['exam_proof', 'residence_record'].includes(type))) : [];

  return (
    <section className="panel document-panel" id="stage-upload" aria-labelledby="document-title">
      <h2 id="document-title">제출 서류 올리기</h2>
      <p className="description">서류를 고르고 올린 뒤, 읽은 값이 맞는지 확인해 주세요.</p>
      {availableNoticeTypes.length > 0 && <div className="document-upload-list">
        <h3>이 공고에서 점검하는 서류</h3>
        {availableNoticeTypes.map((type) => {
          const linked = Array.isArray(linkedDocuments) && linkedDocuments.some((item) => item.active && item.document_type === type);
          const awaitingConfirmation = Boolean(upload && documentType === type && job?.state !== 'failed');
          return <div className="document-upload-list__row" key={type}>
            <span>{documentTypes.find(([key]) => key === type)?.[1]}</span>
            <span>{awaitingConfirmation ? '올림 · 확인 대기' : linked ? '연결됨' : '미제출'}</span>
            <button className="button button--secondary" type="button" disabled={Boolean(pending)} onClick={() => {
              setPurpose('application'); setDocumentType(type); setActiveRepairRequest(null); clearResult();
              fileInputRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
              fileInputRef.current?.focus();
            }}>{linked ? '다시 올리기' : '올리기'}</button>
          </div>;
        })}
      </div>}

      <form className="document-form" onSubmit={submitUpload}>
        {applicantType !== 'individual' && <label>어떤 정보를 확인하나요?
          <select value={purpose} onChange={(event) => {
            const next = event.target.value;
            setActiveRepairRequest(null);
            setPurpose(next);
            setDocumentType(next === 'profile' ? 'business_registration' : 'exam_proof');
            clearResult();
          }} disabled={Boolean(pending)}>
            <option value="profile">프로필 정보 추출</option>
            <option value="application">신청 증빙</option>
          </select>
        </label>}
        <label>서류 종류
          <select value={documentType} onChange={(event) => { setActiveRepairRequest(null); setDocumentType(event.target.value); clearResult(); }} disabled={Boolean(pending)}>
            {documentTypes.filter(([key]) => applicantType === 'individual'
              ? purpose === 'application' && ['exam_proof', 'residence_record'].includes(key)
              : purpose === 'application' || key === 'business_registration').map(([key, label]) => (
              <option key={key} value={key}>{label}</option>
            ))}
          </select>
        </label>
        <label>파일 <span className="optional">PDF/JPG/PNG · 10MB 이하</span>
          <input ref={fileInputRef} type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" required
            onChange={(event) => { setFile(event.target.files?.[0] ?? null); clearResult(); }} disabled={Boolean(pending)} />
        </label>
        <button className="button" type="submit" disabled={!file || Boolean(pending)}>{pending === 'upload' ? '업로드 중…' : '서류 업로드'}</button>
      </form>

      {feedback && <p className={`feedback feedback--${feedback.kind}`} role="status" aria-live="polite">{feedback.message}</p>}

      {upload && job?.state !== 'succeeded' && (
        <div className="document-result" aria-live="polite">
          {job?.state !== 'succeeded' && <h3>서류 접수됨</h3>}
          {import.meta.env.VITE_SHOW_DEBUG === 'true' && <details className="explain-detail"><summary>업로드 기록</summary>
            <p>document_id: <code>{upload.document_id}</code></p>
            <p>job_id: <code>{upload.job_id}</code></p>
            <p>초기 상태: {stateLabels[upload.state] ?? upload.state}</p>
          </details>}
          {job?.state !== 'succeeded' && <button className="button button--secondary" type="button" onClick={refreshJob} disabled={Boolean(pending)}>
            {pending === 'refresh' ? '조회 중…' : '상태 새로고침'}
          </button>}
        </div>
      )}

      {job && (
        <div className="document-result" id="stage-document-result" aria-live="polite">
          <h3>{job.state === 'succeeded' ? '서류를 읽었어요' : job.state === 'failed' ? '서류를 읽지 못했어요' : '서류를 읽고 있어요'}</h3>
          {import.meta.env.VITE_SHOW_DEBUG === 'true' && <details className="explain-detail"><summary>처리 기록</summary>
            <p>처리 상태: {stateLabels[job.state] ?? job.state}</p>
            {job.updated_at && <p>갱신 시각: {job.updated_at}</p>}
            {job.state === 'succeeded' && <><p>읽은 쪽: {job.pages_read} · 사용자 확인: {job.requires_confirmation ? '필요' : '기록됨'}</p>
              <p>내용 확인: {job.fields_confirmed ? '완료' : '미완료'} · 확인 출처: {confirmationSourceLabels[job.confirmation_source] ?? '없음'}</p></>}
          </details>}
          {(job.state === 'queued' || job.state === 'running') && <p>처리 중이에요. 잠시 후 상태 새로고침을 눌러 주세요.</p>}
          {job.state === 'failed' && (
            <div className="status status--error" role="alert">
              <p>오류 코드: <code>{job.error?.code ?? '정보 없음'}</code></p>
              <p>서버 메시지: {job.error?.message ?? '서류 처리에 실패했어요.'}</p>
              <p>다음 행동: {job.error?.next_action ?? '서버 응답을 확인해 주세요.'}</p>
            </div>
          )}
          {job.state === 'succeeded' && (
            <>
              {!job.fields_confirmed && <p className="hint">아직 이 신청에 연결되지 않았어요. 읽은 값을 확인한 뒤 [맞아요, 저장]을 눌러 주세요.</p>}
              {import.meta.env.VITE_SHOW_DEBUG === 'true' && <dl className="extraction-list">
                {Object.entries(job.fields ?? {}).map(([key, value]) => (
                  <div key={key}>
                    <dt>{fieldLabels[key] ?? key}</dt>
                    <dd>{maskSensitiveValue(key, value) ?? '미추출 · 확인 필요'}</dd>
                    <dd><details className="explain-detail"><summary>자세히 보기(고급)</summary>
                      <p className="hint">{evidenceText(job.evidence?.[key])}</p>
                      {job.field_issues?.[key] && <p className="hint">추출 문제: {job.field_issues[key]}</p>}
                      {job.field_sources?.[key] && <p className="hint">값 출처: {fieldSourceLabels[job.field_sources[key]] ?? job.field_sources[key]}</p>}
                    </details></dd>
                  </div>
                ))}
              </dl>}

              {job.extracted_fields && <p className="hint">값을 고치면 원문 근거가 표시되지 않아요.</p>}
              <div className="confirmation repair-confirmation">
                <h3>읽은 값 확인</h3>
                <p className="hint">종류: {documentTypes.find(([id]) => id === job.document_type)?.[1] ?? job.document_type}</p>
                {!job.fields_confirmed ? <>
                  <FieldEditor fields={job.fields ?? {}} draft={draft} sources={job.extraction_sources}
                    onChange={(key, value) => setDraft((old) => ({ ...old, [key]: value }))} disabled={Boolean(pending)} />
                  <button className="button" type="button" onClick={confirmDocument} disabled={Boolean(pending)}>
                    {pending === 'confirm' ? '저장 중…' : '맞아요, 저장'}
                  </button>
                </> : <p className="feedback feedback--success">저장됨</p>}
              </div>
            </>
          )}
        </div>
      )}
    </section>
  );
}
