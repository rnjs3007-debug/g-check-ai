import { useCallback, useState } from 'react';
import HealthStatus from './components/HealthStatus.jsx';
import ProfileManager from './components/ProfileManager.jsx';
import DocumentManager from './components/DocumentManager.jsx';
import PersonalCheckFlow from './components/PersonalCheckFlow.jsx';
import Notifications from './components/Notifications.jsx';
import AdminNotices from './components/AdminNotices.jsx';
import NoticeDraftUpload from './components/NoticeDraftUpload.jsx';
import SavedNotices from './components/SavedNotices.jsx';
import AiStatus from './components/AiStatus.jsx';
import { EvidenceDetails } from './components/ExplainPreview.jsx';

const stageLabels = ['프로필', '공고 선택', '신청 정보', '서류 올리기', '검수', '재검수'];
const stageTargets = [
  ['stage-profile'],
  ['stage-recommendation', 'stage-flow'],
  ['stage-application', 'stage-flow'],
  ['stage-upload'],
  ['stage-check', 'stage-flow'],
  ['stage-recheck', 'stage-check', 'stage-flow'],
];
const noticeDraftEnabled = import.meta.env.VITE_ENABLE_NOTICE_DRAFT === 'true';
const stepViewEnabled = import.meta.env.VITE_STEP_VIEW !== 'false';

export default function App() {
  const [activeView, setActiveView] = useState('applicant');
  const [selectedStage, setSelectedStage] = useState(null);
  const [profile, setProfile] = useState(null);
  const [confirmedDocument, setConfirmedDocument] = useState(null);
  const [repairUploadRequest, setRepairUploadRequest] = useState(null);
  const [repairConfirmation, setRepairConfirmation] = useState(null);
  const [candidates, setCandidates] = useState([]);
  const [evidence, setEvidence] = useState(null);
  const [progress, setProgress] = useState({ stages: stageLabels.map((label) => ({ label, complete: false })), currentIndex: 0, recheckOptional: false });
  const updateProgress = useCallback((stages, currentIndex, recheckOptional) => {
    setProgress({ stages, currentIndex, recheckOptional });
  }, []);

  const currentStage = selectedStage ?? (progress.currentIndex >= 0 ? progress.currentIndex : progress.recheckOptional ? 4 : 5);

  function scrollToStage(index) {
    if (stepViewEnabled) setSelectedStage(index);
    requestAnimationFrame(() => {
      const target = stageTargets[index].map((id) => document.getElementById(id)).find(Boolean);
      target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }

  function canOpenStage(index) {
    return progress.stages[index]?.complete || index <= progress.currentIndex || (index === 5 && progress.recheckOptional);
  }

  function startRepairUpload(documentType, itemId, applicationId) {
    if (stepViewEnabled) setSelectedStage(3);
    setRepairUploadRequest((previous) => ({ documentType, itemId, applicationId, sequence: (previous?.sequence ?? 0) + 1 }));
  }

  function showRepairResult() {
    if (stepViewEnabled) setSelectedStage(5);
    requestAnimationFrame(() => requestAnimationFrame(() => {
      (document.getElementById('repair-plan-title') ?? document.getElementById('stage-check'))
        ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }));
  }

  const applicantContent = (
    <div className={stepViewEnabled ? 'step-view-enabled' : undefined} data-active-stage={stepViewEnabled ? currentStage : undefined}>
      <nav className="journey-sticky" aria-label="서류 점검 진행 단계">
        <ol className="journey-progress">
          {progress.stages.map((stage, index) => {
            const state = index === currentStage ? 'current' : stage.complete ? 'complete' : index === 3 && progress.stages[4]?.complete ? 'unlinked' : index === 5 && progress.recheckOptional ? 'optional' : 'upcoming';
            const laterResult = index > currentStage && stage.complete;
            return (
              <li className={`journey-progress__step journey-progress__step--${state}`} key={stage.label}>
                <button type="button" aria-current={state === 'current' || state === 'unlinked' ? 'step' : undefined} disabled={stepViewEnabled && !canOpenStage(index)} onClick={() => scrollToStage(index)}>
                  <span className="journey-progress__icon" aria-hidden="true">{state === 'complete' || laterResult ? '✓' : state === 'unlinked' ? '!' : state === 'current' ? '●' : '○'}</span>
                  <span>{stage.label}</span>
                  <small>{state === 'current' ? '현재' : laterResult ? '이전 결과 있음' : state === 'complete' ? '완료' : state === 'unlinked' ? '서류 미연결' : state === 'optional' ? '필요 시' : '예정'}</small>
                </button>
              </li>
            );
          })}
        </ol>
      </nav>
      <ProfileManager confirmedDocument={confirmedDocument} onProfileChange={(value) => { setProfile(value); setSelectedStage(null); setConfirmedDocument(null); setCandidates([]); setEvidence(null); }} />
      <PersonalCheckFlow key={`flow-${profile?.profile_id ?? 'no-profile'}`} profile={profile} confirmedDocument={confirmedDocument} onProgressChange={updateProgress} onCandidatesChange={setCandidates} onEvidenceChange={setEvidence}
        stepViewStage={stepViewEnabled ? currentStage : null} onRepairDocumentRequest={startRepairUpload}
        onGoToApplication={() => scrollToStage(2)} onGoToUpload={() => scrollToStage(3)}
        repairConfirmation={repairConfirmation} onRepairResult={showRepairResult}
        documentPanel={({ selectedNotice, application }) => <DocumentManager applicantType={profile?.applicant_type ?? 'individual'}
          noticeDocumentTypes={selectedNotice?.rule_document_types} linkedDocuments={application?.documents}
          onDocumentConfirmed={setConfirmedDocument} repairUploadRequest={repairUploadRequest}
          onRepairDocumentConfirmed={(documentResult, request) => setRepairConfirmation({ documentResult, request })} />} />
      {stepViewEnabled && currentStage < stageLabels.length - 1 && <div className="step-view-next"><button className="button" type="button" disabled={!progress.stages[currentStage]?.complete} onClick={() => scrollToStage(currentStage + 1)}>다음 단계</button>
        {!progress.stages[currentStage]?.complete && <span className="hint">{currentStage === 1 ? '공고를 선택하면 다음 단계로 갈 수 있어요.' : currentStage === 3 ? '서류를 1개 이상 연결하세요.' : '이 단계를 마치면 이동할 수 있어요.'}</span>}</div>}
      {import.meta.env.VITE_SHOW_DEBUG === 'true' && <details className="developer-info">
        <summary>개발자 정보</summary>
        <HealthStatus />
        {evidence && <EvidenceDetails evidence={evidence} />}
        {profile && <SavedNotices key={`saved-${profile.profile_id}`} profile={profile} candidates={candidates} />}
        {profile && <Notifications key={`notifications-${profile.profile_id}`} profile={profile} />}
        <AdminNotices />
      </details>}
      <p className="demo-disclaimer">이 화면은 시연용 합성 데이터예요. 점검 결과는 자격·선정 판단이 아니에요.</p>
    </div>
  );

  return (
    <main className="page">
      {noticeDraftEnabled && (
        <nav className="role-tabs" role="tablist" aria-label="화면 선택">
          <button id="applicant-tab" type="button" role="tab" aria-selected={activeView === 'applicant'} aria-controls="applicant-panel" onClick={() => setActiveView('applicant')}>신청자</button>
          <button id="manager-tab" type="button" role="tab" aria-selected={activeView === 'manager'} aria-controls="manager-panel" onClick={() => setActiveView('manager')}>담당자</button>
        </nav>
      )}
      <header className="app-heading">
        <p className="eyebrow">{noticeDraftEnabled && activeView === 'manager' ? '담당자 · 공고 올리기' : '제출서류 점검'}</p>
        <h1>G-Check AI</h1>
        {import.meta.env.VITE_ENABLE_GUIDANCE === 'true' && activeView === 'applicant' && <AiStatus />}
      </header>
      {noticeDraftEnabled ? (
        <>
          <div id="applicant-panel" role="tabpanel" aria-labelledby="applicant-tab" className="role-panel" hidden={activeView !== 'applicant'}>{applicantContent}</div>
          <div id="manager-panel" role="tabpanel" aria-labelledby="manager-tab" className="role-panel" hidden={activeView !== 'manager'}>
            <NoticeDraftUpload />
            <p className="demo-disclaimer">이 화면은 시연용 합성 데이터예요. 점검 결과는 자격·선정 판단이 아니에요.</p>
          </div>
        </>
      ) : applicantContent}
    </main>
  );
}
