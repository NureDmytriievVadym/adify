<script lang="ts">
  import Icon from '#lib/components/Icon.svelte';
  import ReportIdentifier from '#lib/moderation/ReportIdentifier.svelte';
  import ReportList from '#lib/moderation/ReportList.svelte';
  import ReportPersonLink from '#lib/moderation/ReportPersonLink.svelte';
  import ReportActions from '#lib/moderation/ReportActions.svelte';
  import ReportRemoval from '#lib/moderation/ReportRemoval.svelte';
  import ReportStatusBadge from '#lib/moderation/ReportStatusBadge.svelte';
  import { label, reportDate, targetHref, targetLabel } from '#lib/moderation/report-display.ts';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
</script>

<svelte:head>
  <title>View report — Adify</title>
  <meta name="robots" content="noindex" />
</svelte:head>

<div class="container reports-page">
  <a class="text-link reports-back back-to-reports" href="/reports">
    <span class="back-arrow"><Icon name="arrow" size={16} /></span>
    Back to reports
  </a>
  {#if !data.report}
    <p class="field-hint" role="status">Loading report…</p>
  {:else if !data.report.ok}
    <p class="field-error" role="alert">{data.report.message}</p>
  {:else}
    {@const report = data.report.value}
    {@const link = targetHref(report)}
    <header class="reports-heading">
      <h1>Report</h1>
      <p><ReportIdentifier value={report.id} label="report ID" /></p>
    </header>
    <div class="report-detail">
      <section class="report-card" aria-labelledby="violation-title">
        <h2 id="violation-title">Reported violation</h2>
        <dl>
          <div>
            <dt>Reporter</dt>
            <dd>
              <ReportPersonLink person={report.reporter} />
              <span class="person-role"> · {label(report.reporter.role)}</span>
            </dd>
          </div>
          <div>
            <dt>Reason</dt>
            <dd>{label(report.reason)}</dd>
          </div>
          <div>
            <dt>Created at</dt>
            <dd><time datetime={report.created_at}>{reportDate(report.created_at)}</time></dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd aria-live="polite">
              <ReportStatusBadge status={report.status} />
            </dd>
          </div>
        </dl>
        <h3>Description</h3>
        <p class="report-text">{report.description}</p>
        {#if report.dismissal_reason}
          <h3>Dismissal reason</h3>
          <p class="report-text">{report.dismissal_reason}</p>
        {/if}
        {#if report.status === 'resolved' && report.resolution_details}
          <h3>Resolution details</h3>
          <p class="report-text">{report.resolution_details}</p>
        {/if}
        {#key report.id}<ReportActions {report} />{/key}
      </section>

      <section class="report-card" aria-labelledby="object-title">
        <h2 id="object-title">Reported object</h2>
        <dl>
          <div>
            <dt>Target type</dt>
            <dd>{label(report.target_type)}</dd>
          </div>
          <div>
            <dt>Object ID</dt>
            <dd><ReportIdentifier value={report.target_id} label="object ID" /></dd>
          </div>
          <div>
            <dt>Reported user</dt>
            <dd>
              <ReportPersonLink person={report.reported_user} fallback={report.reported_user_id} />
              {#if report.reported_user}<span class="person-role">
                  · {label(report.reported_user.role)}</span
                >{/if}
            </dd>
          </div>
          {#if report.review_rating !== null}
            <div>
              <dt>Rating</dt>
              <dd>{report.review_rating}/5</dd>
            </div>
          {/if}
          {#if report.target_removed}
            <div>
              <dt>Object status</dt>
              <dd class="removed">Removed</dd>
            </div>
          {/if}
        </dl>
        {#if report.target_type !== 'account'}
          <h3>Reported content</h3>
          <p class="report-text">
            {report.target_text?.trim() ||
              (report.target_type === 'review' ? 'No written comment' : targetLabel(report))}
          </p>
        {/if}
        <div class="report-actions">
          {#if link}
            <a class="button button-outline button-small" href={link}>
              {report.target_type === 'message' ? 'View chat' : `View ${report.target_type}`}
            </a>
          {/if}
          {#key report.id}
            <ReportRemoval {report} />
          {/key}
        </div>
      </section>
    </div>

    {#key [report.id, report.status].join(':')}
      <ReportList
        type={report.target_type}
        targetId={report.target_id}
        heading="Related reports"
        currentReportId={report.id}
      />
    {/key}
  {/if}
</div>

<style>
  .back-to-reports {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }

  .back-arrow {
    display: flex;
    transform: rotate(180deg);
  }

  .report-detail {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 25rem), 1fr));
    gap: 12px;
    margin-bottom: 16px;
  }

  .report-card {
    min-width: 0;
    padding: clamp(12px, 2vw, 18px);
    border: 1px solid var(--line);
    background: #fff;
    font-size: 14px;
    line-height: 1.5;
  }

  .report-card h2 {
    margin: 0;
    font-size: 18px;
  }

  .report-card h3 {
    margin: 12px 0 4px;
    font-size: 14px;
  }

  dl {
    display: grid;
    gap: 6px;
    margin: 10px 0;
  }

  dl > div {
    display: grid;
    grid-template-columns: 7.75rem minmax(0, 1fr);
    align-items: baseline;
    column-gap: 8px;
  }

  dt,
  .person-role {
    color: var(--muted);
  }

  .report-card :global(.text-link) {
    font: inherit;
    font-weight: 600;
    text-transform: none;
  }

  .report-card :global(.identifier code) {
    font: inherit;
    font-variant-numeric: tabular-nums;
  }

  .report-card :global(.report-status) {
    font-size: inherit;
    line-height: 1.2;
  }

  dd {
    margin: 0;
    overflow-wrap: anywhere;
  }

  .report-text {
    margin: 0 0 12px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  .report-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .removed {
    color: #b42318;
    font-weight: 650;
  }
</style>
