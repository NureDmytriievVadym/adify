<script lang="ts">
  import { onMount } from 'svelte';
  import type { ReportTarget } from '#lib/reports/api.ts';
  import { fetchReports } from './api.ts';
  import ReportPagination from './ReportPagination.svelte';
  import ReportPersonLink from './ReportPersonLink.svelte';
  import ReportStatusBadge from './ReportStatusBadge.svelte';
  import { label, reportDate, reportHref } from './report-display.ts';

  let {
    type,
    targetId,
    heading = 'Reports',
    currentReportId,
  }: {
    type: ReportTarget;
    targetId: string;
    heading?: string;
    currentReportId?: string;
  } = $props();
  const headingId = $props.id();
  let result = $state<Awaited<ReturnType<typeof fetchReports>> | null>(null);
  let page = $state(1);

  async function load(nextPage: number) {
    page = nextPage;
    result = null;
    result = await fetchReports({ target_type: type, target_id: targetId }, nextPage);
  }

  onMount(() => void load(1));
</script>

{#if !result && !currentReportId}
  <p class="field-hint" role="status">Loading reports…</p>
{:else if result && !result.ok}
  <p class="field-error" role="alert">{result.message}</p>
  <button class="button button-small button-outline" type="button" onclick={() => load(page)}
    >Retry</button
  >
{:else if result?.ok && (!currentReportId || result.value.total > 1)}
  <h2 id={headingId}>{heading} ({result.value.total})</h2>
  {#if result.value.total === 0}
    <p class="field-hint">No reports</p>
  {:else}
    <!-- svelte-ignore a11y_no_noninteractive_tabindex (The scroll area is keyboard accessible.) -->
    <div class="report-scroll" role="region" aria-labelledby={headingId} tabindex="0">
      <table aria-labelledby={headingId}>
        <thead>
          <tr>
            <th scope="col">Reporter</th>
            <th scope="col">Reason</th>
            <th scope="col">Date</th>
            <th scope="col">Status</th>
            <th scope="col">Action</th>
          </tr>
        </thead>
        <tbody>
          {#each result.value.items as report (report.id)}
            <tr class:current={report.id === currentReportId}>
              <td><ReportPersonLink person={report.reporter} /></td>
              <td>{label(report.reason)}</td>
              <td><time datetime={report.created_at}>{reportDate(report.created_at)}</time></td>
              <td><ReportStatusBadge status={report.status} /></td>
              <td>
                {#if report.id === currentReportId}
                  <span class="field-hint" aria-current="page">Current</span>
                {:else}
                  <a class="text-link" href={reportHref(report.id)}>View report</a>
                {/if}
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
    <ReportPagination {page} total={result.value.total} onchange={load} />
  {/if}
{/if}

<style>
  h2 {
    margin: 12px 0 8px;
    font-size: 16px;
  }

  .report-scroll {
    max-block-size: min(44dvh, 18rem);
    overflow: auto;
    overscroll-behavior: contain;
    border: 1px solid var(--line);
  }

  table {
    width: 100%;
    border-collapse: separate;
    border-spacing: 0;
    font-size: 13px;
  }

  th,
  td {
    padding: 7px 9px;
    border-bottom: 1px solid var(--line);
    text-align: left;
    overflow-wrap: anywhere;
  }

  th {
    position: sticky;
    inset-block-start: 0;
    background: var(--surface);
    z-index: 1;
  }

  .current {
    background: #e9e6e0;
  }

  td:last-child,
  time {
    white-space: nowrap;
  }
</style>
