import { request, type EvidenceFile, type Order } from './api.ts';

export interface Dispute {
  id: string;
  opened_by: Order['customer'];
  explanation: string;
  files: EvidenceFile[];
  created_at: string;
  // ADY-029: when a moderator decided and why; the outcome is on the order.
  resolved_at: string | null;
  resolution_note: string | null;
}

export const EXPLANATION_LIMIT = 2000;
export const MAX_FILES = 5;
export const MAX_FILE_BYTES = 10 * 1024 * 1024;

// Mirrors the API rules so most mistakes are explained before sending.
export function validateDispute(explanation: string, files: File[]): string | null {
  if (!explanation.trim()) return 'Explain what went wrong.';
  if (files.length > MAX_FILES) return `Attach at most ${MAX_FILES} files.`;
  if (files.some((file) => file.size > MAX_FILE_BYTES)) return 'Each file can be at most 10 MB.';
  return null;
}

export const fetchDispute = (orderId: string) => request<Dispute>(`/orders/${orderId}/dispute`);

// FR-052: a text explanation and, optionally, evidence files.
export function openDispute(orderId: string, explanation: string, files: File[]) {
  const form = new FormData();
  form.set('explanation', explanation.trim());
  for (const file of files) form.append('files', file);
  return request<Dispute>(`/orders/${orderId}/dispute`, form);
}
