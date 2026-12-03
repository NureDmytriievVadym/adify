<script lang="ts">
  import type { ReportStatus } from './api.ts';
  import { label } from './report-display.ts';

  let { status }: { status: ReportStatus } = $props();
</script>

<span class="report-status" data-status={status}>{label(status)}</span>

<style>
  .report-status {
    display: inline-block;
    border-radius: 999px;
    padding: 2px 8px;
    font-size: 12px;
    font-weight: 650;
    white-space: nowrap;
  }

  [data-status='open'] {
    color: #884000;
    background: #ffead4;
  }

  [data-status='in_review'] {
    color: #174e85;
    background: #e2effd;
  }

  [data-status='resolved'] {
    color: #215d39;
    background: #e1f1e6;
  }

  [data-status='dismissed'] {
    color: #434846;
    background: #e8e9e8;
  }
</style>
