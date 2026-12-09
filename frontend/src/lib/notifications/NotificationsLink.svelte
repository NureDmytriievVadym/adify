<script lang="ts">
  import { page } from '$app/state';
  import { onMount } from 'svelte';
  import UnreadBadge from '#lib/chats/UnreadBadge.svelte';
  import { fetchUnreadNotifications, notificationReadEvent } from './api.ts';

  let count = $state(0);

  onMount(() => {
    let activeRequest: AbortController | undefined;
    async function refresh() {
      if (document.hidden) return;
      activeRequest?.abort();
      const request = (activeRequest = new AbortController());
      const latest = await fetchUnreadNotifications(request.signal);
      if (!request.signal.aborted && latest !== null) count = latest;
    }

    void refresh();
    const timer = setInterval(refresh, 15000);
    document.addEventListener('visibilitychange', refresh);
    window.addEventListener(notificationReadEvent, refresh);
    return () => {
      activeRequest?.abort();
      clearInterval(timer);
      document.removeEventListener('visibilitychange', refresh);
      window.removeEventListener(notificationReadEvent, refresh);
    };
  });
</script>

<a
  class="sign-in-link notifications-link"
  href="/notifications"
  aria-current={page.url.pathname === '/notifications' ? 'page' : undefined}
  aria-label={count > 0 ? `Notifications, ${count} unread` : undefined}
>
  Notifications
  <UnreadBadge {count} />
</a>

<style>
  .notifications-link {
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }
</style>
