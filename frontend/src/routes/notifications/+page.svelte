<script lang="ts">
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import {
    fetchNotifications,
    formatWhen,
    type NotificationsResult,
  } from '#lib/notifications/api.ts';

  let result: NotificationsResult | null = $state(null);

  $effect(() => {
    if (!session.account) return;
    result = null;
    fetchNotifications().then((next) => (result = next));
  });

  const emailNote = {
    sent: 'Also sent by email',
    pending: 'Email on its way',
    failed: 'Email not delivered yet; we will try again',
    given_up: 'Email could not be delivered',
  };
</script>

<svelte:head><title>Notifications — Adify</title></svelte:head>

<div class="container page-content">
  <div class="page-intro">
    <span class="eyebrow">NOTIFICATIONS</span>
    <h1>What needs <span>your attention.</span></h1>
    <p>Events on your listings, orders, and reports. Each one is also sent to your email.</p>
  </div>

  {#if !session.account && session.restored}
    <p class="field-hint">Sign in to see your notifications.</p>
    <a class="button button-dark" href="/sign-in?next=%2Fnotifications"
      >Sign in <Icon name="arrow" /></a
    >
  {:else if !session.account || !result}
    <p class="field-hint" role="status">Loading your notifications…</p>
  {:else if !result.ok}
    <p class="form-alert" role="alert">{result.message}</p>
  {:else if result.value.length === 0}
    <p class="field-hint">No notifications yet. We will let you know when something happens.</p>
  {:else}
    <ul class="notification-list">
      {#each result.value as item (item.id)}
        <li class="notification">
          <span class="notification-icon" aria-hidden="true"><Icon name="bell" size={18} /></span>
          <div class="notification-text">
            <h2>{item.title}</h2>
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
</div>
