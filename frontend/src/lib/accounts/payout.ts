import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from './session.svelte.ts';
import type { Account } from './registration.ts';

// FR-093 (ADY-028): mirrors the API's IBAN rules so mistakes are explained before sending.
const UKRAINIAN_IBAN = /^UA\d{27}$/;

export const normalizeIban = (value: string) => value.replace(/[\s-]/g, '').toUpperCase();

// ISO 13616: the first four characters moved to the end, letters as 10–35, remainder 1 by 97.
// The remainder is taken piece by piece because the number is longer than a double holds.
function checkDigitsValid(iban: string): boolean {
  const digits = [...(iban.slice(4) + iban.slice(0, 4))]
    .map((char) => parseInt(char, 36).toString())
    .join('');
  let remainder = 0;
  for (const digit of digits) remainder = (remainder * 10 + Number(digit)) % 97;
  return remainder === 1;
}

export function validateIban(value: string): string | null {
  const iban = normalizeIban(value);
  if (!UKRAINIAN_IBAN.test(iban))
    return 'Enter a Ukrainian IBAN: UA and 27 digits, 29 characters in all.';
  if (!checkDigitsValid(iban))
    return 'This IBAN has a wrong check digit. Compare it with your bank details.';
  return null;
}

// Groups of four, the way banks print an IBAN.
export const formatIban = (iban: string) => iban.replace(/(.{4})(?=.)/g, '$1 ');

export type IbanResult = { ok: true; account: Account } | { ok: false; message: string };

export async function savePayoutIban(value: string): Promise<IbanResult> {
  try {
    const response = await fetch(`${PUBLIC_API_BASE_URL}/api/v1/accounts/me/payout-iban`, {
      method: 'PUT',
      headers: {
        Authorization: `Bearer ${session.accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ iban: normalizeIban(value) }),
    });
    if (response.ok) return { ok: true, account: (await response.json()) as Account };
    const data = (await response.json().catch(() => null)) as {
      detail?: { msg?: string }[];
    } | null;
    const message = data?.detail?.[0]?.msg?.replace(/^Value error, /, '');
    return { ok: false, message: message ?? 'The IBAN could not be saved. Try again.' };
  } catch {
    return { ok: false, message: 'Adify is unreachable. Try again in a moment.' };
  }
}
