// Dashboard entry point.
// load() hits the network (start, Refresh button, timer); render() redraws from
// the cached state, so changing a filter is instant and makes no requests.
import {AuthError, getAbsHumidity, getConsolidated, getDaily, getOutdoor, getRecords, getSensors, logout} from './api.js';
import {filterBy, groupBySensor, normalise} from './data.js';
import {lineChart, rangeChart} from './charts.js';
import {fillSensorFilter, setStatus, updateLatest, updateRecords} from './cards.js';

const HISTORY_HOURS = 168;           // 7 days, the most the range filter can show; the Daily tab covers longer
const REFRESH_MS = 5 * 60_000;

const sensorFilter = document.getElementById('sensor-filter');
const rangeFilter = document.getElementById('range-filter');
const outdoorSensorFilter = document.getElementById('outdoor-filter');

const state = {granular: [], daily: [], records: [], outdoor: [], absHumidity: [], loadedAt: null};
let inFlight = null;

// overlapping calls share one request, so an older response can't overwrite a newer one
function load() {
    inFlight ??= (async () => {
        setStatus('Loading...');
        const [granular, daily, records, outdoor, absHumidity, indoorSensors, outdoorSensors] = await Promise.all([
            getConsolidated(HISTORY_HOURS), getDaily(), getRecords(), getOutdoor(HISTORY_HOURS),
            getAbsHumidity(HISTORY_HOURS), getSensors(), getSensors('camera'),
        ]);
        state.granular = normalise(granular);
        state.daily = normalise(daily);
        state.records = records;
        state.outdoor = normalise(outdoor);
        state.absHumidity = normalise(absHumidity);
        state.loadedAt = new Date();
        fillSensorFilter(sensorFilter, indoorSensors);
        fillSensorFilter(outdoorSensorFilter, outdoorSensors);
    })().finally(() => {
        inFlight = null;
    });
    return inFlight;
}

function render() {
    const sensor = sensorFilter.value;
    const outdoorsensor = outdoorSensorFilter.value;
    const granular = filterBy(state.granular, {sensor, hours: Number(rangeFilter.value)});
    const outdoor = filterBy(state.outdoor, {sensor: outdoorsensor, hours: Number(rangeFilter.value)});
    const granularGroups = groupBySensor(granular);
    const outdoorGroups = groupBySensor(outdoor);
    const dailyGroups = groupBySensor(filterBy(state.daily, {sensor}));

    lineChart('temps-overview', granularGroups, {field: 'temp', label: 'temp', unit: '°C', minSpan: 10});
    lineChart('humidity-overview', granularGroups, {
        field: 'humidity', label: 'humidity', unit: '%', minSpan: 30, dash: 'dot'
    });
    // always the full 7 days: 6-hour points over a 12-hour range would be one or two dots
    lineChart('abs-humidity-graph', groupBySensor(filterBy(state.absHumidity, {sensor})), {
        field: 'abs_humidity', label: 'abs humidity', unit: ' g/m³', minSpan: 4, markers: true
    });
    lineChart('outdoor-graph', outdoorGroups, {
        field: 'temp', label: 'temperature', unit: '°C', minSpan: 10
    });
    rangeChart('daily-graph', dailyGroups, {
        min: 'temp_min', max: 'temp_max', avg: 'temp_avg', label: 'temp', unit: '°C', minSpan: 10
    });
    rangeChart('daily-humidity-graph', dailyGroups, {
        min: 'humidity_min', max: 'humidity_max', avg: 'humidity_avg', label: 'humidity', unit: '%', minSpan: 30
    });

    updateLatest(granular);
    updateRecords(state.records);
    setStatus(`${granular.length} readings · updated ${state.loadedAt.toLocaleTimeString()}`);
}

function showError(err) {
    if (err instanceof AuthError) return;   // already redirecting to /login
    console.error(err);
    setStatus(`Couldn't load data: ${err.message}`, true);
}

async function refresh() {
    try {
        await load();
        render();
    } catch (err) {
        showError(err);
    }
}

function rerender() {
    if (!state.loadedAt) return;            // nothing loaded yet; load() will render
    try {
        render();
    } catch (err) {
        showError(err);
    }
}

// Chart tabs. Plotly can't measure a hidden chart, so resize a panel's charts when it's shown.
const TAB_KEY = 'dashboard-tab';
const tabs = [...document.querySelectorAll('[role="tab"]')];

function showTab(tab) {
    for (const t of tabs) {
        const selected = t === tab;
        t.setAttribute('aria-selected', String(selected));
        document.getElementById(t.getAttribute('aria-controls')).hidden = !selected;
    }
    const panel = document.getElementById(tab.getAttribute('aria-controls'));
    for (const chart of panel.querySelectorAll('.chart.js-plotly-plot')) Plotly.Plots.resize(chart);
    localStorage.setItem(TAB_KEY, tab.id);
}

for (const tab of tabs) tab.addEventListener('click', () => showTab(tab));
const savedTab = tabs.find(t => t.id === localStorage.getItem(TAB_KEY));
if (savedTab) showTab(savedTab);

sensorFilter.addEventListener('change', rerender);
outdoorSensorFilter.addEventListener('change', rerender);
rangeFilter.addEventListener('change', rerender);
document.getElementById('refresh').addEventListener('click', refresh);
document.getElementById('logout').addEventListener('click', async () => {
    await logout();
    location.replace('/login');
});

// phones pause timers in background tabs, so catch up when the page is shown again
document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && Date.now() - state.loadedAt >= REFRESH_MS) refresh();
});

refresh();
setInterval(refresh, REFRESH_MS);
