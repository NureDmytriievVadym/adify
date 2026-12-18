import { formatUah } from '#lib/listings/catalog.ts';
import {
  request,
  type DisputeOutcome,
  type Evidence,
  type EvidenceFile,
  type Order,
} from './api.ts';

type Party = Order['customer'];

export interface Dispute {
  id: string;
  opened_by: Party;
  explanation: string;
  files: EvidenceFile[];
  created_at: string;
  // FR-090 (ADY-031): the other participant answers until `evidence_due_at`; a moderator
  // decides only once the period is over.
  evidence_due_at: string;
  evidence_period_open: boolean;
  counter_evidence: Evidence[];
  // ADY-032: the moderator's requests for more evidence, oldest first. After one, both
  // participants can add evidence until `evidence_due_at`.
  evidence_requests: EvidenceRequest[];
  // FR-054: when a moderator decided, how, and why; `refund_uah` goes back to the customer's
  // card and the provider keeps `provider_share_uah` before the platform fee.
  resolved_at: string | null;
  resolution_note: string | null;
  outcome: DisputeOutcome | null;
  refund_uah: string | null;
  provider_share_uah: string | null;
}

export interface EvidenceRequest {
  id: string;
  note: string;
  created_at: string;
  due_at: string;
}

export const EXPLANATION_LIMIT = 2000;
export const NOTE_LIMIT = 2000;
export const MAX_FILES = 5;
export const MAX_FILE_BYTES = 10 * 1024 * 1024;

function checkFiles(files: File[]): string | null {
  if (files.length > MAX_FILES) return `Attach at most ${MAX_FILES} files.`;
  if (files.some((file) => file.size > MAX_FILE_BYTES)) return 'Each file can be at most 10 MB.';
  return null;
}

// Mirrors the API rules so most mistakes are explained before sending.
export function validateDispute(explanation: string, files: File[]): string | null {
  if (!explanation.trim()) return 'Explain what went wrong.';
  return checkFiles(files);
}

export function validateCounterEvidence(note: string, files: File[]): string | null {
  if (!note.trim() && !files.length) return 'Add a note or at least one file.';
  return checkFiles(files);
}

export const fetchDispute = (orderId: string) => request<Dispute>(`/orders/${orderId}/dispute`);

// FR-052: a text explanation and, optionally, evidence files.
export function openDispute(orderId: string, explanation: string, files: File[]) {
  const form = new FormData();
  form.set('explanation', explanation.trim());
  for (const file of files) form.append('files', file);
  return request<Dispute>(`/orders/${orderId}/dispute`, form);
}

// FR-090: the participant who did not open the dispute answers it with a note, files, or both.
// After a moderator asks for more evidence (ADY-032), the one who opened it can add to it too.
export function addCounterEvidence(orderId: string, note: string, files: File[]) {
  const form = new FormData();
  if (note.trim()) form.set('note', note.trim());
  for (const file of files) form.append('files', file);
  return request<Dispute>(`/orders/${orderId}/dispute/counter-evidence`, form);
}

// The moderators' view of disputes (FR-054).

export interface DisputedOrder {
  id: string;
  listing_title: string;
  status: Order['status'];
  price_uah: string;
  // FR-113: the fee is taken from what the provider keeps, so a decision can be previewed.
  commission_percent: string;
  details: string;
  customer: Party;
  provider: Party;
  created_at: string;
  work_started_at: string | null;
}

export interface DisputeQueueItem {
  order: DisputedOrder;
  opened_by: Party;
  created_at: string;
  evidence_due_at: string;
  evidence_period_open: boolean;
  counter_evidence_count: number;
}

export interface DisputeCase {
  order: DisputedOrder;
  dispute: Dispute;
  evidence: Evidence[];
}

export const fetchDisputeQueue = () => request<DisputeQueueItem[]>('/moderation/disputes');
export const fetchDisputeCase = (orderId: string) =>
  request<DisputeCase>(`/moderation/disputes/${orderId}`);

// FR-054 (ADY-032): a decision is a final outcome or a request for more evidence; each comes
// with a written reason both participants see.
export type Decision =
  | { kind: 'full_release' | 'full_refund' }
  | { kind: 'split'; providerPercent: number }
  | { kind: 'request_evidence' };

export interface ResolvedDispute {
  order_id: string;
  status: Order['status'];
  dispute_outcome: DisputeOutcome;
  refund_uah: string;
  provider_share_uah: string;
}

const CENT = 100;

// The same rounding as the API: the provider's percent of the price, half up to the kopiyka;
// the customer gets the rest back, so the two parts always add up to the price.
export function splitParts(priceUah: string, providerPercent: number, commissionPercent: string) {
  const price = Math.round(Number(priceUah) * CENT);
  const share = Math.round((price * providerPercent) / 100);
  const fee = Math.round((share * Number(commissionPercent)) / 100);
  return { refund: (price - share) / CENT, share: share / CENT, payout: (share - fee) / CENT };
}

// What a decided dispute means for the money, for both participants and the moderator.
export function outcomeSummary(
  outcome: DisputeOutcome,
  priceUah: string,
  refundUah: string | null,
): string {
  const price = Math.round(Number(priceUah) * CENT);
  const refund = Math.round(Number(refundUah ?? 0) * CENT);
  if (outcome === 'full_release') {
    return `the provider keeps the full price of ${formatUah(price / CENT)}`;
  }
  if (outcome === 'full_refund') {
    return `the customer gets a full refund of ${formatUah(price / CENT)} to the card they paid with`;
  }
  return `the customer gets ${formatUah(refund / CENT)} back to the card they paid with, and the provider keeps ${formatUah((price - refund) / CENT)}`;
}

export function validateDecision(decision: Decision | null, note: string): string | null {
  if (!decision) return 'Choose a decision.';
  if (decision.kind === 'split') {
    const percent = decision.providerPercent;
    if (!Number.isInteger(percent) || percent < 1 || percent > 99) {
      return 'Give the provider a whole percent from 1 to 99.';
    }
  }
  if (!note.trim()) return 'Explain the decision.';
  return null;
}

export function decide(orderId: string, decision: Decision, note: string) {
  if (decision.kind === 'request_evidence') {
    return request<Dispute>(`/orders/${orderId}/dispute/evidence-request`, { note: note.trim() });
  }
  return request<ResolvedDispute>(`/orders/${orderId}/dispute/resolve`, {
    outcome: decision.kind,
    note: note.trim(),
    ...(decision.kind === 'split' ? { provider_percent: decision.providerPercent } : {}),
  });
}
