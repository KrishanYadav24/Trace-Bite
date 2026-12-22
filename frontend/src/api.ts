export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T>(path: string, init: RequestInit = {}, csrf?: string): Promise<T> {
  const headers = new Headers(init.headers);
  if (typeof init.body === 'string') headers.set('Content-Type', 'application/json');
  if (csrf) headers.set('X-CSRF-Token', csrf);
  const response = await fetch('/api/v1' + path, {...init, headers, credentials: 'same-origin'});
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const fields = (data.errors ?? []).map((field: {pointer: string}) => field.pointer).filter(Boolean);
    throw new ApiError(response.status, (data.title || 'The service could not complete the request.')
      + (fields.length ? ' Check ' + fields.join(', ') + '.' : ''));
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function json(method: 'POST' | 'PUT' | 'PATCH', data: unknown): RequestInit {
  return { method, body: JSON.stringify(data) };
}
