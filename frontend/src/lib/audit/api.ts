import { load, type LoadResult } from '#lib/catalog/request.ts';

// FR-070, FR-103, FR-116: the administrator's audit log of staff actions.

export type AuditActionGroup =
  | 'moderation.listing_removed'
  | 'moderation.review_removed'
  | 'moderation.report_status_changed'
  | 'account.warned'
  | 'account.suspended'
  | 'account.banned'
  | 'account.reinstated'
  | 'dispute.resolved'
  | 'platform_setting.changed'
  | 'category.created'
  | 'category.renamed'
  | 'category.activated'
  | 'category.deactivated'
  | 'category.deleted'
  | 'placement_preset.changed'
  | 'prohibited_word.added'
  | 'prohibited_word.removed'
  | 'prohibited_character.added'
  | 'prohibited_character.removed'
  | 'staff_account.created'
  | 'staff_account.bootstrapped'
  | 'staff_account.deactivated'
  | 'staff_account.reactivated'
  | 'staff_account.password_reset_requested';

export interface AuditActor {
  id: string;
  display_name: string;
  role: 'moderator' | 'administrator' | 'customer' | 'provider';
}

export interface AuditEntry {
  id: string;
  actor: AuditActor;
  action: string;
  target_type: string;
  target_id: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AuditPage {
  items: AuditEntry[];
  total: number;
}

export const auditPageSize = 50;

export const targetTypes = [
  'listing',
  'review',
  'moderation_report',
  'account',
  'order',
  'platform_setting',
  'ad_category',
  'prohibited_word',
  'prohibited_character',
  'staff_account',
] as const;

const targetLabels: Record<string, string> = {
  listing: 'Listing',
  review: 'Review',
  moderation_report: 'Report',
  account: 'Account',
  order: 'Order',
  platform_setting: 'Platform setting',
  ad_category: 'Category or preset',
  prohibited_word: 'Prohibited word',
  prohibited_character: 'Prohibited character',
  staff_account: 'Staff account',
};

export const targetLabel = (type: string): string => targetLabels[type] ?? type;

const actionLabels: Record<string, string> = {
  'moderation.listing_removed': 'Removed a listing',
  'moderation.review_removed': 'Removed a review',
  'moderation.report_status_changed': 'Updated a report',
  'account.warned': 'Warned an account',
  'account.suspended': 'Suspended an account',
  'account.banned': 'Banned an account',
  'account.reinstated': 'Reinstated an account',
  'dispute.resolved': 'Resolved a dispute',
  'platform_setting.changed': 'Changed a platform setting',
  'category.created': 'Created a category',
  'category.renamed': 'Renamed a category',
  'category.activated': 'Activated a category',
  'category.deactivated': 'Deactivated a category',
  'category.deleted': 'Deleted a category',
  'placement_preset.changed': 'Changed a placement preset',
  'prohibited_word.added': 'Added a prohibited word',
  'prohibited_word.removed': 'Removed a prohibited word',
  'prohibited_character.added': 'Added a prohibited character',
  'prohibited_character.removed': 'Removed a prohibited character',
  'staff_account.created': 'Created a staff account',
  'staff_account.bootstrapped': 'Bootstrapped an administrator',
  'staff_account.deactivated': 'Deactivated a staff account',
  'staff_account.reactivated': 'Reactivated a staff account',
  'staff_account.password_reset_requested': 'Sent a staff password reset',
};

export const actionLabel = (action: string): string => actionLabels[action] ?? action;

export interface AuditFilters {
  page?: number;
  action?: string;
  targetType?: string;
  actorId?: string;
}

/** The administrator-only audit log, newest first. */
export function fetchAuditLog(filters: AuditFilters = {}): Promise<LoadResult<AuditPage>> {
  const query = new URLSearchParams({
    limit: String(auditPageSize),
    offset: String(((filters.page ?? 1) - 1) * auditPageSize),
  });
  if (filters.action) query.set('action', filters.action);
  if (filters.targetType) query.set('target_type', filters.targetType);
  if (filters.actorId) query.set('actor_id', filters.actorId);
  return load(`admin/audit-log?${query}`, 'audit log');
}

/** The old → new value line the page shows for a change, when the entry has one. */
export function changeSummary(entry: AuditEntry): string {
  const { old, new: next, reason, resolution_details: resolutionDetails } = entry.details;
  const value = (item: unknown): string => {
    if (item === null || item === undefined) return 'none';
    if (typeof item === 'string') return item;
    if (typeof item === 'number' || typeof item === 'boolean') return String(item);
    const json = JSON.stringify(item);
    return json.length > 120 ? `${json.slice(0, 117)}…` : json;
  };
  let summary: string;
  if (old !== undefined && next !== undefined) {
    summary =
      old === null
        ? `Created: ${value(next)}`
        : next === null
          ? `Removed: ${value(old)}`
          : `${value(old)} → ${value(next)}`;
  } else {
    summary = value(entry.details);
  }
  if (typeof reason === 'string' && reason) return `${summary} (reason: ${reason})`;
  if (typeof resolutionDetails === 'string' && resolutionDetails) {
    return `${summary} (resolution: ${resolutionDetails})`;
  }
  return summary;
}
