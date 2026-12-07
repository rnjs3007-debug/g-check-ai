import { getExplainViewModel as getMockExplain } from '../mocks/mockExplain.js';

export const USE_MOCK_EXPLAIN = import.meta.env?.VITE_USE_MOCK_EXPLAIN === 'true';

const asArray = (value) => Array.isArray(value) ? value : [];
const asText = (value) => typeof value === 'string' ? value : '';

export function getExplainViewModel(check) {
  const raw = USE_MOCK_EXPLAIN ? getMockExplain() : (check ?? {});
  return {
    isMock: USE_MOCK_EXPLAIN,
    steps: asArray(raw.steps).filter((step) => step && typeof step === 'object').map((step) => ({
      name: asText(step.name),
      role: asText(step.role),
      status: asText(step.status),
      detail: asText(step.detail) || (USE_MOCK_EXPLAIN ? `${asText(step.tool)} · 예시` : ''),
    })),
    evidence: asArray(raw.evidence).filter((item) => item && typeof item === 'object').map((item) => ({
      quote: asText(item.quote),
      page: Number.isInteger(item.page) ? item.page : 0,
      noticeId: asText(item.notice_id) || asText(item.source),
      ruleId: asText(item.rule_id),
    })),
    explanation: {
      text: asText(raw.explanation?.text),
      source: USE_MOCK_EXPLAIN
        ? (raw.explanation?.type === 'ai' ? 'llm' : 'fallback')
        : (raw.explanation?.source === 'llm' ? 'llm' : 'fallback'),
      citationVerified: raw.explanation?.citation_verified === true,
      model: asText(raw.explanation?.model),
      fallbackReason: asText(raw.explanation?.fallback_reason),
    },
    priority: asArray(raw.priority).filter((item) => item && typeof item === 'object').map((item) => ({
      ruleId: asText(item.rule_id) || asText(item.title),
      level: asText(item.level),
      reason: asText(item.reason) || asText(item.description),
    })),
    items: asArray(check?.items).filter((item) => item && typeof item === 'object').map((item) => ({
      ...item,
      document_evidence: asArray(item.document_evidence),
      compared_values: item.compared_values && typeof item.compared_values === 'object' ? item.compared_values : {},
      resolved: item.resolved === true,
    })),
  };
}
