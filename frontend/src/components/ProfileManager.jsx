import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createProfile, getProfile, updateProfile } from '../api/profiles.js';
import { maskSensitiveValue } from '../utils/mask.js';
import CopyId from './CopyId.jsx';

const businessFields = [
  ['name', '상호'],
  ['registration_number', '사업자등록번호'],
  ['address', '사업장 주소'],
  ['opened_on', '개업일'],
  ['business_type', '업태'],
  ['business_item', '종목'],
];
const currentStatusChoices = ['구직 중', '재직 중', '학생', '창업 준비 중', '영업 중'];

const formattedFields = {
  registration_number: { groups: [3, 2, 5], maxDigits: 10 },
  opened_on: { groups: [4, 2, 2], maxDigits: 8 },
};

function formatNumberField(value, { groups, maxDigits }) {
  const digits = value.replace(/\D/g, '').slice(0, maxDigits);
  const parts = [];
  let offset = 0;
  for (const size of groups) {
    if (digits.length <= offset) break;
    parts.push(digits.slice(offset, offset + size));
    offset += size;
  }
  return parts.join('-');
}

function caretAfterDigits(value, digitCount) {
  if (digitCount === 0) return 0;
  let seen = 0;
  for (let index = 0; index < value.length; index += 1) {
    if (/\d/.test(value[index]) && ++seen === digitCount) return index + 1;
  }
  return value.length;
}

function blankForm() {
  return {
    applicant_type: 'individual',
    region: { province: '', city: '' },
    current_status: '',
    interests: '',
    business: Object.fromEntries(businessFields.map(([key]) => [key, ''])),
    confirmed: false,
  };
}

function formFromProfile(profile) {
  return {
    applicant_type: profile.applicant_type,
    region: { province: profile.region.province, city: profile.region.city },
    current_status: profile.current_status ?? '',
    interests: (profile.interests ?? []).join('\n'),
    business: Object.fromEntries(
      businessFields.map(([key]) => [key, profile.business?.[key] ?? '']),
    ),
    confirmed: profile.confirmed,
  };
}

function profilePayload(form) {
  return {
    applicant_type: form.applicant_type,
    region: {
      province: form.region.province.trim(),
      city: form.region.city.trim(),
    },
    current_status: form.current_status.trim() || null,
    interests: form.interests.split('\n').map((item) => item.trim()).filter(Boolean),
    business: form.applicant_type === 'business'
      ? Object.fromEntries(
          businessFields.map(([key]) => [key, form.business[key].trim() || null]),
        )
      : null,
    confirmed: form.confirmed,
  };
}

export default function ProfileManager({ onProfileChange, confirmedDocument }) {
  const [form, setForm] = useState(blankForm);
  const [currentStatusChoice, setCurrentStatusChoice] = useState('');
  const [otherCurrentStatus, setOtherCurrentStatus] = useState('');
  const [numberWarnings, setNumberWarnings] = useState({ registration_number: false, opened_on: false });
  const pendingCaret = useRef(null);
  const [profileId, setProfileId] = useState('');
  const [lookupId, setLookupId] = useState('');
  const [stored, setStored] = useState(null);
  const [pending, setPending] = useState('');
  const [notice, setNotice] = useState(null);
  const [justCreated, setJustCreated] = useState(false);

  useLayoutEffect(() => {
    if (!pendingCaret.current) return;
    const { input, position } = pendingCaret.current;
    if (document.activeElement === input) input.setSelectionRange(position, position);
    pendingCaret.current = null;
  });

  function setField(field, value) {
    setForm((previous) => ({ ...previous, [field]: value }));
  }

  function setFormattedBusinessField(key, value, input, digitCount) {
    const formatted = formatNumberField(value, formattedFields[key]);
    pendingCaret.current = { input, position: caretAfterDigits(formatted, digitCount) };
    setForm((previous) => ({ ...previous, business: { ...previous.business, [key]: formatted } }));
  }

  function changeNumberField(key, event) {
    const input = event.currentTarget;
    const digitCount = input.value.slice(0, input.selectionStart).replace(/\D/g, '').length;
    const inputType = event.nativeEvent.inputType ?? '';
    const inserted = event.nativeEvent.data ?? '';
    setNumberWarnings((previous) => ({
      ...previous,
      [key]: inputType !== 'insertFromPaste' && /\D/.test(inserted),
    }));
    setFormattedBusinessField(key, input.value, input, digitCount);
  }

  function deleteAcrossSeparator(key, event) {
    if (event.currentTarget.selectionStart !== event.currentTarget.selectionEnd) return;
    const input = event.currentTarget;
    const position = input.selectionStart;
    const separatorPosition = event.key === 'Backspace' ? position - 1 : position;
    if (!['Backspace', 'Delete'].includes(event.key) || input.value[separatorPosition] !== '-') return;
    event.preventDefault();
    const digitPosition = event.key === 'Backspace' ? separatorPosition - 1 : separatorPosition + 1;
    const digitCount = input.value.slice(0, digitPosition).replace(/\D/g, '').length;
    const nextValue = input.value.slice(0, digitPosition) + input.value.slice(digitPosition + 1);
    setNumberWarnings((previous) => ({ ...previous, [key]: false }));
    setFormattedBusinessField(key, nextValue, input, digitCount);
  }

  function showProfile(profile, message, created = false) {
    if (sessionStorage.getItem('gcheck_profile_id') !== profile.profile_id) {
      sessionStorage.removeItem('gcheck_application');
    }
    sessionStorage.setItem('gcheck_profile_id', profile.profile_id);
    onProfileChange?.(profile);
    setProfileId(profile.profile_id);
    setLookupId(profile.profile_id);
    setForm(formFromProfile(profile));
    setCurrentStatusChoice(profile.current_status ? (currentStatusChoices.includes(profile.current_status) ? profile.current_status : '기타') : '');
    setOtherCurrentStatus(profile.current_status && !currentStatusChoices.includes(profile.current_status) ? profile.current_status : '');
    setStored(profile);
    setJustCreated(created);
    setNotice({ kind: 'success', message });
  }

  useEffect(() => {
    const id = sessionStorage.getItem('gcheck_profile_id');
    if (!id) return;
    getProfile(id).then((profile) => showProfile(profile, '이전 프로필을 다시 열었습니다.'))
      .catch(() => sessionStorage.removeItem('gcheck_profile_id'));
  }, []);

  async function save(event) {
    event.preventDefault();
    const updating = Boolean(profileId);
    setPending('saving');
    setNotice(null);
    try {
      const profile = updating
        ? await updateProfile(profileId, profilePayload(form))
        : await createProfile(profilePayload(form));
      showProfile(profile, updating ? '프로필 수정 성공' : '프로필 저장 성공', !updating);
    } catch (error) {
      setNotice({ kind: 'error', message: `${updating ? '수정' : '저장'} 실패: ${error.message}` });
    } finally {
      setPending('');
    }
  }

  async function load(event) {
    event.preventDefault();
    const requestedId = lookupId.trim();
    if (!requestedId) return;
    setPending('loading');
    setNotice(null);
    try {
      showProfile(await getProfile(requestedId), '프로필 조회 성공');
    } catch (error) {
      setNotice({ kind: 'error', message: `조회 실패: ${error.message}` });
    } finally {
      setPending('');
    }
  }

  function startNew() {
    sessionStorage.removeItem('gcheck_profile_id');
    sessionStorage.removeItem('gcheck_application');
    onProfileChange?.(null);
    setForm(blankForm());
    setCurrentStatusChoice('');
    setOtherCurrentStatus('');
    setProfileId('');
    setLookupId('');
    setStored(null);
    setJustCreated(false);
    setNotice(null);
  }

  function useConfirmedBusinessFields() {
    setForm((previous) => ({
      ...previous,
      business: Object.fromEntries(businessFields.map(([key]) => [key, confirmedDocument.fields?.[key] ?? ''])),
      confirmed: false,
    }));
    setNotice({ kind: 'success', message: '확인한 등록증 값을 입력칸에 복사했어요. 내용을 다시 확인하고 프로필을 저장하세요.' });
  }

  return (
    <section className="panel profile-panel" id="stage-profile" aria-labelledby="profile-title">
      <div className="section-heading">
        <div>
          <h2 id="profile-title">프로필 관리</h2>
          <p className="privacy-note">합성(가짜) 데이터만 입력하세요. 입력값은 이 컴퓨터에 저장됩니다.</p>
        </div>
        {profileId && <button className="button button--secondary" type="button" onClick={startNew} disabled={Boolean(pending)}>새 프로필</button>}
      </div>

      <details className="explain-detail"><summary>저장한 프로필 다시 열기</summary>
      <form className="lookup" onSubmit={load}>
        <label htmlFor="lookup-id">프로필 ID로 조회</label>
        <div className="inline-fields">
          <input id="lookup-id" value={lookupId} onChange={(event) => setLookupId(event.target.value)} placeholder="저장된 프로필 ID" required />
          <button className="button button--secondary" type="submit" disabled={Boolean(pending)}>{pending === 'loading' ? '조회 중…' : '조회'}</button>
        </div>
        <p className="hint">ID는 브라우저에 영구 저장하지 않습니다. 새로고침 후 다시 조회하려면 ID를 입력하세요.</p>
      </form>
      </details>

      <form className="profile-form" onSubmit={save}>
        <p className="hint">* 표시는 필수 입력 항목이에요.</p>
        <fieldset className="type-choice" disabled={Boolean(pending)}>
          <legend>사용자 유형 *</legend>
          <label><input type="radio" name="applicant_type" value="individual" checked={form.applicant_type === 'individual'} onChange={(event) => setField('applicant_type', event.target.value)} /> 개인</label>
          <label><input type="radio" name="applicant_type" value="business" checked={form.applicant_type === 'business'} onChange={(event) => setField('applicant_type', event.target.value)} /> 사업자</label>
        </fieldset>

        <div className="field-grid">
          <label>시·도 *
            <input value={form.region.province} onChange={(event) => setField('region', { ...form.region, province: event.target.value })} placeholder="예: 경상남도" maxLength={80} required disabled={Boolean(pending)} />
          </label>
          <label>시·군 *
            <input value={form.region.city} onChange={(event) => setField('region', { ...form.region, city: event.target.value })} placeholder="예: 진주시" maxLength={80} required disabled={Boolean(pending)} />
          </label>
        </div>

        <fieldset className="type-choice" disabled={Boolean(pending)}>
          <legend>현재 상태 (선택)</legend>
          {currentStatusChoices.map((choice) => (
            <label key={choice}><input type="radio" name="current_status" value={choice} checked={currentStatusChoice === choice} onChange={() => { setCurrentStatusChoice(choice); setField('current_status', choice); }} /> {choice}</label>
          ))}
          <label><input type="radio" name="current_status" value="기타" checked={currentStatusChoice === '기타'} onChange={() => { setCurrentStatusChoice('기타'); setField('current_status', otherCurrentStatus); }} /> 기타</label>
          {currentStatusChoice === '기타' && (
            <label>기타 현재 상태 (선택)
              <input value={otherCurrentStatus} onChange={(event) => { setOtherCurrentStatus(event.target.value); setField('current_status', event.target.value); }} />
            </label>
          )}
        </fieldset>
        <label>관심 분야 (선택)
          <textarea rows={3} placeholder={'시설개선\n창업지원'} value={form.interests} onChange={(event) => setField('interests', event.target.value)} disabled={Boolean(pending)} />
          <span className="hint">한 줄에 하나씩 입력하세요. 예: 시설개선</span>
        </label>

        {form.applicant_type === 'business' && (
          <fieldset className="business-fields" disabled={Boolean(pending)}>
            <legend>사업자 정보</legend>
            {confirmedDocument?.purpose === 'profile' && confirmedDocument?.document_type === 'business_registration' && confirmedDocument?.fields_confirmed && (
              <button className="button button--secondary" type="button" onClick={useConfirmedBusinessFields}>확인한 등록증 값 가져오기</button>
            )}
            <div className="field-grid">
              {businessFields.map(([key, label]) => formattedFields[key] ? (
                <label key={key}>{label} (선택)
                  <input type="text" inputMode="numeric" autoComplete="off" placeholder={key === 'registration_number' ? '123-45-67890' : '2024-03-01'} value={form.business[key]} onChange={(event) => changeNumberField(key, event)} onKeyDown={(event) => deleteAcrossSeparator(key, event)} aria-describedby={key === 'opened_on' ? 'opened-on-hint' : undefined} />
                  {key === 'opened_on' && <span className="hint" id="opened-on-hint">연-월-일 (예: 2024-03-01)</span>}
                  {numberWarnings[key] && <span className="hint" role="status">숫자만 입력하세요.</span>}
                </label>
              ) : (
                <label key={key}>{label} (선택)
                  <input type="text" autoComplete="off" value={form.business[key]} onChange={(event) => setField('business', { ...form.business, [key]: event.target.value })} />
                </label>
              ))}
            </div>
          </fieldset>
        )}

        <label className="confirm-choice">
          <input type="checkbox" checked={form.confirmed} onChange={(event) => setField('confirmed', event.target.checked)} disabled={Boolean(pending)} />
          입력한 프로필 정보를 확인했어요. 현재 값: {form.confirmed ? '확인됨' : '미확인'}
        </label>
        <p className="hint">이 확인은 공고 자격이나 사업자등록증의 진위 확인이 아닙니다.</p>

        <button className="button" type="submit" disabled={Boolean(pending)}>
          {pending === 'saving' ? '저장 중…' : profileId ? '프로필 수정 저장' : '프로필 생성'}
        </button>
      </form>

      {notice && <p className={`feedback feedback--${notice.kind}`} role="status" aria-live="polite">{notice.message}</p>}

      {stored && (
        <div className="stored-profile" aria-live="polite">
          <h3>현재 저장된 프로필</h3>
          <p>사용자 유형: {stored.applicant_type === 'individual' ? '개인' : '사업자'}</p>
          <p>지역: {stored.region.province} {stored.region.city}</p>
          <p>현재 상태: {stored.current_status ?? '미입력'}</p>
          <p>관심 분야: {stored.interests.length ? stored.interests.join(', ') : '미입력'}</p>
          {stored.applicant_type === 'business' && (
            <dl className="business-summary">
              {businessFields.map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{maskSensitiveValue(key, stored.business?.[key]) ?? '미입력'}</dd></div>)}
            </dl>
          )}
          <p>프로필 확인: <strong>{stored.confirmed ? '확인됨' : '미확인'}</strong></p>
          {justCreated && <details className="explain-detail"><summary>프로필 ID 보기</summary><p className="hint"><CopyId label="프로필 ID" value={stored.profile_id} /> · 다시 열 때 필요하니 보관해 주세요.</p></details>}
        </div>
      )}
    </section>
  );
}
