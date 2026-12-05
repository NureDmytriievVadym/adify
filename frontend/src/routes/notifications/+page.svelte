<script lang="ts">
  import { invalidate } from '$app/navigation';
  import { session } from '#lib/accounts/session.svelte.ts';
  import {
    markNotificationRead,
    notificationReadEvent,
    notificationsDependency,
  } from '#lib/notifications/api.ts';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
  const owned = $derived(data.loaded?.accountId === session.account?.id ? data.loaded : null);
  const result = $derived(owned?.value);
  const formatDate = new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
  let pending = $state<string | null>(null);
  let readError = $state('');
  let locallyRead = $state<string[]>([]);

  async function markRead(reportId: string) {
    pending = reportId;
    readError = '';
    try {
      if (await markNotificationRead(reportId)) {
        locallyRead = [...locallyRead, reportId];
        window.dispatchEvent(new Event(notificationReadEvent));
        await invalidate(notificationsDependency);
      } else {
        readError = 'The notification could not be marked as read. Please try again.';
      }
    } finally {
      pending = null;
    }
  }
</script>

<svelte:head>
  <title>Notifications — Adify</title>
  <meta name="robots" content="noindex" />
</svelte:head>

<div class="container notifications-page">
  <h1>Notifications</h1>
  {#if !session.restored || (session.account && !owned)}
    <p class="field-hint" role="status">Loading notifications…</p>
  {:else if !session.account}
    <p>Sign in to see your notifications.</p>
    <a class="button button-dark button-small" href="/sign-in?next=/notifications">Sign in</a>
  {:else if !result}
    <p class="form-alert" role="alert">Notifications could not be loaded.</p>
    <button
      class="button button-outline button-small"
      type="button"
      onclick={() => invalidate(notificationsDependency)}>Retry</button
    >
  {:else}
    {#if readError}<p class="field-error" role="alert">{readError}</p>{/if}
    {#if !result.items.length}
      <p class="field-hint">No notifications.</p>
    {:else}
      <ul>
        {#each result.items as notice (notice.report_id)}
          {@const unread = !notice.read_at && !locallyRead.includes(notice.report_id)}
          <li class:unread>
            <div class="notice-heading">
              <h2>{notice.title}</h2>
              {#if unread}<span class="field-hint">Unread</span>{/if}
            </div>
            <p>{notice.message}</p>
            <div class="notice-footer">
              <time class="field-hint" datetime={notice.created_at}
                >{formatDate.format(new Date(notice.created_at))}</time
              >
              <span class="field-hint">Report ID <code>{notice.report_id}</code></span>
              {#if unread}
                <button
                  class="button button-outline button-small"
                  type="button"
                  disabled={pending !== null}
                  onclick={() => markRead(notice.report_id)}>Mark as read</button
                >
              {/if}
            </div>
          </li>
        {/each}
      </ul>
    {/if}
    {#if data.pageNumber > 1 || result.hasNext}
      <nav class="notice-footer" aria-label="Notifications pagination">
        {#if data.pageNumber > 1}
          <a
            class="button button-outline button-small"
            href={`/notifications?page=${data.pageNumber - 1}`}>Previous</a
          >
        {/if}
        <span class="field-hint">Page {data.pageNumber}</span>
        {#if result.hasNext}
          <a
            class="button button-outline button-small"
            href={`/notifications?page=${data.pageNumber + 1}`}>Next</a
          >
        {/if}
      </nav>
    {/if}
  {/if}
</div>

<style>
  .notifications-page {
    padding-block: 22px 36px;
  }

  h1 {
    margin: 0 0 14px;
    font-size: clamp(25px, 3vw, 34px);
    line-height: 1.15;
    letter-spacing: -0.03em;
  }

  h2 {
    margin: 0;
    font-size: 16px;
  }

  ul {
    display: grid;
    gap: 8px;
    padding: 0;
    margin: 0 0 12px;
    list-style: none;
  }

  li {
    padding: 12px 16px;
    border: 1px solid var(--line);
    background: #fff;
  }

  .unread {
    border-inline-start: 3px solid var(--accent);
  }

  .notice-heading,
  .notice-footer {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 6px 12px;
  }

  li > p {
    margin: 6px 0 10px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  code {
    overflow-wrap: anywhere;
  }
</style>
