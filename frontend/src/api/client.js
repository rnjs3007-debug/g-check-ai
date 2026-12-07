export const apiBaseUrl =
  import.meta.env.VITE_API_BASE_URL?.trim().replace(/\/+$/, '') ||
  'http://127.0.0.1:8000';

function errorDetail(body) {
  const detail = body?.detail ?? body?.message;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => typeof item?.msg === 'string' ? item.msg : null)
      .filter(Boolean)
      .join('; ') || null;
  }
  return null;
}

export async function requestJson(path, options = {}) {
  let response;
  const { timeoutMs, ...requestOptions } = options;
  const controller = timeoutMs ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      ...requestOptions,
      signal: controller?.signal ?? options.signal,
      headers: {
        ...options.headers,
        ...(options.body && !(options.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
      },
    });
  } catch (error) {
    if (controller?.signal.aborted) throw new Error(`요청 시간이 ${Math.round(timeoutMs / 1000)}초를 넘었어요. 다시 시도해 주세요.`);
    throw new Error(`네트워크 오류: ${error instanceof Error ? error.message : String(error)}`);
  } finally {
    if (timer) clearTimeout(timer);
  }

  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = errorDetail(body);
    throw new Error(`HTTP ${response.status}${detail ? `: ${detail}` : ''}`);
  }
  return body;
}
