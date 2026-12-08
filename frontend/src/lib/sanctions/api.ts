import { load, send, type LoadResult, type SendResult } from '#lib/catalog/request.ts';

// FR-067, FR-068, FR-104 (ADY-038): moderators warn, suspend, or ban customer and provider
// accounts; the owner sees their warnings on the account page.

export type SanctionAction = 'warn' | 'suspend' | 'ban' | 'reinstate';
export type SanctionKind = 'warning' | 'suspension' | 'ban' | 'reinstatement';
export type AccountStatus = 'active' | 'suspended' | 'banned';

export interface Sanction {
  id: string;
  kind: SanctionKind;
  reason: string;
  ends_at: string | null;
  created_by: string;
  created_at: string;
}

export interface ModeratedAccount {
  id: string;
  display_name: string;
  email: string;
  phone: string;
  role: 'customer' | 'provider';
  status: AccountStatus;
  suspended_until: string | null;
  created_at: string;
}

export interface ModeratedAccountDetail extends ModeratedAccount {
  // Every moderation step, the newest first.
  history: Sanction[];
}

export interface Warning {
  id: string;
  reason: string;
  created_at: string;
}

export const kindLabel: Record<SanctionKind, string> = {
  warning: 'Warning',
  suspension: 'Suspension',
  ban: 'Ban',
  reinstatement: 'Reinstated',
};

export const statusLabel: Record<AccountStatus, string> = {
  active: 'Active',
  suspended: 'Suspended',
  banned: 'Banned',
};

export const formatMoment = (iso: string) =>
  new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(iso),
  );

export const fetchMyWarnings = (): Promise<LoadResult<Warning[]>> =>
  load('accounts/me/warnings', 'warnings');

export const findAccounts = (query: string): Promise<LoadResult<ModeratedAccount[]>> =>
  load(`moderation/accounts?q=${encodeURIComponent(query)}`, 'accounts');

export const fetchAccount = (id: string): Promise<LoadResult<ModeratedAccountDetail>> =>
  load(`moderation/accounts/${encodeURIComponent(id)}`, 'account');

export const moderate = (
  id: string,
  action: SanctionAction,
  reason: string,
): Promise<SendResult<ModeratedAccountDetail>> =>
  send(
    `moderation/accounts/${encodeURIComponent(id)}/${action}`,
    'POST',
    { reason },
    'The account could not be changed. Try again.',
  );
