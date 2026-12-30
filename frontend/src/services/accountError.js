export function accountError(data, fallback) {
  const message = data?.message || data?.error?.message || data?.detail?.[0]?.msg
  return typeof message === 'string' ? message.replace(/^Value error, /, '') : fallback
}
