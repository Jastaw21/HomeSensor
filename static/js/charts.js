// Plotly chart builders. Plotly itself is loaded globally from the CDN in index.html.
import {extent} from './data.js';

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

// yValues: an array of arrays (one per trace)
function draw(elementId, traces, yValues, minSpan) {
    const layout = structuredClone(LAYOUT_BASE);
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
        const y = g.rows.map(r => r[field]);
        yValues.push(y);
        traces.push({
            x: g.rows.map(r => r.time), y, name: `${name} ${label}`,
            mode: markers ? 'lines+markers' : 'lines', line: {color: colourFor(g.id), width: 2, dash},
            marker: {size: 5},
            hovertemplate: `%{y:.1f}${unit}`
        });
    }
    draw(elementId, traces, yValues, minSpan);
}

// a shaded min-max band plus an average line per sensor
// options: {min, max, avg, label, unit, minSpan}
export function rangeChart(elementId, groups, {min, max, avg, label, unit, minSpan}) {
    const traces = [];
    const yValues = [];

    for (const [name, g] of groups) {
        const x = g.rows.map(r => r.time);
        const lows = g.rows.map(r => r[min]);
        const highs = g.rows.map(r => r[max]);
        yValues.push(lows, highs);

        // the max trace fills down to the min trace drawn just before it
        traces.push(
            {
                x, y: lows, name: `${name} min`,
                mode: 'lines', line: RANGE_EDGE, showlegend: false, hoverinfo: 'skip'
            },
            {
                x, y: highs, name: `${name} max`,
                mode: 'lines', line: RANGE_EDGE, fill: 'tonexty', fillcolor: RANGE_FILL_COLOUR,
                showlegend: false, hoverinfo: 'skip'
            },
            {
                x, y: g.rows.map(r => r[avg]), name: `${name} avg ${label}`,
                mode: 'lines', line: {color: colourFor(g.id), width: 2},
                hovertemplate: `%{y:.1f}${unit}`
            },
        );
    }
    draw(elementId, traces, yValues, minSpan);
}
