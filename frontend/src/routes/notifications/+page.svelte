<script lang="ts">
  import { invalidate } from '$app/navigation';
  import { session } from '#lib/accounts/session.svelte.ts';
  import Icon from '#lib/components/Icon.svelte';
  import {
    formatWhen,
    markNotificationRead,
    notificationReadEvent,
    notificationsDependency,
  } from '#lib/notifications/api.ts';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
  const owned = $derived(data.loaded?.accountId === session.account?.id ? data.loaded : null);
  const result = $derived(owned?.value);
  const reports = $derived(result?.reports);
  const general = $derived(result?.general);
  const formatDate = new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
  const emailNote = {
    sent: 'Also sent by email',
    pending: 'Email on its way',
    failed: 'Email not delivered yet; we will try again',
    given_up: 'Email could not be delivered',
  };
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
    <a class="button button-dark button-small" href="/sign-in?next=%2Fnotifications">Sign in</a>
  {:else}
    {#if reports !== undefined}
      <section aria-labelledby="report-updates-title">
        <h2 id="report-updates-title">Report updates</h2>
        {#if reports === null}
          <p class="form-alert" role="alert">Report updates could not be loaded.</p>
        {:else}
          {#if readError}<p class="field-error" role="alert">{readError}</p>{/if}
          {#if !reports.items.length}
            <p class="field-hint">No report updates yet.</p>
          {:else}
            <ul class="report-notices">
              {#each reports.items as notice (notice.report_id)}
                {@const unread = !notice.read_at && !locallyRead.includes(notice.report_id)}
                <li class:unread>
                  <div class="notice-heading">
                    <h3>{notice.title}</h3>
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
          {#if data.pageNumber > 1 || reports.hasNext}
            <nav class="notice-footer" aria-label="Notifications pagination">
              {#if data.pageNumber > 1}
                <a
                  class="button button-outline button-small"
                  href={`/notifications?page=${data.pageNumber - 1}`}>Previous</a
                >
              {/if}
              <span class="field-hint">Page {data.pageNumber}</span>
              {#if reports.hasNext}
                <a
                  class="button button-outline button-small"
                  href={`/notifications?page=${data.pageNumber + 1}`}>Next</a
                >
              {/if}
            </nav>
          {/if}
        {/if}
      </section>
    {/if}

    {#if general}
      <section aria-labelledby="general-notifications-title">
        <h2 id="general-notifications-title">Other notifications</h2>
        {#if !general.ok}
          <p class="form-alert" role="alert">{general.message}</p>
        {:else if general.value.length === 0}
          <p class="field-hint">No notifications yet.</p>
        {:else}
          <ul class="notification-list">
            {#each general.value as item (item.id)}
              <li class="notification">
                <span class="notification-icon" aria-hidden="true"
                  ><Icon name="bell" size={18} /></span
                >
                <div class="notification-text">
                  <h3>{item.title}</h3>
                  <p class="notification-body">{item.body}</p>
                  <p class="notification-meta">
                    <time datetime={item.created_at}>{formatWhen(item.created_at)}</time>
                    · {emailNote[item.email_status]}
                  </p>
                </div>
                {#if item.link}
                  <a class="text-link notification-open" href={item.link}
                    >Open <Icon name="arrow" size={16} /></a
                  >
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      </section>
    {/if}

    {#if reports === null || general?.ok === false}
      <button
        class="button button-outline button-small"
        type="button"
        onclick={() => invalidate(notificationsDependency)}>Retry</button
      >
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

  section + section {
    margin-top: 24px;
  }

  h2 {
    margin: 0 0 10px;
    font-size: 20px;
  }

  h3 {
    margin: 0;
    font-size: 16px;
  }

  .report-notices {
    display: grid;
    gap: 8px;
    padding: 0;
    margin: 0 0 12px;
    list-style: none;
  }

  .report-notices > li {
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

  .report-notices > li > p {
    margin: 6px 0 10px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  code {
    overflow-wrap: anywhere;
  }
</style>
