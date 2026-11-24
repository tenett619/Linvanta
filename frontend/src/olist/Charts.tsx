import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';

const axis = {fontSize: 11, fill: 'var(--muted)'};
const tooltip = {
  background: 'var(--surface)', border: '1px solid var(--line)',
  borderRadius: 'var(--radius-sm)', boxShadow: 'var(--shadow)',
};

export type Point = { label: string; value: number | null };

export function Chart({data, label, format, formatAxis = format, variant = 'bar', domain}: {
  data: Point[];
  label: string;
  format: (value: number) => string;
  formatAxis?: (value: number) => string;
  variant?: 'line' | 'bar';
  domain?: [number, number];
}) {
  const xAxis = <XAxis dataKey="label" tick={axis} tickLine={false} axisLine={false} minTickGap={14} />;
  const yAxis = <YAxis tick={axis} tickFormatter={formatAxis} tickLine={false} axisLine={false}
    width={90} domain={domain ?? [0, 'auto']} />;
  const hover = <Tooltip contentStyle={tooltip} formatter={value => [
    value == null ? '—' : format(Number(value)), label,
  ]} />;
  const grid = <CartesianGrid vertical={false} stroke="var(--line)" strokeDasharray="3 4" />;
  return <div className="olist-chart" role="group" aria-label={label}>
    <ResponsiveContainer width="100%" height={260}>
      {variant === 'line'
        ? <LineChart accessibilityLayer data={data} margin={{right: 20}}>
            {grid}{xAxis}{yAxis}{hover}
            <Line type="linear" dataKey="value" stroke="var(--accent)" strokeWidth={2}
              dot={{r: 2}} activeDot={{r: 5}} isAnimationActive={false} />
          </LineChart>
        : <BarChart accessibilityLayer data={data} margin={{right: 20}}>
            {grid}{xAxis}{yAxis}{hover}
            <Bar dataKey="value" fill="var(--accent)" radius={[4, 4, 0, 0]} maxBarSize={44}
              isAnimationActive={false} />
          </BarChart>}
    </ResponsiveContainer>
  </div>;
}
