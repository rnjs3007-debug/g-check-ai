const fallbackMessages = {
  warming: 'AI 준비 중이라 기본 안내를 보여드려요.',
  timeout: '응답 시간이 길어 기본 안내를 보여드려요.',
  unavailable: 'AI를 사용할 수 없어 기본 안내를 보여드려요.',
  model_missing: 'AI 모델이 준비되지 않아 기본 안내를 보여드려요.',
  validation_failed: 'AI 설명 검증을 통과하지 못해 기본 안내를 보여드려요.',
  disabled: 'AI 기능이 꺼져 있어 기본 안내를 보여드려요.',
};

export function fallbackReasonText(reason) {
  return Object.hasOwn(fallbackMessages, reason) ? fallbackMessages[reason] : null;
}
