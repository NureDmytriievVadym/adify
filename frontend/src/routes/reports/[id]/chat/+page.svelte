<script lang="ts">
  import ChatAttachment from '#lib/chats/ChatAttachment.svelte';
  import { fetchReportedAttachment } from '#lib/moderation/api.ts';
  import { reportDate, reportHref } from '#lib/moderation/report-display.ts';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
  let history = $state<HTMLDivElement>();
  const authorNames = $derived(
    new Map(
      data.chat?.ok
        ? data.chat.value.participants.map((person) => [person.id, person.display_name])
        : [],
    ),
  );

  $effect(() => {
    if (!history || !data.chat?.ok) return;
    const selected = history.querySelector('.reported-message');
    if (!selected) return;
    history.scrollTop +=
      selected.getBoundingClientRect().top -
      history.getBoundingClientRect().top -
      history.clientHeight / 3;
  });
</script>

<svelte:head>
  <title>Reported conversation — Adify</title>
  <meta name="robots" content="noindex" />
</svelte:head>

<div class="container reports-page">
  <a class="text-link reports-back" href={reportHref(data.reportId)}>Back to report</a>
  <header class="reports-heading">
    <h1 id="conversation-title">Reported conversation</h1>
    {#if data.chat?.ok}<p>{[...authorNames.values()].join(' and ')} · Read-only</p>{/if}
  </header>
  {#if !data.chat}
    <p class="field-hint" role="status">Loading conversation…</p>
  {:else if !data.chat.ok}
    <p class="field-error" role="alert">{data.chat.message}</p>
  {:else}
    {@const chat = data.chat.value}
    <!-- svelte-ignore a11y_no_noninteractive_tabindex (The scroll area is keyboard accessible.) -->
    <div
      class="history"
      role="region"
      aria-labelledby="conversation-title"
      tabindex="0"
      bind:this={history}
    >
      <ol>
        {#each chat.messages as message (message.id)}
          <li class:reported-message={message.id === chat.reported_message_id}>
            <div class="message-meta">
              <strong>{authorNames.get(message.author_id) ?? message.author_id}</strong>
              {#if message.id === chat.reported_message_id}
                <strong class="reported-label">Reported message</strong>
              {/if}
              <time datetime={message.created_at}>{reportDate(message.created_at)}</time>
            </div>
            {#if message.text}<p>{message.text}</p>{/if}
            {#each message.attachments ?? [] as attachment (attachment.id)}
              <ChatAttachment
                {attachment}
                fetchFile={(id, signal) => fetchReportedAttachment(data.reportId, id, signal)}
              />
            {/each}
          </li>
        {/each}
      </ol>
    </div>
  {/if}
</div>

<style>
  .history {
    max-block-size: min(68dvh, 42rem);
    overflow-y: auto;
    overscroll-behavior-y: contain;
    border: 1px solid var(--line);
  }

  ol {
    display: grid;
    gap: 8px;
    margin: 0;
    padding: 12px;
    list-style: none;
  }

  li {
    padding: 10px 12px;
    background: var(--surface);
    border-inline-start: 3px solid transparent;
    overflow-wrap: anywhere;
  }

  .reported-message {
    background: #fff2dd;
    border-inline-start-color: #8a4a00;
  }

  .message-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 12px;
  }

  .reported-label {
    color: #7a4100;
  }

  time {
    margin-inline-start: auto;
    color: var(--muted);
    font-size: 13px;
  }

  li p {
    margin: 6px 0 0;
    white-space: pre-wrap;
  }
</style>
