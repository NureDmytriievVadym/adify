import { load, send, type LoadResult, type SendResult } from '#lib/catalog/request.ts';

// FR-099 (ADY-033): chargebacks monobank runs for a charged order, recorded by an administrator.

export type PayoutStatus = 'awaiting_iban' | 'scheduled' | 'frozen';

export interface ChargebackOrder {
  id: string;
  listing_title: string;
  customer: string;
  provider: string;
  status: string;
  price_uah: string;
  // The payout of a done order; null until the order is done.
  payout_status: PayoutStatus | null;
}

export interface ChargeableOrder extends ChargebackOrder {
  charged_uah: string;
  work_started_at: string | null;
}

export interface AuditEntry {
  action: string;
  actor: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface Chargeback {
  id: string;
  order: ChargebackOrder;
  amount_uah: string;
  reason: string;
  status: 'open' | 'resolved';
  opened_by: string;
  opened_at: string;
  resolved_by: string | null;
  resolved_at: string | null;
  resolution_note: string | null;
  // FR-116: the audit entries of this chargeback, oldest first.
  audit: AuditEntry[];
}

export const auditLabel: Record<string, string> = {
  'chargeback.opened': 'Chargeback recorded, funds frozen',
  'chargeback.resolved': 'Chargeback resolved, funds unfrozen',
};

export const payoutLabel = (status: PayoutStatus | null): string =>
  status === 'frozen'
    ? 'Payout frozen'
    : status === 'scheduled'
      ? 'Payout scheduled'
      : status === 'awaiting_iban'
        ? 'Payout waiting for an IBAN'
        : 'No payout yet: the order is not done';

export const fetchChargebacks = (): Promise<LoadResult<Chargeback[]>> =>
  load('admin/chargebacks', 'chargebacks');

export const fetchChargeableOrders = (): Promise<LoadResult<ChargeableOrder[]>> =>
  load('admin/chargebacks/orders', 'charged orders');

export const openChargeback = (orderId: string, reason: string): Promise<SendResult<Chargeback>> =>
  send(
    `admin/orders/${encodeURIComponent(orderId)}/chargebacks`,
    'POST',
    { reason },
    'The chargeback could not be recorded. Try again.',
  );

export const resolveChargeback = (id: string, note: string): Promise<SendResult<Chargeback>> =>
  send(
    `admin/chargebacks/${encodeURIComponent(id)}/resolve`,
    'POST',
    { note },
    'The chargeback could not be resolved. Try again.',
  );
