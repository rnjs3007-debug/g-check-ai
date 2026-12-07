import { useEffect, useState } from 'react';
import { apiBaseUrl, requestJson } from '../api/client.js';

export default function HealthStatus() {
  const [connection, setConnection] = useState({ state: 'loading' });

  useEffect(() => {
    const controller = new AbortController();

    requestJson('/api/health', { signal: controller.signal })
      .then((health) => setConnection({ state: 'success', health }))
      .catch((error) => {
        if (!controller.signal.aborted) {
          setConnection({ state: 'error', detail: error.message });
        }
      });

    return () => controller.abort();
  }, []);

  return (
    <section className="panel" aria-labelledby="health-title">
      <h2 id="health-title">Backend 연결 확인</h2>
      <div className="endpoint">
        <span>API base URL</span>
        <code>{apiBaseUrl}</code>
      </div>
      <div className={`status status--${connection.state}`} role="status" aria-live="polite">
        {connection.state === 'loading' && <p>연결 확인 중…</p>}
        {connection.state === 'success' && (
          <>
            <p className="status-title">연결 성공</p>
            <dl className="health-details">
              <div><dt>status</dt><dd>{connection.health.status}</dd></div>
              <div><dt>service</dt><dd>{connection.health.service}</dd></div>
              <div><dt>version</dt><dd>{connection.health.version}</dd></div>
            </dl>
          </>
        )}
        {connection.state === 'error' && (
          <>
            <p className="status-title">연결 실패</p>
            <p>백엔드 서버 주소와 실행 상태를 확인해 주세요.</p>
            <p className="error-detail">오류 정보: {connection.detail}</p>
          </>
        )}
      </div>
    </section>
  );
}
