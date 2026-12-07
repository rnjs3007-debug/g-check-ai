import { useState } from 'react';

export default function CopyId({ label, value }) {
  const [message, setMessage] = useState('');

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setMessage('복사됨');
    } catch {
      setMessage('복사하지 못했어요.');
    }
  }

  return <span className="copy-id"><small>{label}: <code>{value}</code></small> <button type="button" className="button button--secondary" onClick={copy} aria-label={`${label} 복사`}>복사</button>{message && <small role="status">{message}</small>}</span>;
}
