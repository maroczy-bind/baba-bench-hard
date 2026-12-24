import { money, monthName, params, tokens } from "../ui/format.ts";
import type { Axis } from "./shapes.ts";

/** 0 to max in even steps. */
export function countAxis(max: number, step: number, label: string, format: (v: number) => string = String): Axis {
  const ticks = [];
  for (let v = 0; v <= max + 1e-9; v += step) ticks.push({ at: v, label: format(v) });
  return { scale: "linear", domain: [0, max], ticks, label };
}

/** 0 to just above the largest value, in about five round steps. */
export function amountAxis(values: number[], label: string): Axis {
  const max = Math.max(...values);
  const unit = 10 ** Math.floor(Math.log10(max / 6));
  const step = [1, 2, 2.5, 5, 10].find((k) => k * unit >= max / 6)! * unit;
  return countAxis(Math.ceil(max / step) * step, step, label, (v) => String(Number(v.toPrecision(6))));
}

/** Months, from the start of the first to the end of the last. */
export function timeAxis(times: number[], label: string): Axis {
  const first = new Date(Math.min(...times));
  const last = new Date(Math.max(...times));
  const start = Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), 1);
  const end = Date.UTC(last.getUTCFullYear(), last.getUTCMonth() + 1, 1);
  // A single year goes into the axis name, which leaves room for every month.
  const year = first.getUTCFullYear();
  const single = last.getUTCFullYear() === year;
  const ticks = [];
  for (let t = start; t < end; ) {
    const d = new Date(t);
    ticks.push({ at: t, label: !single && (d.getUTCMonth() === 0 || t === start) ? `${monthName(t)} ${d.getUTCFullYear()}` : monthName(t) });
    t = Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1);
  }
  return { scale: "linear", domain: [start, end], ticks, label: single ? `${label}, ${year}` : label };
}

/** Powers of ten that enclose the values, trimmed to 1-2-5 steps. */
export function logAxis(values: number[], label: string, format: (v: number) => string): Axis {
  const steps = [1, 2, 5];
  const positive = values.filter((v) => v > 0);
  const lo = Math.min(...positive);
  const hi = Math.max(...positive);
  const nice: number[] = [];
  for (let e = Math.floor(Math.log10(lo)) - 1; e <= Math.ceil(Math.log10(hi)); e++) for (const k of steps) nice.push(Number((k * 10 ** e).toPrecision(1)));
  const start = nice.filter((v) => v <= lo).at(-1)!;
  const end = nice.find((v) => v >= hi)!;
  const inside = nice.filter((v) => v >= start && v <= end);
  const ticks = inside.length > 8 ? inside.filter((v) => /^0*\.?0*1/.test(String(v)) || String(v)[0] === "1") : inside;
  return { scale: "log", domain: [start, end], ticks: ticks.map((at) => ({ at, label: format(at) })), label };
}
const plainMoney = (v: number) => (v >= 1 ? `$${v}` : money(v));
export const costAxis = (values: number[], label: string) => logAxis(values, label, plainMoney);
export const tokenAxis = (values: number[], label: string) => logAxis(values, label, tokens);
export const paramAxis = (values: number[], label: string) => logAxis(values, label, (v) => params(v).replace(".0T", "T"));

/** Evenly spaced named positions 0, 1, 2 ... */
export function namedAxis(names: readonly string[], label: string): Axis {
  return { scale: "linear", domain: [-0.35, names.length - 0.65], ticks: names.map((n, i) => ({ at: i, label: n })), label };
}

export function scale(axis: Axis, from: number, to: number): (v: number) => number {
  const f = axis.scale === "log" ? Math.log10 : (v: number) => v;
  const a = f(axis.domain[0]);
  const b = f(axis.domain[1]);
  return (v) => from + ((f(v) - a) / (b - a || 1)) * (to - from);
}
