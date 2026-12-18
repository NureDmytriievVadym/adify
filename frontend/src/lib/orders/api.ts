import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { fetchPrivateFile } from '#lib/files/private.ts';
import { session } from '#lib/accounts/session.svelte.ts';
import type { PlacementPreset } from '#lib/catalog/categories.svelte.ts';
import { formatSize, type ListingType, type Spec } from '#lib/listings/api.ts';
import { formatUah } from '#lib/listings/catalog.ts';

export type OrderStatus =
  | 'awaiting_payment'
  | 'paid'
  | 'in_progress'
  | 'in_review'
  | 'disputed'
  | 'done'
  | 'canceled'
  | 'rejected';

interface Party {
  id: string;
  public_slug?: string | null;
  display_name: string;
  role: 'customer' | 'provider';
}

export interface Stage {
  id: string;
  title: string;
  deadline: string | null;
  completed_at: string | null;
  completed_by: Party | null;
}

export interface EvidenceFile {
  id: string;
  filename: string;
  content_type: string;
  size: number;
  url: string;
  created_at: string;
}

export interface Evidence {
  id: string;
  author: Party;
  note: string | null;
  files: EvidenceFile[];
  created_at: string;
}

// FR-123: one line of a validation report.
export interface CreativeCheck {
  name: string;
  label: string;
  passed: boolean;
  actual: string;
  allowed: string;
}

export interface Creative {
  id: string;
  version: number;
  text: string | null;
  filename: string | null;
  content_type: string | null;
  size: number | null;
  width: number | null;
  height: number | null;
  duration_seconds: number | null;
  report: CreativeCheck[];
  url: string | null;
  created_at: string;
  // ADY-064: set once a replacement both participants agreed on superseded this version.
  replaced_at: string | null;
  replaced_by_version: number | null;
}

// ADY-064: the customer proposes a new creative for one in effect; the provider must agree.
export interface CreativeReplacement {
  id: string;
  creative_id: string;
  creative_version: number;
  reason: string | null;
  text: string | null;
  filename: string | null;
  content_type: string | null;
  size: number | null;
  width: number | null;
  height: number | null;
  duration_seconds: number | null;
  report: CreativeCheck[];
  url: string | null;
  status: 'pending' | 'agreed' | 'declined' | 'withdrawn';
  requested_by: Party;
  requested_at: string;
  answered_by: Party | null;
  answered_at: string | null;
  // When both participants had agreed and the replacement took effect.
  agreed_at: string | null;
  new_version: number | null;
}

export interface CreativeUpload {
  // The creative was stored only if every check passed.
  accepted: boolean;
  report: CreativeCheck[];
  order: Order;
}

// ADY-024 (FR-045): a proposal to change the agreed price and its answer. An accepted one is a
// line of the price history.
export interface PriceChange {
  id: string;
  old_price_uah: string;
  new_price_uah: string;
  status: 'pending' | 'accepted' | 'declined' | 'withdrawn' | 'closed';
  proposed_by: Party;
  proposed_at: string;
  answered_by: Party | null;
  answered_at: string | null;
  // What the provider would receive at the new price, with the order's commission.
  provider_payout_uah: string;
  // Set on acceptance: the difference the customer then had to pay, and what Mono refunded.
  amount_due_uah: string | null;
  refunded_uah: string | null;
}

export interface Order {
  id: string;
  status: OrderStatus;
  details: string;
  price_uah: string;
  // FR-045: awaiting the initial amount or the difference after an accepted increase, and the
  // state the order returns to once the difference is paid.
  payment_context: 'initial' | 'additional';
  payment_return_status: OrderStatus | null;
  additional_amount_due: string | null;
  // What the customer pays now, if anything.
  amount_due_uah: string | null;
  // ADY-024: proposals oldest first; whether the viewer may propose now, and why nobody can.
  price_changes: PriceChange[];
  price_change_allowed: boolean;
  price_change_blocker: string | null;
  // FR-113: the commission fixed when the order was created, and what it means in UAH.
  commission_percent: string;
  platform_fee_uah: string;
  provider_payout_uah: string;
  deadline: string | null;
  stages: Stage[];
  evidence: Evidence[];
  requirements: {
    listing_type: ListingType;
    category: string;
    has_requirements: boolean;
    specs: Spec[];
    requires_creatives: boolean;
    preset?: PlacementPreset | null;
  };
  // FR-120: creatives that passed validation, and whether the viewer may add more.
  creatives: Creative[];
  creative_upload_allowed: boolean;
  // ADY-064: replacement requests, oldest first; whether the viewer can request one now, and
  // why nobody can (a dispute).
  creative_replacements: CreativeReplacement[];
  creative_replacement_allowed: boolean;
  creative_replacement_blocker: string | null;
  listing: { id: string; title: string; type: ListingType };
  // FR-126: the customer's https link and the UTM tracking link the API builds from it.
  destination_url: string | null;
  tracking_url: string | null;
  // Only the customer can change it, and not while the order is disputed or has ended.
  destination_editable: boolean;
  chat_id: string | null;
  is_listing_owner: boolean;
  customer: Party;
  provider: Party;
  created_at: string;
  paid_at: string | null;
  // FR-132: a paid order not started by then is canceled and the hold released.
  start_deadline: string | null;
  work_started_at: string | null;
  // FR-124: why Start work is unavailable, such as "No validated creative".
  work_start_blocker: string | null;
  canceled_at: string | null;
  // ADY-056: no_validated_creative is a start timeout while a required creative was missing.
  cancel_reason:
    | 'start_timeout'
    | 'unpaid_timeout'
    | 'no_validated_creative'
    | 'customer_canceled'
    | 'provider_rejected'
    | null;
  // FR-040–FR-044: the latest submission, acceptance, and change requests, oldest first.
  review_started_at: string | null;
  completed_at: string | null;
  // FR-094: the payout of a done order, sent to its provider only.
  payout: Payout | null;
  // FR-099 (ADY-033): a monobank chargeback is open; the funds are frozen, the payout on hold.
  funds_frozen: boolean;
  change_requests: ChangeRequest[];
  // FR-054: a moderator's decision on the dispute, and what of the price it returns to the
  // customer (ADY-032); the provider keeps the rest before the platform fee.
  dispute_outcome: DisputeOutcome | null;
  dispute_refund_uah: string | null;
  // FR-096–FR-098 (ADY-029): money returned to the customer's card, oldest first.
  refunds: Refund[];
}

// FR-054 (ADY-029, ADY-032): how a moderator ended a dispute; each makes the order done.
export type DisputeOutcome = 'full_release' | 'full_refund' | 'split';

// ADY-029: a released hold (nothing was charged) or a refund of money Mono charged.
export interface Refund {
  id: string;
  kind: 'hold_release' | 'charge_refund';
  status: 'pending' | 'succeeded' | 'failed';
  // ADY-024: price_change is a lower agreed price (a partial refund or a released hold).
  reason: 'order_ended' | 'late_payment' | 'dispute_refund' | 'price_change';
  amount_uah: string;
  // The masked card Mono returns the money to; only the customer sees it.
  card: string | null;
  failure_reason: string | null;
  created_at: string;
  completed_at: string | null;
}

// FR-057, FR-094 (ADY-028): the price less the platform fee, due 1–2 business days after done.
export interface Payout {
  status: 'awaiting_iban' | 'scheduled' | 'frozen';
  amount_uah: string;
  platform_fee_uah: string;
  commission_percent: string;
  // Masked: the first four and the last four characters.
  iban: string | null;
  scheduled_for: string | null;
  created_at: string;
}

export interface ChangeRequest {
  id: string;
  message: string;
  status: 'pending' | 'agreed' | 'declined' | 'withdrawn';
  created_at: string;
  answered_at: string | null;
}

// Mono invoice statuses as the API reports them (FR-038).
export type PaymentStatus =
  'created' | 'processing' | 'hold' | 'success' | 'failure' | 'reversed' | 'expired';

export interface Payment {
  status: PaymentStatus;
  amount_uah: string;
  page_url: string | null;
  failure_reason: string | null;
  created_at: string;
}

export interface StageInput {
  title: string;
  deadline: string;
}

export interface OrderInput {
  details: string;
  price: string;
  deadline: string;
  stages: StageInput[];
}

export type OrderResult<T> = { ok: true; value: T } | { ok: false; message: string };

export const statusLabel: Record<OrderStatus, string> = {
  awaiting_payment: 'Awaiting payment',
  paid: 'Paid',
  in_progress: 'In progress',
  in_review: 'In review',
  disputed: 'Disputed',
  done: 'Done',
  canceled: 'Canceled',
  rejected: 'Rejected',
};

// Deadlines are calendar days, so they are shown without a time-zone shift.
export const formatDay = (day: string) =>
  new Intl.DateTimeFormat('en-US', { day: 'numeric', month: 'long', year: 'numeric' }).format(
    new Date(`${day}T00:00:00`),
  );

export async function request<T>(
  path: string,
  body?: object | FormData,
  method = body ? 'POST' : 'GET',
  fetchRequest: typeof fetch = fetch,
): Promise<OrderResult<T>> {
  const isForm = body instanceof FormData;
  try {
    const response = await fetchRequest(`${PUBLIC_API_BASE_URL}/api/v1${path}`, {
      method,
      headers: {
        Authorization: `Bearer ${session.accessToken}`,
        ...(body && !isForm ? { 'Content-Type': 'application/json' } : {}),
      },
      body: isForm ? body : body ? JSON.stringify(body) : undefined,
    });
    if (response.ok) return { ok: true, value: (await response.json()) as T };
    const data = (await response.json().catch(() => null)) as {
      detail?: { msg?: string }[];
    } | null;
    const message = data?.detail?.[0]?.msg?.replace(/^Value error, /, '');
    return { ok: false, message: message ?? 'The order could not be saved.' };
  } catch {
    return { ok: false, message: 'Adify is unreachable. Try again in a moment.' };
  }
}

export const fetchChatOrders = (chatId: string, fetchRequest: typeof fetch = fetch) =>
  request<Order[]>(`/chats/${chatId}/orders`, undefined, undefined, fetchRequest);
export const fetchOrder = (id: string, fetchRequest: typeof fetch = fetch) =>
  request<Order>(`/orders/${id}`, undefined, undefined, fetchRequest);

// FR-038: the API answers with Mono's payment page; an open invoice is reused.
export const startPayment = (orderId: string) => request<Payment>(`/orders/${orderId}/payment`, {});
// Reading the payment also syncs it from Mono, so it works where webhooks cannot arrive.
export const fetchPayment = (orderId: string, fetchRequest: typeof fetch = fetch) =>
  request<Payment>(`/orders/${orderId}/payment`, undefined, undefined, fetchRequest);
// FR-039: the provider starts a paid order; Mono charges the held funds.
export const startWork = (orderId: string) => request<Order>(`/orders/${orderId}/start`, {});
// FR-046, FR-047: before work starts the customer cancels or the provider rejects; Mono
// releases any held funds.
export const cancelOrder = (orderId: string) => request<Order>(`/orders/${orderId}/cancel`, {});
export const rejectOrder = (orderId: string) => request<Order>(`/orders/${orderId}/reject`, {});

// FR-040–FR-044: review of the submitted work.
// FR-127: the provider may add the URL where the ad was published; the API checks it.
export const submitForReview = (orderId: string, publicationUrl = '') =>
  request<Order>(
    `/orders/${orderId}/review`,
    publicationUrl.trim() ? { publication_url: publicationUrl.trim() } : {},
  );
export const acceptWork = (orderId: string) => request<Order>(`/orders/${orderId}/accept`, {});
export const requestChanges = (orderId: string, message: string) =>
  request<Order>(`/orders/${orderId}/change-requests`, { message: message.trim() });
export const answerChangeRequest = (orderId: string, requestId: string, agree: boolean) =>
  request<Order>(
    `/orders/${orderId}/change-requests/${requestId}/${agree ? 'agree' : 'decline'}`,
    {},
  );

// ADY-024 (FR-045): either participant proposes a price; the other accepts or declines it, and
// the proposer can withdraw it while it waits.
export const proposePriceChange = (orderId: string, price: string) =>
  request<Order>(`/orders/${orderId}/price-changes`, { price_uah: price.trim() });
export const answerPriceChange = (
  orderId: string,
  changeId: string,
  verb: 'accept' | 'decline' | 'withdraw',
) => request<Order>(`/orders/${orderId}/price-changes/${changeId}/${verb}`, {});

// Mirrors the API rules: a positive UAH amount with at most two decimals, not the current one.
export function validatePrice(value: string, current: string): string | null {
  const text = value.trim();
  const price = Number(text);
  if (!text || !Number.isFinite(price) || price <= 0) return 'Enter the new price in UAH.';
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return 'Use at most two decimals, for example 3500.50.';
  if (price > 99_999_999.99) return 'The price can be at most 99,999,999.99 UAH.';
  if (price === Number(current)) return 'Propose a price different from the agreed one.';
  return null;
}

// What accepting a proposal does to the money, so the confirmation can say it (FR-045).
export function priceChangeEffect(order: Order, change: PriceChange): string {
  const next = Number(change.new_price_uah);
  const difference = next - Number(change.old_price_uah);
  const additional = order.payment_context === 'additional';
  if (order.status === 'awaiting_payment' && !additional)
    return `The customer will pay ${formatUah(next)} instead of ${formatUah(Number(order.price_uah))}.`;
  const returnTo = statusLabel[order.payment_return_status ?? order.status].toLowerCase();
  if (difference > 0) {
    const due = difference + (additional ? Number(order.additional_amount_due ?? 0) : 0);
    return `The order waits for the customer to pay the difference of ${formatUah(due)} through Mono, then returns to “${returnTo}”.`;
  }
  if (additional)
    return 'What the customer still owes is counted again from the new price; if nothing is left to pay, the order returns to its state.';
  if (order.work_started_at)
    return `Mono refunds ${formatUah(-difference)} of the charge to the customer.`;
  return `When work starts, Mono charges ${formatUah(next)} and releases the rest of the held funds.`;
}

// FR-126: only https links of up to 2,048 characters; an empty value removes the link.
export const MAX_DESTINATION_LENGTH = 2048;

export function validateDestination(value: string): string | null {
  const link = value.trim();
  if (!link) return null;
  if (link.length > MAX_DESTINATION_LENGTH) return 'The link can be at most 2,048 characters long.';
  if (!/^https:\/\//i.test(link)) return 'Enter a link that starts with https://.';
  let url: URL;
  try {
    url = new URL(link);
  } catch {
    return 'Enter a valid link, for example https://example.com/page.';
  }
  if (/\s/.test(link) || !url.hostname || url.username || url.password)
    return 'Enter a valid link, for example https://example.com/page.';
  return null;
}

export const setDestinationLink = (orderId: string, link: string) =>
  request<Order>(
    `/orders/${orderId}/destination-link`,
    { destination_url: link.trim() || null },
    'PUT',
  );

// FR-037: either participant can add stages and mark them complete while work is active.
export const addStage = (orderId: string, title: string, deadline: string) =>
  request<Order>(`/orders/${orderId}/stages`, {
    title: title.trim(),
    deadline: deadline || null,
  });
export const completeStage = (orderId: string, stageId: string) =>
  request<Order>(`/orders/${orderId}/stages/${stageId}/complete`, {});
export const reopenStage = (orderId: string, stageId: string) =>
  request<Order>(`/orders/${orderId}/stages/${stageId}/reopen`, {});

// FR-041: text, files, or both as one evidence submission.
export function addEvidence(orderId: string, note: string, files: File[]) {
  const form = new FormData();
  if (note.trim()) form.set('note', note.trim());
  for (const file of files) form.append('files', file);
  return request<Order>(`/orders/${orderId}/evidence`, form);
}

// FR-120, FR-121: a file, a text, or both; the answer is the validation report.
export function uploadCreative(orderId: string, file: File | null, text: string) {
  const form = new FormData();
  if (file) form.set('file', file);
  if (text.trim()) form.set('text', text.trim());
  return request<CreativeUpload>(`/orders/${orderId}/creatives`, form);
}

// ADY-064: a proposal for a creative in effect, checked like an upload; it is kept only if
// it passes, and replaces nothing until the provider agrees.
export function requestCreativeReplacement(
  orderId: string,
  creativeId: string,
  file: File | null,
  text: string,
  reason: string,
) {
  const form = new FormData();
  form.set('creative_id', creativeId);
  if (file) form.set('file', file);
  if (text.trim()) form.set('text', text.trim());
  if (reason.trim()) form.set('reason', reason.trim());
  return request<CreativeUpload>(`/orders/${orderId}/creative-replacements`, form);
}

export const answerCreativeReplacement = (orderId: string, replacementId: string, agree: boolean) =>
  request<Order>(
    `/orders/${orderId}/creative-replacements/${replacementId}/${agree ? 'agree' : 'decline'}`,
    {},
  );

/** Order files require the bearer token, so a plain anchor cannot open them. */
export async function downloadOrderFile(file: {
  url: string;
  filename: string;
}): Promise<OrderResult<null>> {
  try {
    const blob = await fetchPrivateFile(`${PUBLIC_API_BASE_URL}${file.url}`);
    if (!blob) return { ok: false, message: 'The file could not be downloaded.' };
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = file.filename;
    anchor.click();
    URL.revokeObjectURL(url);
    return { ok: true, value: null };
  } catch {
    return { ok: false, message: 'Adify is unreachable. Try again in a moment.' };
  }
}

// The measured size, dimensions, and duration of a creative or a proposed replacement.
export function creativeMeasure(item: {
  size: number | null;
  width: number | null;
  height: number | null;
  duration_seconds: number | null;
}) {
  return [
    item.size === null ? null : formatSize(item.size),
    item.width ? `${item.width}×${item.height} px` : null,
    item.duration_seconds ? `${item.duration_seconds} s` : null,
  ]
    .filter(Boolean)
    .join(' · ');
}

// Times such as the start deadline are shown in the viewer's own zone.
export const formatMoment = (moment: string) =>
  new Intl.DateTimeFormat('en-US', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  }).format(new Date(moment));

// FR-033, FR-037: mirrors the API rules so most mistakes are explained before sending.
export function validateOrder(input: OrderInput): string | null {
  const today = new Date().toISOString().slice(0, 10);
  if (!input.details.trim()) return 'Describe what the order includes.';
  const price = Number(input.price);
  if (!input.price.trim() || !Number.isFinite(price) || price <= 0)
    return 'Enter the agreed price in UAH.';
  if (input.deadline && input.deadline < today) return 'The order deadline cannot be in the past.';
  for (const stage of input.stages) {
    if (!stage.title.trim()) return 'Give every stage a name, or remove the empty one.';
    if (stage.deadline && stage.deadline < today)
      return `The deadline of “${stage.title}” cannot be in the past.`;
    if (input.deadline && stage.deadline && stage.deadline > input.deadline)
      return `The deadline of “${stage.title}” is later than the order deadline.`;
  }
  return null;
}

export const createOrder = (chatId: string, input: OrderInput) =>
  request<Order>(`/chats/${chatId}/orders`, {
    details: input.details.trim(),
    price_uah: input.price.trim(),
    deadline: input.deadline || null,
    stages: input.stages.map((stage) => ({
      title: stage.title.trim(),
      deadline: stage.deadline || null,
    })),
  });
