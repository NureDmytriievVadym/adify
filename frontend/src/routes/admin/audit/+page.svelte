<script lang="ts">
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import {
    actionLabel,
    auditPageSize,
    changeSummary,
    fetchAuditLog,
    targetLabel,
    targetTypes,
    type AuditPage,
  } from '#lib/audit/api.ts';
  import type { LoadResult } from '#lib/catalog/request.ts';

  // FR-070, FR-103, FR-116: the administrator-only log of every moderator and administrator
  // action, newest first. Moderators get a 403 from the API and are refused here as well.

  let page = $state(1);
  let targetType = $state('');
  let loaded = $state<LoadResult<AuditPage> | null>(null);

  const accountId = $derived(session.account?.id);
  const isAdministrator = $derived(session.account?.role === 'administrator');
  const totalPages = $derived(
    loaded?.ok ? Math.max(1, Math.ceil(loaded.value.total / auditPageSize)) : 1,
  );

  $effect(() => {
    if (!accountId || !isAdministrator) return;
    const filters = { page: page, targetType: targetType || undefined };
    let current = true;
    loaded = null;
    void fetchAuditLog(filters).then((result) => {
      if (current) loaded = result;
    });
    return () => {
      current = false;
    };
  });

  function filterBy(value: string) {
    targetType = value;
    page = 1;
  }

  function showPage(next: number) {
    page = next;
  }

  const moment = (iso: string) =>
    new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' }).format(
      new Date(iso),
    );

  const shortId = (id: string) =>
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id)
      ? `${id.slice(0, 8)}…`
      : id;
</script>

<svelte:head><title>Audit log — Adify</title></svelte:head>

<div class="container page-content register-page audit-page">
  <div class="page-intro">
    <span class="eyebrow">ADMINISTRATION</span>
    <h1>Audit<br /><span>log.</span></h1>
    <p>
      Every moderation decision, setting change, and staff action, newest first. Entries are kept
      indefinitely and only an administrator can read them.
    </p>
  </div>

  {#if !session.account && session.restored}
    <section class="register-card">
      <p class="field-hint">Sign in as an administrator to open the audit log.</p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in <Icon name="arrow" /></a
      >
    </section>
  {:else if !session.account}
    <p class="field-hint" role="status">Loading…</p>
  {:else if !isAdministrator}
    <section class="register-card" role="alert" aria-labelledby="forbidden-title">
      <h2 id="forbidden-title" class="account-title">Administrators only</h2>
      <p class="field-hint">Only an administrator can read the audit log.</p>
      <a class="button button-outline register-submit" href="/account">Go to my account</a>
    </section>
  {:else if !loaded}
    <p class="field-hint" role="status">Loading the audit log…</p>
  {:else if !loaded.ok}
    <section class="register-card" role="alert">
      <h2 class="account-title">
        {loaded.reason === 'forbidden' ? 'Administrators only' : 'Something went wrong'}
      </h2>
      <p class="field-hint">{loaded.message}</p>
    </section>
  {:else}
    <section class="register-card audit-card" aria-labelledby="audit-table-title">
      <h2 id="audit-table-title" class="account-title">Recorded actions</h2>
      <div class="audit-filters">
        <label class="form-field">
          <span>Target</span>
          <select value={targetType} onchange={(event) => filterBy(event.currentTarget.value)}>
            <option value="">All targets</option>
            {#each targetTypes as type (type)}
              <option value={type}>{targetLabel(type)}</option>
            {/each}
          </select>
        </label>
        <p class="field-hint" role="status">
          {loaded.value.total}
          {loaded.value.total === 1 ? 'entry' : 'entries'}
        </p>
      </div>

      {#if loaded.value.items.length === 0}
        <p class="field-hint">No actions recorded for this filter yet.</p>
      {:else}
        <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Actor</th>
                <th scope="col">Action</th>
                <th scope="col">Target</th>
                <th scope="col">Change</th>
              </tr>
            </thead>
            <tbody>
              {#each loaded.value.items as entry (entry.id)}
                <tr>
                  <td class="audit-when">
                    <time datetime={entry.created_at}>{moment(entry.created_at)}</time>
                  </td>
                  <td>
                    <span class="audit-actor">{entry.actor.display_name}</span>
                    <span class="audit-role">{entry.actor.role}</span>
                  </td>
                  <td>{actionLabel(entry.action)}</td>
                  <td>
                    <span class="audit-target">{targetLabel(entry.target_type)}</span>
                    <span class="audit-target-id" title={entry.target_id}
                      >{shortId(entry.target_id)}</span
                    >
                  </td>
                  <td class="audit-change">{changeSummary(entry)}</td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>

        {#if totalPages > 1}
          <nav class="audit-pages" aria-label="Audit log pages">
            <button
              class="button button-outline button-small"
              type="button"
              disabled={page === 1}
              onclick={() => showPage(page - 1)}>Previous</button
            >
            <span>Page {page} of {totalPages}</span>
            <button
              class="button button-outline button-small"
              type="button"
              disabled={page === totalPages}
              onclick={() => showPage(page + 1)}>Next</button
            >
          </nav>
        {/if}
      {/if}
    </section>
  {/if}
</div>
