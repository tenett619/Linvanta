import { useLocale } from '../i18n/LocaleProvider';
import type { Cadence, DemandPoint } from './demand-history';
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';

type Item = {label: string; value: number; color?: string};
const palette = ['var(--accent)', 'var(--chart-teal)', 'var(--chart-violet)', 'var(--chart-slate)',
  '#b45309', '#be185d', '#427322'];
const axis = {fill: 'var(--muted)', fontSize: 11};
const tooltip = {
  contentStyle: {
    border: '1px solid var(--line)', borderRadius: 'var(--radius-sm)',
    background: 'var(--surface)', boxShadow: 'var(--shadow)', color: 'var(--ink)',
  },
};

function SeriesLegend({items}: {items: {label: string; color: string; detail?: string}[]}) {
  return <ul className="chart-legend">
    {items.map(({label, color, detail}) => <li key={label}>
      <span className="chart-dot" style={{background: color}} aria-hidden="true" />
      <span>{label}</span>{detail && <strong>{detail}</strong>}
    </li>)}
  </ul>;
}

export function DistributionDonut({label, items, unit}: {label: string; items: Item[]; unit: string}) {
  const {t, number, percent} = useLocale();
  const total = items.reduce((sum, item) => sum + item.value, 0);
  const colors = items.map((item, index) => item.color ?? palette[index % palette.length]);
  const detail = (value: number) => {
    const share = total ? value / total : 0;
    return `${number(value)} ${unit} · ${percent(share)}`;
  };

  return <div className="chart-block" role="group" aria-label={label}>
    <div className="donut-plot">
      <ResponsiveContainer width="100%" height={208}>
        <PieChart>
          <Pie data={items} nameKey="label" dataKey="value" innerRadius="59%" outerRadius="88%"
            stroke="var(--surface)" isAnimationActive={false}>
            {items.map((item, index) => <Cell key={item.label} fill={colors[index]} />)}
          </Pie>
          <Tooltip {...tooltip} formatter={value => detail(Number(value))} />
        </PieChart>
      </ResponsiveContainer>
      <div className="donut-total"><strong>{number(total)}</strong><span>{t('total')} · {unit}</span></div>
    </div>
    <SeriesLegend items={items.map((item, index) => ({...item, color: colors[index], detail: detail(item.value)}))} />
  </div>;
}

export function ValueBars({label, items, formatValue}: {
  label: string; items: Item[]; formatValue: (value: number) => string;
}) {
  const {t, compactMoney} = useLocale();
  return <div className="chart-block" role="group" aria-label={label}>
    <ResponsiveContainer width="100%" height={Math.max(188, items.length * 48 + 48)}>
      <BarChart data={items} layout="vertical" margin={{right: 16}}>
        <CartesianGrid stroke="var(--line)" horizontal={false} />
        <XAxis type="number" tick={axis} tickFormatter={compactMoney}
          axisLine={false} tickLine={false} minTickGap={22} />
        <YAxis type="category" dataKey="label" width={105} tick={axis} axisLine={false} tickLine={false} />
        <Tooltip {...tooltip} cursor={{fill: 'var(--surface-muted)'}} formatter={value => formatValue(Number(value))} />
        <Bar dataKey="value" name={t('openValue')} fill="var(--accent)" radius={[0, 5, 5, 0]}
          maxBarSize={22} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  </div>;
}

export function TrendLines({label, data, cadence, unit, series}: {
  label: string; data: DemandPoint[]; cadence: Cadence; unit: string;
  series: {sku: string; index: number; name: string}[];
}) {
  const {number, date, dateRange, shortDate} = useLocale();
  const lines = series.map(({sku, index, name}) => ({
    sku, label: name === sku ? sku : sku + ' · ' + name, color: palette[index % palette.length],
  }));
  return <div className="chart-block" role="group" aria-label={label}>
    <ResponsiveContainer width="100%" height={256}>
      <LineChart data={data} margin={{left: 0, right: 16, top: 8}}>
        <CartesianGrid vertical={false} stroke="var(--line)" />
        <XAxis dataKey="date" tickFormatter={shortDate} tick={axis}
          interval="preserveStartEnd" minTickGap={34} tickLine={false} axisLine={false} />
        <YAxis width={42} allowDecimals={false} domain={[0, 'auto']} tickFormatter={number} tick={axis} tickLine={false} axisLine={false} />
        <Tooltip {...tooltip} labelFormatter={(value, entries) => {
          const end = entries[0]?.payload?.through;
          return cadence === 'weekly' && end && end !== String(value)
            ? dateRange(String(value), end) : date(String(value));
        }} formatter={value => `${number(Number(value))} ${unit}`} />
        {lines.map(({sku, label, color}) => <Line key={sku} name={label}
          dataKey={(point: typeof data[number]) => point.values[sku]} stroke={color}
          strokeWidth={2} dot={data.length === 1 ? {r: 3} : false} activeDot={{r: 4}} isAnimationActive={false} />)}
      </LineChart>
    </ResponsiveContainer>
    <SeriesLegend items={lines} />
  </div>;
}
