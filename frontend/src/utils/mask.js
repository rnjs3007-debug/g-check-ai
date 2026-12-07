const sensitiveFields = new Set(['registration_number', 'account_number', 'bank_account_number', 'account_no']);

function maskDigits(value) {
  const digits = String(value).replace(/\D/g, '');
  if (digits.length < 7) return '••••';
  let seen = 0;
  const revealStart = Math.min(3, digits.length - 4);
  const revealEnd = 4;
  return String(value).replace(/\d/g, (digit) => {
    const index = seen++;
    return index < revealStart || index >= digits.length - revealEnd ? digit : '*';
  });
}

export function maskSensitiveValue(key, value) {
  if (value == null || value === '') return value;
  return sensitiveFields.has(key) ? maskDigits(value) : maskSensitiveText(value);
}

export function maskSensitiveText(value) {
  if (value == null) return value;
  return String(value)
    .replace(/\b\d{3}-?\d{2}-?\d{5}\b/g, (number) => maskDigits(number))
    .replace(/\b\d{10,16}\b/g, (number) => maskDigits(number))
    .replace(/\b\d{2,6}(?:-\d{2,6}){2,4}\b/g, (number) => number.replace(/\D/g, '').length >= 10 ? maskDigits(number) : number)
    .replace(/(계좌번호\s*[:：]?\s*)([\d-]{8,})/g, (_, label, number) => `${label}${maskDigits(number)}`);
}
