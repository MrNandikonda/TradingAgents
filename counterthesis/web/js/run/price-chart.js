// The price chart at the head of a finished memo: daily closes around the
// analysis date, with the analysis date ruled in and the entry marked. The
// entry is the first close AFTER the analysis date, the same convention the
// track record uses. Drawn by hand as SVG; no chart library.
//
// One series, so no legend: the line is named by the figure's title. Hover or
// focus the plot and use the arrow keys to read any day; the same numbers are
// available as a table below it.
import { api } from "../api/client.js";
import { addDays, price } from "../format.js";
import { html, useEffect, useLayoutEffect, useMemo, useRef, useState } from "../html.js";
import { Loading } from "../ui/states.js";

const HEIGHT = 196;
const MARGIN = { top: 24, right: 54, bottom: 24, left: 2 };
const DAYS_BEFORE = 150;
const DAYS_AFTER = 45;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function niceStep(span, target) {
  const raw = span / Math.max(1, target);
  const power = 10 ** Math.floor(Math.log10(raw));
  const unit = raw / power;
  const nice = unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 2.5 ? 2.5 : unit <= 5 ? 5 : 10;
  return nice * power;
}

/** Round axis values that cover [low, high]. */
export function axisTicks(low, high, target = 3) {
  let lo = low;
  let hi = high;
  if (!(hi > lo)) {
    lo -= Math.abs(lo) * 0.01 || 1;
    hi += Math.abs(hi) * 0.01 || 1;
  }
  const step = niceStep(hi - lo, target);
  const first = Math.floor(lo / step + 1e-9) * step;
  const ticks = [];
  for (let value = first; value < hi + step - 1e-9; value += step) ticks.push(Number(value.toFixed(6)));
  return ticks;
}

function tickLabel(value, step) {
  return step >= 1 ? String(Math.round(value)) : value.toFixed(step >= 0.1 ? 1 : 2);
}

function geometry(points, width, tradeDate) {
  const n = points.length;
  const plotW = Math.max(10, width - MARGIN.left - MARGIN.right);
  const plotH = HEIGHT - MARGIN.top - MARGIN.bottom;
  const closes = points.map((point) => point.close);
  const ticks = axisTicks(Math.min(...closes), Math.max(...closes));
  const y0 = ticks[0];
  const y1 = ticks[ticks.length - 1];
  const x = (index) => MARGIN.left + (n === 1 ? 0.5 : index / (n - 1)) * plotW;
  const y = (value) => MARGIN.top + (1 - (value - y0) / (y1 - y0)) * plotH;
  const path = points.map((point, index) => `${index ? "L" : "M"}${x(index).toFixed(1)} ${y(point.close).toFixed(1)}`).join("");

  // The first session of each month, thinned until the labels have room.
  let months = [];
  points.forEach((point, index) => {
    if (index > 0 && point.date.slice(0, 7) !== points[index - 1].date.slice(0, 7)) months.push(index);
  });
  while (months.length > 1 && plotW / months.length < 44) months = months.filter((_, index) => index % 2 === 0);

  let reference = -1;
  points.forEach((point, index) => {
    if (point.date <= tradeDate) reference = index;
  });
  const entry = points.findIndex((point) => point.date > tradeDate);
  return { n, plotW, plotH, ticks, step: ticks.length > 1 ? ticks[1] - ticks[0] : 1, x, y, path, months, reference, entry };
}

function useWidth(ref) {
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    const measure = () => setWidth(Math.floor(node.clientWidth));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return width;
}

function Plot({ points, tradeDate, width, ticker }) {
  const [cursor, setCursor] = useState(null);
  const geo = useMemo(() => geometry(points, width, tradeDate), [points, width, tradeDate]);
  const { n, x, y } = geo;
  const active = cursor === null ? null : points[cursor];
  const start = geo.reference >= 0 ? geo.reference : n - 1;

  const nearest = (event) => {
    const box = event.currentTarget.getBoundingClientRect();
    const ratio = (event.clientX - box.left - MARGIN.left) / geo.plotW;
    return Math.min(n - 1, Math.max(0, Math.round(ratio * (n - 1))));
  };
  const onKeyDown = (event) => {
    const at = cursor === null ? start : cursor;
    const moves = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -5, PageUp: 5 };
    let next = null;
    if (event.key in moves) next = at + moves[event.key];
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = n - 1;
    else if (event.key === "Escape") {
      setCursor(null);
      return;
    }
    if (next === null) return;
    event.preventDefault();
    setCursor(Math.min(n - 1, Math.max(0, next)));
  };

  const refX = geo.reference >= 0 ? x(geo.reference) : null;
  const labelLeft = refX !== null && refX > width - MARGIN.right - 96;
  const shown = cursor === null ? start : cursor;

  return html`
    <svg
      class="chart-plot"
      width=${width}
      height=${HEIGHT}
      viewBox=${`0 0 ${width} ${HEIGHT}`}
      role="slider"
      tabindex="0"
      aria-label=${`${ticker} daily closes. Use the arrow keys to read each day.`}
      aria-orientation="horizontal"
      aria-valuemin="0"
      aria-valuemax=${n - 1}
      aria-valuenow=${shown}
      aria-valuetext=${`${points[shown].date}, close ${price(points[shown].close)}`}
      onKeyDown=${onKeyDown}
      onFocus=${() => setCursor((value) => (value === null ? start : value))}
      onBlur=${() => setCursor(null)}
      onPointerMove=${(event) => setCursor(nearest(event))}
      onPointerDown=${(event) => setCursor(nearest(event))}
      onPointerLeave=${(event) => {
        if (document.activeElement !== event.currentTarget) setCursor(null);
      }}
    >
      ${geo.ticks.map(
        (tick) => html`
          <g key=${tick}>
            <line class="chart-grid" x1=${MARGIN.left} x2=${width - MARGIN.right} y1=${y(tick)} y2=${y(tick)} />
            <text class="chart-tick" x=${width - MARGIN.right + 8} y=${y(tick)} dy="0.32em">${tickLabel(tick, geo.step)}</text>
          </g>
        `,
      )}
      ${geo.months.map((index) => {
        const month = Number(points[index].date.slice(5, 7));
        const label = month === 1 ? `${MONTHS[0]} ${points[index].date.slice(0, 4)}` : MONTHS[month - 1];
        return html`
          <g key=${index}>
            <line class="chart-axis-tick" x1=${x(index)} x2=${x(index)} y1=${HEIGHT - MARGIN.bottom} y2=${HEIGHT - MARGIN.bottom + 4} />
            <text class="chart-tick" x=${x(index)} y=${HEIGHT - 4} text-anchor=${x(index) > width - MARGIN.right - 24 ? "end" : "start"}>${label}</text>
          </g>
        `;
      })}
      <path class="chart-line" d=${geo.path} />
      ${refX !== null &&
      html`
        <line class="chart-reference" x1=${refX} x2=${refX} y1=${MARGIN.top - 6} y2=${HEIGHT - MARGIN.bottom} />
        <text class="chart-label" x=${labelLeft ? refX - 6 : refX + 6} y="11" text-anchor=${labelLeft ? "end" : "start"}>Analysis date</text>
      `}
      ${geo.entry >= 0 && html`<circle class="chart-entry" cx=${x(geo.entry)} cy=${y(points[geo.entry].close)} r="4.5" />`}
      ${active &&
      html`
        <line class="chart-cursor" x1=${x(cursor)} x2=${x(cursor)} y1=${MARGIN.top} y2=${HEIGHT - MARGIN.bottom} />
        <circle class="chart-cursor-dot" cx=${x(cursor)} cy=${y(active.close)} r="4" />
      `}
    </svg>
    <p class="chart-readout mono" aria-hidden="true">
      ${active ? html`<span>${active.date}</span><span>${price(active.close)}</span>` : html`<span>${points[0].date} to ${points[n - 1].date}</span>`}
    </p>
  `;
}

export function PriceChart({ ticker, tradeDate, isDemo }) {
  const [state, setState] = useState({ phase: "loading", data: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const box = useRef(null);
  const width = useWidth(box);

  useEffect(() => {
    let alive = true;
    setState({ phase: "loading", data: null, error: null });
    api
      .getQuotes(ticker, { start: addDays(tradeDate, -DAYS_BEFORE), end: addDays(tradeDate, DAYS_AFTER) })
      .then((data) => {
        if (!alive) return;
        const points = ((data && data.points) || [])
          .filter((point) => point && point.date && Number.isFinite(Number(point.close)))
          .map((point) => ({ date: String(point.date), close: Number(point.close) }))
          .sort((a, b) => a.date.localeCompare(b.date));
        setState({ phase: "ready", data: { ...data, points }, error: null });
      })
      .catch((error) => {
        if (alive) setState({ phase: "error", data: null, error });
      });
    return () => {
      alive = false;
    };
  }, [ticker, tradeDate, attempt]);

  const points = state.data ? state.data.points : [];
  const drawable = state.phase === "ready" && points.length >= 2;
  let reference = null;
  let entry = null;
  for (const point of points) {
    if (point.date <= tradeDate) reference = point;
    else if (!entry) entry = point;
  }
  const source = state.data && state.data.source === "demo" ? "simulated prices" : state.data && state.data.source ? `adjusted closes from ${state.data.source}` : "";

  return html`
    <figure class="chart" aria-labelledby="chart-title">
      <figcaption class="chart-head">
        <span class="label" id="chart-title">Price around the analysis date</span>
        ${isDemo && html`<span class="tag">Sample</span>`}
      </figcaption>
      <div class="chart-box" ref=${box}>
        ${state.phase === "loading" && html`<div class="chart-empty"><${Loading} label="Loading prices." /></div>`}
        ${state.phase === "error" &&
        html`
          <div class="chart-empty" role="alert">
            <p>${state.error.status === 404 ? `No price data for ${ticker} around this date.` : `The prices did not load. ${state.error.message || ""}`}</p>
            ${state.error.status !== 404 && html`<button type="button" class="button button-small" onClick=${() => setAttempt(attempt + 1)}>Try again</button>`}
          </div>
        `}
        ${state.phase === "ready" && !drawable && html`<div class="chart-empty"><p>Not enough price data around this date to draw a chart.</p></div>`}
        ${drawable && width > 0 && html`<${Plot} points=${points} tradeDate=${tradeDate} width=${width} ticker=${ticker} />`}
      </div>
      ${drawable &&
      html`
        <ul class="chart-notes">
          <li>
            <svg class="chart-key" viewBox="0 0 14 14" width="14" height="14" aria-hidden="true"><line class="chart-reference" x1="7" x2="7" y1="0" y2="14" /></svg>
            <span>
              Analysis date <span class="mono">${tradeDate}</span>${reference
                ? reference.date === tradeDate
                  ? html`, close <span class="mono">${price(reference.close)}</span>`
                  : html`, last close before it <span class="mono">${price(reference.close)}</span> on <span class="mono">${reference.date}</span>`
                : ""}
            </span>
          </li>
          <li>
            <svg class="chart-key" viewBox="0 0 14 14" width="14" height="14" aria-hidden="true"><circle class="chart-entry" cx="7" cy="7" r="4.5" /></svg>
            ${entry
              ? html`<span>Entry <span class="mono">${price(entry.close)}</span> on <span class="mono">${entry.date}</span>, the first close after the analysis date</span>`
              : html`<span>Entry: the first close after the analysis date. It has not traded yet.</span>`}
          </li>
        </ul>
        <details class="chart-table">
          <summary>Prices as a table${source ? ` (${source})` : ""}</summary>
          <div class="table-scroll chart-table-scroll" tabindex="0" role="region" aria-label="Daily closes, table">
            <table class="table">
              <thead>
                <tr><th scope="col">Date</th><th scope="col" class="cell-num">Close</th><th scope="col">Note</th></tr>
              </thead>
              <tbody>
                ${points.map(
                  (point) => html`
                    <tr key=${point.date}>
                      <td class="mono">${point.date}</td>
                      <td class="cell-num mono">${price(point.close)}</td>
                      <td>${reference && point.date === reference.date ? (point.date === tradeDate ? "Analysis date" : "Last close before the analysis date") : entry && point.date === entry.date ? "Entry" : ""}</td>
                    </tr>
                  `,
                )}
              </tbody>
            </table>
          </div>
        </details>
      `}
    </figure>
  `;
}
