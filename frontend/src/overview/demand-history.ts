import type { Overview } from '../overview-data';

export type Cadence = 'daily' | 'weekly';
export type DemandPoint = {date: string; through: string; values: Record<string, number>};

const dayMillis = 86_400_000;
const parseDay = (date: string) => new Date(date + 'T00:00:00Z');

export function demandHistory(history: Overview['demand_history'], last30: boolean, cadence: Cadence) {
  const days = new Map<string, DemandPoint>();
  const skuSet = new Set<string>();
  for (const {date, sku, units} of history) {
    skuSet.add(sku);
    const point = days.get(date) ?? {date, through: date, values: Object.create(null) as Record<string, number>};
    point.values[sku] = units;
    days.set(date, point);
  }
  const points = [...days.values()].sort((a, b) => a.date.localeCompare(b.date));
  const end = points.at(-1)?.date;
  const cutoff = last30 && end
    ? new Date(parseDay(end).getTime() - 29 * dayMillis).toISOString().slice(0, 10)
    : undefined;
  const selected = cutoff ? points.filter(point => point.date >= cutoff) : points;
  const weeks = new Map<number, DemandPoint>();
  if (cadence === 'weekly') {
    for (const {date, values} of selected) {
      const day = parseDay(date);
      const sunday = day.getTime() - day.getUTCDay() * dayMillis;
      const point = weeks.get(sunday) ?? {date, through: date, values: Object.create(null) as Record<string, number>};
      point.through = date;
      for (const [sku, units] of Object.entries(values)) {
        point.values[sku] = (point.values[sku] ?? 0) + units;
      }
      weeks.set(sunday, point);
    }
  }
  return {
    points: cadence === 'weekly' ? [...weeks.values()] : selected,
    rangeStart: selected[0]?.date,
    rangeEnd: end,
    days: selected.length,
    skus: [...skuSet].sort(),
  };
}
