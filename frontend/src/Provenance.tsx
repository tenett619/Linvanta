import { useLocale } from './i18n/LocaleProvider';

export type Lineage = {
  domain: 'erpnext' | 'olist' | 'demo';
  source: string;
  dataset: string;
  classification: 'REAL' | 'HISTORICAL' | 'SYNTHETIC';
  freshness: 'fresh' | 'stale' | 'historical' | 'fixture';
  snapshot_id?: string | number | null;
  extracted_at?: string | null;
  as_of?: string | null;
  coverage_start?: string | null;
  coverage_end?: string | null;
  coverage_basis?: string | null;
  company?: string | null;
  currency?: string | null;
  record_count: number;
  record_unit: string;
};

export type QualityCheck = {
  code: string;
  label: string;
  status: 'pass' | 'warning' | 'unavailable';
  count: number | null;
};

const freshness = {
  fresh: 'Recent snapshot',
  stale: 'Stale snapshot · at least 24 hours old',
  historical: 'Historical data',
  fixture: 'Demo fixture',
};

function DemoProvenance({value}: {value: Lineage}) {
  const {t, number, date, dateRange} = useLocale();
  return <section className="panel provenance" aria-label={t('provenance')}>
    <div><strong>{t('fixtureSource')}</strong> <span className="badge">{t('synthetic')}</span></div>
    <p>{value.dataset} · {t('fixtureRecords', {count: number(value.record_count)})}</p>
    {value.as_of && <p>{t('asOf')} · <time dateTime={value.as_of}>{date(value.as_of)}</time></p>}
    {value.coverage_start && value.coverage_end && <p>{t('demandCoverage')} · {dateRange(value.coverage_start, value.coverage_end)}</p>}
    <p className="muted">{t('syntheticDisclosure')}</p>
  </section>;
}

export function Provenance({value}: {value: Lineage}) {
  if (value.domain === 'demo') return <DemoProvenance value={value}/>;
  return <section className="panel provenance" aria-label="Data provenance">
    <div><strong>{value.source}</strong> <span className="badge">{value.classification}</span></div>
    <p>{value.company && <>{value.company} · </>}{value.dataset}
      {value.snapshot_id != null && <> · Snapshot {value.snapshot_id}</>}
      {value.currency && <> · {value.currency}</>}</p>
    <p className="muted">{freshness[value.freshness]} · {value.record_count.toLocaleString('en-US')} {value.record_unit}
      {value.extracted_at && <> · Extracted <time dateTime={value.extracted_at}>
        {new Intl.DateTimeFormat('en-GB', {dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC'}).format(new Date(value.extracted_at))} UTC
      </time></>}
      {value.as_of && <> · As of <time dateTime={value.as_of}>{value.as_of}</time></>}</p>
    {value.coverage_start && value.coverage_end && <p className="muted">
      {value.coverage_basis ?? 'Coverage'} · {value.coverage_start} to {value.coverage_end}
    </p>}
  </section>;
}

export function Quality({groups}: {groups: Record<string, QualityCheck[]>}) {
  return <details className="panel provenance"><summary>Data quality and coverage checks</summary>
    {Object.entries(groups).map(([group, checks]) => <div key={group}>
      <strong>{group}</strong>
      <ul>{checks.map(item => <li key={item.code}>{item.label} · {item.status}
        {item.count !== null && <> ({item.count.toLocaleString('en-US')})</>}</li>)}</ul>
    </div>)}
  </details>;
}
