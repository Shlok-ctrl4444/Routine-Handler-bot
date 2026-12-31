import { useEffect, useRef, useState } from 'react';
import type { Figure } from './types';

type Plotly = { react(host: HTMLElement, data: unknown, layout: unknown, config: unknown): Promise<void>; purge(host: HTMLElement): void; Plots: { resize(host: HTMLElement): void } };
const load = () => import('plotly.js-dist-min').then((m) => ((m as { default?: unknown }).default ?? m) as Plotly);

const RANGES = [
  { step: 'month', stepmode: 'backward', count: 1, label: '1M' },
  { step: 'month', stepmode: 'backward', count: 6, label: '6M' },
  { step: 'year', stepmode: 'backward', count: 1, label: '1Y' },
  { step: 'year', stepmode: 'backward', count: 3, label: '3Y' },
  { step: 'all', label: 'All' },
];

const touch = matchMedia('(hover: none)').matches;

/** Draws a figure that the backend made. Plotly is loaded with the first one. */
export function Plot({ figure, name }: { figure: Figure; name: string }) {
  const host = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const el = host.current!;
    let plotly: Plotly | null = null;
    let closed = false;
    const { layout, data } = figure;
    const x = layout.xaxis as { type?: string } | undefined;
    const days = data.map((d) => d.x as string[]).filter((v) => Array.isArray(v) && v.length > 1);
    // The buttons for the period only where there is a period to choose from.
    const long = x?.type === 'date' && days.some((v) => Date.parse(v.at(-1)!) - Date.parse(v[0]) > 200 * 864e5);
    const margin = layout.margin as Record<string, number>;
    // On a phone the buttons for the period and the names don't fit beside each other. The names go above.
    const narrow = el.clientWidth < 520;
    const above = 1.02 + 34 / Math.max(120, (layout.height as number) - 110 - (margin.b ?? 40));
    const shown = {
      ...layout,
      font: { family: 'Outfit, system-ui, sans-serif', ...(layout.font as object) },
      hoverlabel: { bgcolor: '#11151b', bordercolor: '#2a313a', font: { color: '#f4f7fa' } },
      modebar: { bgcolor: 'rgba(0,0,0,0)', color: '#5d6a76', activecolor: '#4fd8f5' },
      ...(long && {
        margin: { ...margin, t: narrow ? 110 : 66 },
        legend: { ...(layout.legend as object), y: narrow ? above : 1.01 },
        xaxis: { ...x, rangeselector: { buttons: RANGES, bgcolor: '#11151b', activecolor: '#12303a', bordercolor: '#1f262e', borderwidth: 1, font: { color: '#c3ced8', size: 11 }, x: 1, xanchor: 'right', y: 1.02, yanchor: 'bottom' } },
      }),
      // A finger scrolls the page and a tap shows the values, so dragging doesn't zoom.
      ...(touch && { dragmode: false }),
    };
    load()
      .then((p) => {
        if (closed) return;
        plotly = p;
        return p.react(el, data, shown, {
          responsive: false, displaylogo: false, displayModeBar: touch ? false : 'hover', scrollZoom: false,
          modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d'],
          toImageButtonOptions: { format: 'png', filename: name.replace(/[^\w.-]+/g, '-'), scale: 2 },
        });
      })
      .catch(() => !closed && setFailed(true));
    // After a tap the browser moves its pretended mouse off the chart's layer, which would hide the values at once.
    const stay = (event: MouseEvent) => touch && el.contains(event.relatedTarget as Node | null) && event.stopPropagation();
    el.addEventListener('mouseout', stay, true);
    const resize = new ResizeObserver(() => plotly && el.clientWidth && plotly.Plots.resize(el));
    resize.observe(el);
    return () => {
      closed = true;
      el.removeEventListener('mouseout', stay, true);
      resize.disconnect();
      plotly?.purge(el);
    };
  }, [figure, name]);
  if (failed) return <p className="hint">The chart could not be drawn. Its numbers are in the tables.</p>;
  return <div className="plot" ref={host} role="img" aria-label={name} style={{ height: figure.layout.height as number }} />;
}
