import type { ReactNode } from 'react';

export function Table({headers, rows, label}: {headers: string[]; rows: ReactNode[][]; label?: string}) {
  return <div className="table-wrap" role={label ? 'region' : undefined} aria-label={label}
    tabIndex={label ? 0 : undefined}><table>
    <thead><tr>{headers.map(header => <th key={header} scope="col">{header}</th>)}</tr></thead>
    <tbody>{rows.map((row, index) => <tr key={index}>{row.map((value, column) => <td key={column}>{value}</td>)}</tr>)}</tbody>
  </table></div>;
}

export function AppShell<Page extends string>({pages, active, onNavigate, date, source = '模拟数据', navigation, children}: {
  pages: readonly Page[]; active: Page; onNavigate: (page: Page) => void; date?: string; source?: string; navigation?: ReactNode; children: ReactNode;
}) {
  return <div className="app-shell">
    <aside className="sidebar">
      <div className="wordmark">
        <span className="brand-mark" aria-hidden="true">▦</span>
        <div className="brand-text">
          <strong>Linvanta</strong>
          <span>Supply Chain Intelligence</span>
        </div>
      </div>
      <nav aria-label="业务模块">{pages.map(page =>
        <button key={page} aria-current={page === active ? 'page' : undefined} onClick={() => onNavigate(page)}>{page}</button>
      )}</nav>
      {navigation}
    </aside>
    <div className="workspace">
      <header className="topbar">
        <span>Linvanta <span aria-hidden="true">/</span> <strong>{active}</strong></span>
      <span className="badge">{source}{date && <time dateTime={date}> · {date}</time>}</span>
      </header>
      <main>{children}</main>
    </div>
  </div>;
}

export function KpiCard({label, value, tone = 'default'}: {label: string; value: number | string; tone?: 'default' | 'warning'}) {
  return <article className="kpi-card" data-tone={tone}>
    <span>{label}</span><strong>{typeof value === 'number' ? value.toLocaleString('zh-CN') : value}</strong>
  </article>;
}

export function Alert({tone, children}: {tone: 'warning' | 'error' | 'neutral'; children: ReactNode}) {
  return <div className="notice" data-tone={tone} role={tone === 'error' ? 'alert' : undefined}>{children}</div>;
}
