<script lang="ts">
  import { goto, invalidate } from '$app/navigation';
  import { page } from '$app/state';
  import { reportStatuses, reportsDependency } from '#lib/moderation/api.ts';
  import ReportPagination from '#lib/moderation/ReportPagination.svelte';
  import ReportPersonLink from '#lib/moderation/ReportPersonLink.svelte';
  import ReportStatusBadge from '#lib/moderation/ReportStatusBadge.svelte';
  import {
    label,
    reasons,
    reportDate,
    reportHref,
    targetLabel,
    targetTypes,
  } from '#lib/moderation/report-display.ts';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
  const results = $derived(data.reports);
  const statuses = $derived(results?.ok ? results.value.statuses : reportStatuses);

  function updateFilter(name: string, value: string) {
    const url = new URL(page.url.href);
    if (value) url.searchParams.set(name, value);
    else url.searchParams.delete(name);
    if (name === 'target' && value !== 'listing') url.searchParams.delete('target_id');
    url.searchParams.delete('page');
    void goto(url, { reset: false });
  }

  function showPage(nextPage: number) {
    const url = new URL(page.url.href);
    if (nextPage === 1) url.searchParams.delete('page');
    else url.searchParams.set('page', String(nextPage));
    void goto(url, { reset: false });
  }
</script>

<svelte:head>
  <title>Reports — Adify</title>
  <meta name="robots" content="noindex" />
</svelte:head>

<div class="container reports-page">
  <header class="reports-heading">
    <h1 id="reports-title">Reports{results?.ok ? ` (${results.value.total})` : ''}</h1>
  </header>

  {#if data.filters.target_id}
    <div class="report-scope">
      <span>Listing ID <code>{data.filters.target_id}</code></span>
      <button class="text-link" type="button" onclick={() => updateFilter('target_id', '')}
        >Clear listing filter</button
      >
    </div>
  {/if}

  <div class="report-filters" role="group" aria-label="Filter reports">
    <label class="form-field">
      <span>Target type</span>
      <select
        value={data.filters.target_type ?? ''}
        onchange={(event) => updateFilter('target', event.currentTarget.value)}
      >
        <option value="">All types</option>
        {#each targetTypes as type (type)}<option value={type}>{label(type)}</option>{/each}
      </select>
    </label>
    <label class="form-field">
      <span>Status</span>
      <select
        value={data.filters.status ?? ''}
        onchange={(event) => updateFilter('status', event.currentTarget.value)}
      >
        <option value="">All statuses</option>
        {#each statuses as status (status)}<option value={status}>{label(status)}</option>{/each}
      </select>
    </label>
    <label class="form-field">
      <span>Reason</span>
      <select
        value={data.filters.reason ?? ''}
        onchange={(event) => updateFilter('reason', event.currentTarget.value)}
      >
        <option value="">All reasons</option>
        {#each reasons as reason (reason)}<option value={reason}>{label(reason)}</option>{/each}
      </select>
    </label>
  </div>

  {#if !results}
    <p class="field-hint" role="status">Loading reports…</p>
  {:else if !results.ok}
    <p class="field-error" role="alert">{results.message}</p>
    <button
      class="button button-outline button-small"
      type="button"
      onclick={() => invalidate(reportsDependency)}>Retry</button
    >
  {:else}
    {#if !results.value.items.length}
      <p class="field-hint" role="status">No reports</p>
    {:else}
      <!-- svelte-ignore a11y_no_noninteractive_tabindex (The scroll area is keyboard accessible.) -->
      <div class="report-table" role="region" aria-labelledby="reports-title" tabindex="0">
        <table aria-labelledby="reports-title">
          <thead>
            <tr>
              <th scope="col">Report ID</th>
              <th scope="col">Reporter</th>
              <th scope="col">Target type</th>
              <th scope="col">Reported object</th>
              <th scope="col">Reported user</th>
              <th scope="col">Reason</th>
              <th scope="col">Created at</th>
              <th scope="col">Status</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            {#each results.value.items as report (report.id)}
              <tr>
                <td class="report-id" title={report.id}>{report.id}</td>
                <td><ReportPersonLink person={report.reporter} /></td>
                <td>{label(report.target_type)}</td>
                <td>
                  <span class="object" title={targetLabel(report)}>{targetLabel(report)}</span>
                  {#if report.target_removed}<span class="field-hint">Removed</span>{/if}
                </td>
                <td
                  ><ReportPersonLink
                    person={report.reported_user}
                    fallback={report.reported_user_id}
                  /></td
                >
                <td>{label(report.reason)}</td>
                <td><time datetime={report.created_at}>{reportDate(report.created_at)}</time></td>
                <td><ReportStatusBadge status={report.status} /></td>
                <td><a class="text-link" href={reportHref(report.id)}>View report</a></td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
    <ReportPagination page={data.page} total={results.value.total} onchange={showPage} />
  {/if}
</div>

<style>
  .report-scope {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 12px;
    margin-bottom: 12px;
    font-size: 13px;
    overflow-wrap: anywhere;
  }

  .report-filters {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(11rem, 100%), 1fr));
    gap: 8px 12px;
    max-width: 48rem;
    margin-bottom: 12px;
  }

  .report-filters .form-field {
    gap: 4px;
  }

  .report-filters select {
    min-height: 36px;
    padding: 7px 10px;
  }

  .report-table {
    max-block-size: min(66dvh, 40rem);
    overflow: auto;
    overscroll-behavior: contain;
    border: 1px solid var(--line);
  }

  table {
    width: 100%;
    min-width: 62rem;
    border-collapse: separate;
    border-spacing: 0;
    font-size: 13px;
  }

  th,
  td {
    padding: 8px 10px;
    border-bottom: 1px solid var(--line);
    text-align: left;
    vertical-align: middle;
  }

  th {
    position: sticky;
    inset-block-start: 0;
    z-index: 1;
    background: var(--surface);
    white-space: nowrap;
  }

  td:last-child,
  time {
    white-space: nowrap;
  }

  .report-id {
    min-width: 9rem;
    max-width: 10rem;
    overflow-wrap: anywhere;
    font-family: monospace;
  }

  .object {
    display: block;
    max-width: 13rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
</style>
