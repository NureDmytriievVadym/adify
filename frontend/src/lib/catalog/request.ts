import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from '#lib/accounts/session.svelte.ts';

// Calls to the administrator endpoints of the category and validation-rule pages.

export const UNREACHABLE = 'Adify is unreachable. Try again in a moment.';

/** Staff roles are not part of the registration `AccountRole` type, so compare as text. */
export const isAdministratorRole = (role: string | undefined) => role === 'administrator';

export interface ApiError {
  loc: (string | number)[];
  msg: string;
  type?: string;
}

export type LoadResult<T> =
  { ok: true; value: T } | { ok: false; reason: 'forbidden' | 'failed'; message: string };

/** Field errors are keyed by their path in the body, such as `name` or `preset.formats`. */
export type SendResult<T> =
  | { ok: true; value: T }
  | { ok: false; fieldErrors: Record<string, string>; message?: string; type?: string };

async function errorsOf(response: Response): Promise<ApiError[]> {
  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
  return Array.isArray(body?.detail) ? (body.detail as ApiError[]) : [];
}

const call = (path: string, init: RequestInit = {}) =>
  fetch(`${PUBLIC_API_BASE_URL}/api/v1/${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${session.accessToken}`, ...init.headers },
  });

export async function load<T>(path: string, what: string): Promise<LoadResult<T>> {
  try {
    const response = await call(path);
    if (response.ok) return { ok: true, value: (await response.json()) as T };
    if (response.status === 401 || response.status === 403) {
      const [error] = await errorsOf(response);
      return {
        ok: false,
        reason: 'forbidden',
        message: error?.msg ?? 'Only administrators can do this.',
      };
    }
  } catch {
    return { ok: false, reason: 'failed', message: UNREACHABLE };
  }
  return { ok: false, reason: 'failed', message: `The ${what} could not be loaded. Try again.` };
}

/**
 * Send a change. Errors located in the body become field errors; the rest, such as a 409
 * about the whole category, become `message`.
 */
export async function send<T>(
  path: string,
  method: 'POST' | 'PATCH' | 'DELETE',
  body: unknown,
  fallback: string,
): Promise<SendResult<T>> {
  let response: Response;
  try {
    const raw = body instanceof Blob;
    response = await call(path, {
      method,
      headers:
        body === undefined
          ? {}
          : { 'Content-Type': raw ? 'application/octet-stream' : 'application/json' },
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
    });
  } catch {
    return { ok: false, fieldErrors: {}, message: UNREACHABLE };
  }
  if (response.ok) {
    const value = response.status === 204 ? undefined : await response.json();
    return { ok: true, value: value as T };
  }
  const fieldErrors: Record<string, string> = {};
  let message: string | undefined;
  let type: string | undefined;
  for (const error of await errorsOf(response)) {
    type ??= error.type;
    const field = error.loc[0] === 'body' ? error.loc.slice(1).join('.') : '';
    if (field) fieldErrors[field] ??= error.msg;
    else message ??= error.msg;
  }
  if (!message && Object.keys(fieldErrors).length === 0) message = fallback;
  return { ok: false, fieldErrors, message, type };
}
