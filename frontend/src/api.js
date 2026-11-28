export async function request(path, { method = 'GET', body } = {}) {
  const multipart = body instanceof FormData;
  const response = await fetch('/api/v1' + path, {
    method,
    headers: multipart || body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: multipart || body === undefined ? body : JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) {
    throw new Error(result.error?.message ?? 'Comprueba los datos y vuelve a intentarlo.');
  }
  return result;
}
