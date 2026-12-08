import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from '#lib/accounts/session.svelte.ts';

// FR-113, FR-116: platform settings that administrators change without a deployment.

export interface PlatformSetting {
  key: string;
  group: string;
  label: string;
  description: string;
  unit: string;
  /** Decimal strings, such as "10.00" or "7". */
  value: string;
  default: string;
  minimum: string;
  maximum: string;
  decimal_places: number;
  /** Why the range ends where it does, when that is not obvious. */
  limit_note: string;
  /** When an administrator last changed it; null while it has its default. */
  updated_at: string | null;
}

export interface SettingChange {
  id: string;
  key: string;
  label: string;
  unit: string;
  old_value: string;
  new_value: string;
  changed_by: { id: string; display_name: string };
  changed_at: string;
}

export type SettingErrors = Record<string, string>;

export type LoadResult<T> =
  { ok: true; value: T } | { ok: false; reason: 'forbidden' | 'failed'; message: string };

export type SaveResult =
  | { ok: true; settings: PlatformSetting[] }
  | { ok: false; fieldErrors: SettingErrors; message?: string };

interface ApiError {
  loc: (string | number)[];
  msg: string;
  type?: string;
}

const UNREACHABLE = 'Adify is unreachable. Try again in a moment.';

async function errorsOf(response: Response): Promise<ApiError[]> {
  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
  return Array.isArray(body?.detail) ? (body.detail as ApiError[]) : [];
}

async function load<T>(path: string, read: (body: unknown) => T): Promise<LoadResult<T>> {
  try {
    const response = await fetch(`${PUBLIC_API_BASE_URL}/api/v1/admin/${path}`, {
      headers: { Authorization: `Bearer ${session.accessToken}` },
    });
    if (response.ok) return { ok: true, value: read(await response.json()) };
    const message = (await errorsOf(response))[0]?.msg;
    if (response.status === 403)
      return {
        ok: false,
        reason: 'forbidden',
        message: message ?? 'Only administrators can do this.',
      };
    return { ok: false, reason: 'failed', message: message ?? 'The settings could not be loaded.' };
  } catch {
    return { ok: false, reason: 'failed', message: UNREACHABLE };
  }
}

export const fetchPlatformSettings = () =>
  load('settings', (body) => (body as { settings: PlatformSetting[] }).settings);

export const fetchSettingChanges = () =>
  load('settings/history', (body) => body as SettingChange[]);

/** Saves only the changed values; one unusable value saves nothing. */
export async function savePlatformSettings(changes: Record<string, string>): Promise<SaveResult> {
  let response: Response;
  try {
    response = await fetch(`${PUBLIC_API_BASE_URL}/api/v1/admin/settings`, {
      method: 'PATCH',
      headers: {
        Authorization: `Bearer ${session.accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(changes),
    });
  } catch {
    return { ok: false, fieldErrors: {}, message: UNREACHABLE };
  }
  if (response.ok) {
    const body = (await response.json()) as { settings: PlatformSetting[] };
    return { ok: true, settings: body.settings };
  }
  const fieldErrors: SettingErrors = {};
  let message: string | undefined;
  for (const error of await errorsOf(response)) {
    const key = error.loc[0] === 'body' && typeof error.loc[1] === 'string' ? error.loc[1] : null;
    if (key && !fieldErrors[key]) fieldErrors[key] = error.msg;
    else message ??= error.msg;
  }
  if (!message && Object.keys(fieldErrors).length === 0)
    message = 'The settings could not be saved. Try again in a moment.';
  return { ok: false, fieldErrors, message };
}

/** "12.50" as "12.5" and "7.00" as "7". */
export const plainNumber = (value: string) => String(Number(value));

/** "12%", "1 day", "7 days", "3 business days", "10 MB". */
export function formatSetting(value: string, unit: string): string {
  const number = plainNumber(value);
  if (unit === '%') return `${number}%`;
  const label = number === '1' && unit.endsWith('s') ? unit.slice(0, -1) : unit;
  return `${number} ${label}`;
}

/** The allowed range in the words the API uses, such as "Use 1 to 8 days." */
export function rangeMessage(setting: PlatformSetting): string {
  const low = plainNumber(setting.minimum);
  const high = plainNumber(setting.maximum);
  const span = setting.unit === '%' ? `${low} to ${high}%` : `${low} to ${high} ${setting.unit}`;
  return [`Use ${span}.`, setting.limit_note].filter(Boolean).join(' ');
}

/** The same checks as the API, so most mistakes are explained before saving. */
export function validateSetting(setting: PlatformSetting, raw: string): string | undefined {
  const text = raw.trim().replace(',', '.');
  if (!text) return 'Enter a number.';
  if (!/^\d+(\.\d+)?$/.test(text)) return 'Enter a number, such as 12 or 12.5.';
  const decimals = text.split('.')[1]?.replace(/0+$/, '').length ?? 0;
  if (decimals > setting.decimal_places)
    return setting.decimal_places === 0
      ? 'Use a whole number.'
      : `Use at most ${setting.decimal_places} decimal places.`;
  const value = Number(text);
  if (value < Number(setting.minimum) || value > Number(setting.maximum))
    return rangeMessage(setting);
}

/** The value as the API compares it, so "12.0" and "12" are the same as the saved "12.00". */
export const sameValue = (setting: PlatformSetting, raw: string) =>
  Number(raw.trim().replace(',', '.')) === Number(setting.value);
