import { useEffect, useState } from 'react';
import { getAdminNotices, getAdminRules } from '../api/admin.js';

export default function AdminNotices() {
  const [notices, setNotices] = useState([]);
  const [selected, setSelected] = useState(null);
  const [review, setReview] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    getAdminNotices()
      .then((result) => { if (active) setNotices(result.items); })
      .catch((failure) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, []);

  async function showRules(notice) {
    setSelected(notice);
    setReview(null);
    setError('');
    try { setReview(await getAdminRules(notice.notice_id)); }
    catch (failure) { setError(failure.message); }
  }

  return (
    <section className="panel" aria-labelledby="admin-title">
      <h2 id="admin-title">관리자 공고·규칙 조회</h2>
      <p className="hint">이 PC에서 공고를 조회할 수 있어요. 승인·공고 생성·수정은 여기서 할 수 없어요. 실제 공고 규칙은 팀 검토 전까지 승인되지 않았어요.</p>
      {notices.length === 0 && <p>조회된 공고가 없습니다.</p>}
      {notices.map((notice) => (
        <div className="compact-row" key={notice.notice_id}>
          <span>{notice.title} · <code>{notice.notice_id}</code><br />
            {notice.application_status} · {notice.approval_status} · {notice.demo_only ? '시연용 합성 공고' : '공고'} · 마감일 {notice.closes_on ?? '없음'} · 검수 지원 {String(notice.check_supported)}
          </span>
          <button className="button button--secondary" type="button" onClick={() => showRules(notice)}>규칙 후보 조회</button>
        </div>
      ))}
      {selected && <p>선택 공고: <code>{selected.notice_id}</code></p>}
      {review && (
        <div className="flow-block">
          <p>승인 상태: {review.approval_status} · 규칙 버전: {review.rules_version ?? '없음'}</p>
          <p>후보 {review.candidate_rule_count ?? 0}건 · 최초 검수 대상 {review.application_rule_count ?? 0}건</p>
          <p>후보 파일 SHA-256: <code>{review.candidate_sha256 ?? '없음'}</code></p>
          <p>원문 SHA-256: <code>{review.source_sha256 ?? '없음'}</code></p>
          {(review.blockers ?? []).map((blocker, index) => <p key={index}>승인 차단 사유: {blocker}</p>)}
          {(review.deferred_rule_ids ?? []).length > 0 && <p>후속 단계 규칙: {review.deferred_rule_ids.join(', ')}</p>}
          {(review.rules ?? []).length === 0 && <p>이 공고에 조회 가능한 실제 규칙 후보가 없습니다.</p>}
          {(review.rules ?? []).map((rule) => (
            <article className="check-item" key={rule.rule_id}>
              <h3>{rule.rule_id}</h3>
              <p>방식: {rule.kind} · 서류: {rule.document_type ?? '없음'} · 필드: {rule.field ?? '없음'} · 기준일: {rule.cutoff ?? '없음'}</p>
              <p>원문 근거: {rule.notice_evidence?.file_name ?? '없음'} · {rule.notice_evidence?.page == null ? '쪽 미확인' : `${rule.notice_evidence.page}쪽`} · {rule.notice_evidence?.quote ?? '인용 없음'}</p>
              {rule.review_message && <p>검토 내용: {rule.review_message}</p>}
              {rule.next_action && <p>다음 행동: {rule.next_action}</p>}
            </article>
          ))}
        </div>
      )}
      {error && <p className="feedback feedback--error" role="alert">관리자 조회 실패: {error}</p>}
    </section>
  );
}
