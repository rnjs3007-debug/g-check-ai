import { useEffect, useState } from 'react';
import { getNotifications, markNotificationRead, refreshNotifications } from '../api/notifications.js';

export default function Notifications({ profile }) {
  const [items, setItems] = useState([]);
  const [includeResolved, setIncludeResolved] = useState(false);
  const [pending, setPending] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    async function sync() {
      try {
        await refreshNotifications(profile.profile_id);
        const result = await getNotifications(profile.profile_id, includeResolved);
        if (active) { setItems(result.items); setError(''); }
      } catch (failure) {
        if (active) setError(failure.message);
      }
    }
    sync();
    const timer = window.setInterval(sync, 60000);
    return () => { active = false; window.clearInterval(timer); };
  }, [profile.profile_id, includeResolved]);

  async function act(label, operation) {
    setPending(label);
    setError('');
    try {
      await operation();
      setItems((await getNotifications(profile.profile_id, includeResolved)).items);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setPending('');
    }
  }

  return (
    <section className="panel" aria-labelledby="notifications-title">
      <h2 id="notifications-title">내부 알림</h2>
      <p className="hint">새 후보는 이 프로필에서 처음 확인한 현재 공고예요. 마감 알림은 저장한 관심 공고에만 표시돼요.</p>
      <p>프로필 ID: <code>{profile.profile_id}</code></p>
      <label className="inline-choice"><input type="checkbox" checked={includeResolved} onChange={(event) => setIncludeResolved(event.target.checked)} /> 해결된 알림 포함</label>
      <div className="compact-row">
        <button className="button button--secondary" type="button" disabled={Boolean(pending)} onClick={() => act('list', async () => {})}>목록 새로고침</button>
        <button className="button button--secondary" type="button" disabled={Boolean(pending)} onClick={() => act('refresh', () => refreshNotifications(profile.profile_id))}>알림 조건 다시 확인</button>
      </div>
      {items.length === 0 && <p>표시할 알림이 없습니다.</p>}
      {items.map((item) => (
        <article className="check-item" key={item.notification_id}>
          <h3>{item.kind} · {item.read_at ? '읽음' : '읽지 않음'} · {item.resolved_at ? '해결됨' : '활성'}</h3>
          <p>{item.message}</p>
          <p>알림 ID: <code>{item.notification_id}</code></p>
          <p>공고: {item.notice_id ?? '없음'} · 신청: {item.application_id ?? '없음'} · 검수: {item.check_id ?? '없음'}</p>
          <p>예정 마감일: {item.deadline ?? '없음'}</p>
          <p>생성: {item.created_at} · 읽음: {item.read_at ?? '없음'} · 해결: {item.resolved_at ?? '없음'}</p>
          {!item.read_at && <button className="button button--secondary" type="button" disabled={Boolean(pending)} onClick={() => act('read', () => markNotificationRead(item.notification_id, profile.profile_id))}>읽음 처리</button>}
        </article>
      ))}
      {error && <p className="feedback feedback--error" role="alert">알림 처리 실패: {error}</p>}
      <p className="hint">해결 시각은 검수·추천 조건 변화에 따라 backend가 기록합니다. 수동 해결 API는 없습니다.</p>
    </section>
  );
}
