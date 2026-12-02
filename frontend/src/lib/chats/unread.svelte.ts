import type { UnreadCount } from './messages.ts';

export const unreadChats = $state<{ summary: UnreadCount | null }>({ summary: null });
