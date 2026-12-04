import { load, send, type LoadResult, type SendResult } from '#lib/catalog/request.ts';

// FR-109–FR-112, FR-116: the administrator's staff-account page.

export type StaffRole = 'moderator' | 'administrator';
export type StaffStatus = 'active' | 'suspended' | 'banned';

export interface StaffAccount {
  id: string;
  display_name: string;
  email: string;
  phone: string;
  role: StaffRole;
  status: StaffStatus;
  created_at: string;
  last_login_at: string | null;
  deactivated_at: string | null;
  /** FR-112: the only active administrator; the API refuses to deactivate it. */
  last_active_administrator: boolean;
}

export interface StaffChange {
  id: string;
  action: string;
  target_id: string;
  display_name: string;
  role: string;
  changed_by: string;
  changed_at: string;
}

export interface StaffDraft {
  display_name: string;
  email: string;
  phone: string;
  role: StaffRole;
  password: string;
}

export const emptyDraft = (): StaffDraft => ({
  display_name: '',
  email: '',
  phone: '',
  role: 'moderator',
  password: '',
});

export const fetchStaff = (): Promise<LoadResult<StaffAccount[]>> =>
  load('admin/staff', 'staff accounts');

export const fetchStaffChanges = (): Promise<LoadResult<StaffChange[]>> =>
  load('admin/staff/history', 'staff changes');

export const createStaff = (draft: StaffDraft): Promise<SendResult<StaffAccount>> =>
  send('admin/staff', 'POST', draft, 'The staff account could not be created. Try again.');

export const deactivateStaff = (id: string): Promise<SendResult<StaffAccount>> =>
  send(
    `admin/staff/${encodeURIComponent(id)}/deactivate`,
    'POST',
    undefined,
    'The staff account could not be deactivated. Try again.',
  );

export const reactivateStaff = (id: string): Promise<SendResult<StaffAccount>> =>
  send(
    `admin/staff/${encodeURIComponent(id)}/reactivate`,
    'POST',
    undefined,
    'The staff account could not be reactivated. Try again.',
  );

export const sendStaffPasswordReset = (id: string): Promise<SendResult<undefined>> =>
  send(
    `admin/staff/${encodeURIComponent(id)}/password-reset`,
    'POST',
    undefined,
    'The password reset link could not be sent. Try again.',
  );

/** The label the panel uses for an account's state. */
export function statusLabel(account: StaffAccount): string {
  if (account.deactivated_at) return 'Deactivated';
  if (account.status === 'suspended') return 'Suspended';
  if (account.status === 'banned') return 'Banned';
  return 'Active';
}

/** FR-070/FR-116: the audit actions the staff page shows. */
export const actionLabel = (action: string): string =>
  ({
    'staff_account.created': 'Created',
    'staff_account.bootstrapped': 'Bootstrapped',
    'staff_account.deactivated': 'Deactivated',
    'staff_account.reactivated': 'Reactivated',
    'staff_account.password_reset_requested': 'Password reset sent',
  })[action] ?? action;
