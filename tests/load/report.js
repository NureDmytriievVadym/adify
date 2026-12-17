function values(data, key) {
  return data.metrics[key]?.values || {};
}

const verdict = (ready, pass) => (ready ? (pass ? 'PASS' : 'FAIL') : 'NOT RUN');
const cell = (value) => (typeof value === 'number' ? value.toFixed(2) : '-');

export function report(data, context) {
  const { profile, operations, core, phases, businessKinds } = context;
  const acceptance = profile === 'acceptance';
  const windows = ['normal', 'peak'];
  const duration = data.state.testRunDurationMs / 1000;
  const requestCount = values(data, 'requests').count || 0;
  const completed = (kind, phase) =>
    values(data, `business_completed{kind:${kind}${phase ? `,phase:${phase}` : ''}}`).count || 0;
  const requestStats = (op, phase) =>
    values(data, `request_ms{op:${op}${phase ? `,phase:${phase}` : ''}}`);
  const haveCoreSamples = windows.every((phase) =>
    core.every((op) => (requestStats(op, phase).count || 0) >= 100),
  );
  const corePass = windows.every((phase) =>
    core.every((op) => requestStats(op, phase)['p(95)'] < 2000),
  );
  const businessTags = (kind, phase) => `{kind:${kind}${phase ? `,phase:${phase}` : ''}}`;
  const scenarioSamples = (kind, phase) => values(data, `business_ms${businessTags(kind, phase)}`);
  const have = (kind) => (scenarioSamples(kind).count || 0) >= 100;
  const timed = (kind, phase) => values(data, `business_in_time${businessTags(kind, phase)}`).rate;
  const steady = acceptance && duration >= 5850;
  const errors = windows.map((phase) => values(data, `unexpected_errors{phase:${phase}}`).rate);
  const active = Object.fromEntries(
    windows.map((phase) => [
      phase,
      Array.from(
        { length: phase === 'normal' ? 100 : 200 },
        (_, index) =>
          values(data, `active_iterations{phase:${phase},slot:${index + 1}}`).count || 0,
      ).filter((count) => count > 0).length,
    ]),
  );
  const views = completed('listing_view', 'normal');
  const orders = completed('order_create', 'normal');
  const smokeOperations = [
    ...core,
    'register',
    'sign_in',
    'refresh',
    ...(context.mockEnabled ? ['mono_create', 'mono_mock_pay', 'mono_status'] : []),
  ];
  const smokeScenarios = [
    'freshness',
    'wss',
    'fallback',
    ...(context.storeEnabled
      ? businessKinds.filter((kind) => /^(creative$|upload_|download_)/.test(kind))
      : []),
  ];
  const smokePassed =
    profile === 'smoke' &&
    values(data, 'unexpected_errors').rate === 0 &&
    smokeOperations.every((op) => requestStats(op).count > 0) &&
    smokeScenarios.every((kind) => completed(kind) > 0 && timed(kind) === 1);
  const acceptedEnvironment = context.environment === 'pre-release';
  const validAcceptance = steady && acceptedEnvironment;
  const rows = [
    [
      'NFR-PERF-001',
      'Core p95 < 2 s per operation and window',
      verdict(validAcceptance && haveCoreSamples, corePass),
    ],
    [
      'NFR-PERF-002',
      '100 normal / 200 peak with core latency target',
      verdict(
        validAcceptance && haveCoreSamples,
        corePass && active.normal === 100 && active.peak === 200,
      ),
    ],
    [
      'NFR-PERF-002',
      '≥ 1,000 listing views in steady hour',
      verdict(validAcceptance, views >= 1000),
    ],
    ['NFR-PERF-002', 'At least 1,000 distinct orders in 24 h', '__DAILY_ORDERS_VERDICT__'],
    [
      'NFR-PERF-003',
      'Search freshness ≤ 5 s',
      verdict(validAcceptance && have('freshness'), timed('freshness') === 1),
    ],
    [
      'NFR-PERF-004',
      'Upload ≤ 15 s p95 / download ≤ 10 s p95 per size in target storage',
      'NOT RUN',
    ],
    [
      'NFR-PERF-005',
      'Creative validation ≤ 10 s',
      verdict(validAcceptance && have('creative'), timed('creative') === 1),
    ],
    [
      'NFR-PERF-006',
      'WSS visible ≤ 1 s in ≥ 95%',
      verdict(validAcceptance && have('wss'), timed('wss') >= 0.95),
    ],
    [
      'NFR-PERF-006',
      'REST fallback visible ≤ 5 s in ≥ 95%',
      verdict(validAcceptance && have('fallback'), timed('fallback') >= 0.95),
    ],
    [
      'NFR-REL-001',
      'Unexpected errors < 1% in normal and peak',
      verdict(
        validAcceptance && errors.every(Number.isFinite),
        errors.every((rate) => rate < 0.01),
      ),
    ],
    ['NFR-REL-001', '≥ 99% non-5xx per month', 'NOT RUN'],
  ];
  const lines = [
    '# ADY-046-T2 load report',
    '',
    `- Profile: ${profile}`,
    ...(profile === 'smoke' ? [`- Smoke diagnostic: ${smokePassed ? 'PASS' : 'FAIL'}`] : []),
    `- Environment: ${acceptedEnvironment ? 'pre-release' : 'local diagnostic'}`,
    ...(['local', 'peak', 'acceptance'].includes(profile)
      ? [`- Distinct authenticated VUs observed: normal ${active.normal}, peak ${active.peak}`]
      : []),
    `- Fixture counts at seeding: ${JSON.stringify(context.counts)}`,
    `- Elapsed seconds: ${cell(duration)}`,
    `- Measured HTTP requests: ${requestCount}`,
    `- HTTP requests/s: ${cell(requestCount / duration)}`,
    `- Unexpected HTTP failure rate: ${cell(100 * values(data, 'unexpected_errors').rate)}%`,
    `- Socket.IO connection failure rate: ${cell(100 * values(data, 'socket_connect_errors').rate)}%`,
    `- Received bytes/s (k6 network counter): ${cell(values(data, 'data_received').count / duration)}`,
    `- Sent bytes/s (k6 network counter): ${cell(values(data, 'data_sent').count / duration)}`,
    `- Signed file flow: ${context.storeEnabled ? 'SeaweedFS' : 'disabled'}`,
    `- Mono: ${context.mockEnabled ? 'verified mock' : 'disabled'}`,
    '',
    'See environment.json and resources.log from the runner for host and container details.',
    '',
    '## SRS verdicts',
    '',
    '| Requirement | Check | Result |',
    '| --- | --- | --- |',
    ...rows.map((row) => `| ${row.join(' | ')} |`),
    '',
    'The signed transfer measurements below describe SeaweedFS. Target storage performance needs independent evidence. Daily order acceptance requires persisted-order verification.',
    '',
    '## HTTP timings by operation (ms)',
    '',
    '| Operation | Phase | Requests | RPS | Mean | p50 | p90 | p95 | p99 | Unexpected % |',
    '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
  ];
  for (const op of operations) {
    for (const phase of [null, ...context.phases]) {
      const stats = requestStats(op, phase);
      if (!stats.count) continue;
      const rate = phase ? null : values(data, `unexpected_errors{op:${op}}`).rate * 100;
      lines.push(
        `| ${op} | ${phase || 'all'} | ${stats.count} | ${cell(phase ? null : stats.count / duration)} | ${['avg', 'med', 'p(90)', 'p(95)', 'p(99)'].map((key) => cell(stats[key])).join(' | ')} | ${cell(rate)} |`,
      );
    }
  }
  lines.push(
    '',
    '## HTTP failure categories',
    '',
    '| Operation | Category | Count |',
    '| --- | --- | ---: |',
  );
  for (const op of operations) {
    for (const reason of context.failureReasons) {
      const count = values(data, `request_failures{op:${op},reason:${reason}}`).count;
      if (count) lines.push(`| ${op} | ${reason} | ${count} |`);
    }
  }
  lines.push(
    '',
    '## Business operations',
    '',
    '| Flow | Phase | Samples | Completed | Mean ms | p50 | p90 | p95 | p99 | In limit % |',
    '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
  );
  for (const kind of businessKinds) {
    for (const phase of [null, ...context.phases]) {
      const stats = scenarioSamples(kind, phase);
      if (!stats.count) continue;
      lines.push(
        `| ${kind} | ${phase || 'all'} | ${stats.count} | ${completed(kind, phase)} | ${['avg', 'med', 'p(90)', 'p(95)', 'p(99)'].map((key) => cell(stats[key])).join(' | ')} | ${cell(timed(kind, phase) * 100)} |`,
      );
    }
  }
  lines.push(
    '',
    `- Steady listing views: ${views}`,
    `- Steady orders created: ${orders}`,
    `- Accelerated orders created: ${completed('order_create', 'accelerated')}`,
    ...context.phases.map(
      (phase) =>
        `- Unexpected failures in ${phase}: ${cell(100 * values(data, `unexpected_errors{phase:${phase}}`).rate)}%`,
    ),
    '',
  );
  const markdown = lines.join('\n');
  return {
    stdout: `ADY-046-T2 ${profile}: ${requestCount} HTTP requests. See report.md.\n`,
    'report.md': markdown.replace('__DAILY_ORDERS_VERDICT__', 'NOT RUN'),
    'phase-evidence.json': JSON.stringify({
      phases: Object.fromEntries(
        phases.map((phase) => [
          phase,
          {
            requests: values(data, `requests{phase:${phase}}`).count,
            errorRate: values(data, `unexpected_errors{phase:${phase}}`).rate,
            orders: completed('order_create', phase),
            views: completed('listing_view', phase),
            active: active[phase],
            http: Object.fromEntries(operations.map((op) => [op, requestStats(op, phase)])),
            business: Object.fromEntries(
              businessKinds.map((kind) => [
                kind,
                {
                  ...scenarioSamples(kind, phase),
                  completed: completed(kind, phase),
                  inTime: timed(kind, phase),
                },
              ]),
            ),
          },
        ]),
      ),
    }),
    'order-evidence.json': JSON.stringify({
      smokePassed,
      totalOrders: context.phases.reduce((sum, phase) => sum + completed('order_create', phase), 0),
      eligible: profile === 'orders' && acceptedEnvironment && duration >= 86400,
      requestsPassed: (values(data, 'unexpected_errors{phase:normal}').rate ?? 1) < 0.01,
    }),
  };
}
