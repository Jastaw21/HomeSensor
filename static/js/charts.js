// Plotly chart builders. Plotly itself is loaded globally from the CDN in index.html.
import {extent, withGaps} from './data.js';

const bodyStyle = window.getComputedStyle(document.body);
const muted = bodyStyle.getPropertyValue('--muted');
const border = bodyStyle.getPropertyValue('--border');

const LAYOUT_BASE = {
    paper_bgcolor: 'transparent',
    plot_bgcolor: 'transparent',
    autosize: true,
    font: {color: muted, size: 12, family: 'Roboto, sans-serif'},
    margin: {t: 25, r: 25, b: 25, l: 25},
    xaxis: {
        gridcolor: 'transparent', linecolor: border, type: 'date',
        tickformat: '%H:%M\n%d %b',
        hoverformat: '%d %b %H:%M'
    },
    yaxis: {gridcolor: border, linecolor: border},
    hovermode: 'x unified',
    legend: {
        orientation: 'h',
        x: 0.5,
        xanchor: 'center',
        y: -0.15,
        yanchor: 'top',
        font: {color: muted}
    },
    showlegend: true,
    dragmode: false,
};
const PLOT_CONFIG = {responsive: true, displayModeBar: false};
const COLORS = ['#125FC3', '#6EF838', '#F59E0B', '#EF4444', '#8B5CF6', '#12C35A'];
const RANGE_FILL_COLOUR = 'rgba(14, 122, 212, 0.16)';
const RANGE_EDGE = {color: '#000', width: 0.5};
const AXIS_PADDING = 0.15;

const colourFor = sensorId => COLORS[Math.abs(sensorId - 1) % COLORS.length];

// y-axis range covering the values, at least minSpan wide, with some padding
export function axisRange(values, minSpan) {
    const e = extent(values);
    if (!e) return null;
    let [min, max] = e;
    if (max - min < minSpan) {
        const mid = (min + max) / 2;
        min = mid - minSpan / 2;
        max = mid + minSpan / 2;
    }
    const pad = (max - min) * AXIS_PADDING;
    return [min - pad, max + pad];
}

// null breaks the line (Plotly doesn't join across nulls unless told to)
const value = (row, field) => (row.gap ? null : row[field]);

// yValues: an array of arrays (one per trace); xaxis: overrides for the x axis layout
function draw(elementId, traces, yValues, minSpan, xaxis = {}) {
    const layout = structuredClone(LAYOUT_BASE);
    Object.assign(layout.xaxis, xaxis);
    const range = axisRange(yValues.flat(), minSpan);
    if (range) layout.yaxis.range = range;
    // react updates the existing plot in place, rather than tearing it down
    Plotly.react(elementId, traces, layout, PLOT_CONFIG);
}

// one line per sensor
// options: {field, label, unit, minSpan, dash, markers}
export function lineChart(elementId, groups, {field, label, unit, minSpan, dash, markers = false}) {
    const traces = [];
    const yValues = [];

    for (const [name, g] of groups) {
        const rows = withGaps(g.rows);
        const y = rows.map(r => value(r, field));
        yValues.push(y);
        traces.push({
            x: rows.map(r => r.time), y, name: `${name} ${label}`,
            mode: markers ? 'lines+markers' : 'lines', line: {color: colourFor(g.id), width: 2, dash},
            marker: {size: 5},
            hovertemplate: `%{y:.1f}${unit}`
        });
    }
    draw(elementId, traces, yValues, minSpan);
}

// The band as one closed outline per unbroken stretch (along the highs, back along the lows),
// separated by nulls. fill: 'toself' closes each stretch on its own, so the band breaks at gaps
// ('tonexty' between a min and a max trace would bridge them with a big wedge).
function bandOutline(x, lows, highs) {
    const out = {x: [], y: []};
    let start = 0;
    for (let i = 0; i <= x.length; i++) {
        if (i < x.length && highs[i] !== null) continue;
        if (i > start) {
            if (out.x.length) out.x.push(null), out.y.push(null);
            out.x.push(...x.slice(start, i), ...x.slice(start, i).reverse());
            out.y.push(...highs.slice(start, i), ...lows.slice(start, i).reverse());
        }
        start = i + 1;
    }
    return out;
}

// a shaded min-max band plus an average line per sensor
// options: {min, max, avg, label, unit, minSpan, xaxis}
export function rangeChart(elementId, groups, {min, max, avg, label, unit, minSpan, xaxis}) {
    const traces = [];
    const yValues = [];

    for (const [name, g] of groups) {
        const rows = withGaps(g.rows);
        const x = rows.map(r => r.time);
        const lows = rows.map(r => value(r, min));
        const highs = rows.map(r => value(r, max));
        yValues.push(lows, highs);

        traces.push(
            {
                ...bandOutline(x, lows, highs), name: `${name} range`,
                mode: 'lines', line: RANGE_EDGE, fill: 'toself', fillcolor: RANGE_FILL_COLOUR,
                showlegend: false, hoverinfo: 'skip'
            },
            {
                x, y: rows.map(r => value(r, avg)), name: `${name} avg ${label}`,
                mode: 'lines', line: {color: colourFor(g.id), width: 2},
                hovertemplate: `%{y:.1f}${unit}`
            },
        );
    }
    draw(elementId, traces, yValues, minSpan, xaxis);
}
