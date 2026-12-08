import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from '#lib/accounts/session.svelte.ts';
import type { ChatResult } from './api.ts';

export interface ChatMessage {
  id: string;
  author_id: string;
  text: string;
  created_at: string;
  attachments?: MessageAttachment[];
  unread?: boolean;
}

export interface MessageAttachment {
  id: string;
  filename: string;
  content_type: string;
  size: number;
}

const chatUrl = (chatId: string) => `${PUBLIC_API_BASE_URL}/api/v1/chats/${chatId}`;
const authorization = () => ({ Authorization: `Bearer ${session.accessToken}` });
export const messagesReadEvent = 'adify:messages-read';

export interface UnreadCount {
  count: number;
  by_chat?: Record<string, number>;
}

export async function fetchUnreadCount(signal: AbortSignal): Promise<UnreadCount | null> {
  try {
    const response = await fetch(chatUrl('unread-count'), {
      headers: authorization(),
      signal,
      cache: 'no-store',
    });
    if (!response.ok) return null;
    const summary = (await response.json()) as UnreadCount;
    return typeof summary?.count === 'number' ? summary : null;
  } catch {
    return null;
  }
}

export async function markMessagesRead(
  chatId: string,
  messageIds: string[],
  signal: AbortSignal,
): Promise<boolean> {
  try {
    const response = await fetch(`${chatUrl(chatId)}/read`, {
      method: 'POST',
      headers: { ...authorization(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ message_ids: messageIds }),
      signal,
    });
    return response.ok;
  } catch {
    return false;
  }
}

export async function sendMessage(
  chatId: string,
  text: string,
  files: File[],
): Promise<ChatResult<ChatMessage>> {
  const form = new FormData();
  form.set('text', text);
  for (const file of files) form.append('files', file);
  try {
    const url = `${chatUrl(chatId)}/messages`;
    const response = await fetch(files.length ? `${url}/with-attachments` : url, {
      method: 'POST',
      headers: files.length
        ? authorization()
        : { ...authorization(), 'Content-Type': 'application/json' },
      body: files.length ? form : JSON.stringify({ text }),
    });
    if (response.ok) return { ok: true, value: (await response.json()) as ChatMessage };
    const body = (await response.json().catch(() => null)) as {
      detail?: { msg?: string }[];
    } | null;
    return { ok: false, message: body?.detail?.[0]?.msg ?? 'Your message could not be sent.' };
  } catch {
    return { ok: false, message: 'Adify is unreachable. Try again in a moment.' };
  }
}

export async function fetchMessages(
  chatId: string,
  signal: AbortSignal,
): Promise<ChatMessage[] | null> {
  try {
    const response = await fetch(`${chatUrl(chatId)}/messages`, {
      headers: authorization(),
      signal,
      cache: 'no-store',
    });
    return response.ok ? ((await response.json()) as ChatMessage[]) : null;
  } catch {
    return null;
  }
}

export async function fetchAttachment(chatId: string, id: string, signal?: AbortSignal) {
  try {
    const response = await fetch(`${chatUrl(chatId)}/attachments/${id}`, {
      headers: authorization(),
      signal,
    });
    return response.ok ? await response.blob() : null;
  } catch {
    return null;
  }
}
