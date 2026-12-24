/**
 * The five shapes a figure can hand to a renderer. Pages describe data in one of these and never draw.
 * A renderer accepts one shape, so any renderer for that shape can stand in for another.
 */
import type { Who } from "../ui/character.ts";
import type { TipContent } from "../ui/tooltip.ts";

export interface Tick {
  at: number;
  label: string;
}
export interface Axis {
  scale: "linear" | "log";
  domain: [number, number];
  ticks: Tick[];
  label: string;
}

export interface Point {
  id: string;
  x: number;
  y: number;
  label: string;
  /** The model this point stands for, where the figure's look shows characters. */
  who?: Who;
  tip: TipContent;
  /** Higher gets its label placed first. Defaults to y. */
  priority?: number;
  /** A ring instead of a filled dot, or around a character, for something provisional. */
  hollow?: boolean;
  small?: boolean;
  /** Greyed a little, for what is not the point of the figure right now. */
  muted?: boolean;
  /** The line passes here, but the dot belongs to another series: drawn, named and visited there. */
  bare?: boolean;
}
export interface Series {
  id: string;
  name: string;
  color: string;
  points: Point[];
  /** How to join the points; "none" leaves them loose. */
  join: "line" | "step" | "none";
  dashed?: boolean;
  /** Its line is greyed a little, like a muted point. */
  muted?: boolean;
  /** Kept as faint context: no color, no label. */
  ghost?: boolean;
  /** Continue a step line to this x. */
  extendTo?: number;
}
/** Dots and lines on two axes. */
export interface XYShape {
  x: Axis;
  y: Axis;
  series: Series[];
  /** Put the names of lines that reach the right edge beside it. */
  namesAtEnd?: boolean;
  /** What the colors stand for, when they are not the models' own. */
  legend?: { name: string; color: string; mark: "line" | "dot" }[];
  /** A measured distance between two y values, drawn as a bracket at x. */
  spans?: { x: number; from: number; to: number; label: string }[];
}

/** "hatch" marks something that is not a success or not certain, "outline" something that is not the row's own doing. */
export type Fill = "solid" | "mid" | "light" | "hatch" | "outline";
export interface Segment {
  name: string;
  value: number;
  fill: Fill;
  color?: string;
}
export interface BarRow {
  id: string;
  /** Puts the character of a model in front of the label. */
  who?: Who;
  label: string;
  sub?: string;
  color: string;
  segments: Segment[];
  /** Printed at the end of the bar. */
  value: string;
  tip: TipContent;
}
/** One labelled quantity per row, optionally split into parts. */
export interface RowsShape {
  axis: Axis;
  rows: BarRow[];
  legend?: { name: string; fill: Fill; color?: string }[];
}

/** Several small xy charts that share a y axis. */
export interface PanelsShape {
  /** Names the shared y axis, once for all panels. */
  label: string;
  panels: { id: string; who?: Who; title: string; chart: XYShape }[];
}

/** One row per item and one column per case; each cell is a small count, such as wins out of three tries. */
export interface GridShape {
  /** The highest count a cell can have. */
  max: number;
  /** Names some of the columns. */
  columns: { id: string; tick?: string; tip: TipContent }[];
  /** One cell per column. A cell's label is read out in place of the picture. */
  rows: { id: string; who?: Who; label: string; sub?: string; color: string; cells: { value: number; label: string }[] }[];
  legend?: { value: number; name: string }[];
  /** What choosing a column does. */
  onPick?: (columnId: string) => void;
}

/** One column per item, in an order that means something, each split into parts from the bottom up. */
export interface ColumnsShape {
  /** Names the items, below the columns. */
  label: string;
  axis: Axis;
  columns: { id: string; tick?: string; color: string; segments: Segment[]; tip: TipContent }[];
  legend?: { name: string; fill: Fill; color: string }[];
}

export interface Shapes {
  xy: XYShape;
  rows: RowsShape;
  columns: ColumnsShape;
  panels: PanelsShape;
  grid: GridShape;
}

export interface Chart<D> {
  update(data: D): void;
  /** Bring some series or rows forward, or none. */
  highlight(ids: readonly string[]): void;
  destroy(): void;
}
/** Settings a figure can give its renderer, in ../figures/presentation.ts. A renderer uses the ones it knows. */
export interface Look {
  /** Height in pixels where there is room for it. */
  height?: number;
  /** One of several small charts. */
  compact?: boolean;
  /** Show the models' characters: in place of the dots, or in front of the names where dots would cover each other. */
  cast?: "dots" | "names";
}
export type Renderer<S extends keyof Shapes> = (host: HTMLElement, data: Shapes[S], options: { label: string } & Look) => Chart<Shapes[S]>;

/** What a way of drawing calls its parts, for sentences that say how to read a figure. */
export interface Words {
  xy: { provisional: string };
  rows: Record<string, never>;
  columns: Record<string, never>;
  panels: { provisional: string };
  grid: { count: string };
}
