import { useEffect, useState } from 'react';
import { getSavedNotices, setSavedNotice } from '../api/savedNotices.js';

export default function SavedNotices({ profile, candidates }) {
  const [items, setItems] = useState([]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  async function reload() {
    const result = await getSavedNotices(profile.profile_id);
    setItems(result.items);
  }

  useEffect(() => {
    let active = true;
    getSavedNotices(profile.profile_id)
      .then((result) => { if (active) setItems(result.items); })
      .catch((failure) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [profile.profile_id]);

  async function change(noticeId, saved) {
    setPending(true);
    setError('');
    try {
      await setSavedNotice(profile.profile_id, noticeId, saved);
      await reload();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setPending(false);
    }
  }

  const savedIds = new Set(items.map((item) => item.notice_id));
  return (
    <div className="flow-block">
      <h3>관심 공고</h3>
      <p className="hint">신청 생성과 별개로 저장 버튼을 누른 공고만 표시합니다. 마감 알림은 backend가 저장·프로필·접수 상태를 확인해 생성합니다.</p>
      <p>프로필 ID: <code>{profile.profile_id}</code></p>
      <button className="button button--secondary" type="button" disabled={pending} onClick={async () => {
        setPending(true);
        setError('');
        try { await reload(); } catch (failure) { setError(failure.message); } finally { setPending(false); }
      }}>저장 목록 조회</button>
      {candidates.map((item) => (
        <div className="compact-row" key={item.notice_id}>
          <span>{item.title} · {item.demo_only ? '시연용 합성 공고' : '현재 공고'} · {savedIds.has(item.notice_id) ? '관심 저장됨' : '미저장'}</span>
          <button className="button button--secondary" type="button" disabled={pending}
            onClick={() => change(item.notice_id, !savedIds.has(item.notice_id))}>
            {savedIds.has(item.notice_id) ? '저장 해제' : '관심 저장'}
          </button>
        </div>
      ))}
      {items.length === 0 && <p>저장된 관심 공고가 없습니다.</p>}
      {items.map((item) => (
        <div className="compact-row" key={item.notice_id}>
          <span>{item.title} · <code>{item.notice_id}</code> · {item.demo_only ? '시연용 합성 공고' : '공고'} · 마감일 {item.closes_on ?? '없음'}</span>
          <button className="button button--secondary" type="button" disabled={pending} onClick={() => change(item.notice_id, false)}>저장 해제</button>
        </div>
      ))}
      {error && <p className="feedback feedback--error" role="alert">관심 공고 처리 실패: {error}</p>}
    </div>
  );
}
