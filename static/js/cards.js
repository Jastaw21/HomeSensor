// Text cards, status line and the sensor filter.
import {fmt, latest, parseUtcTimestamp, sensorName} from './data.js';

const $ = id => document.getElementById(id);
const STALE_AFTER_MS = 15 * 60_000;   // readings arrive every 5 min

const RECORDS = [
    {type: 'high_temp', value: 'record-high-value', date: 'record-ht-date', unit: '°C'},
    {type: 'low_temp', value: 'record-low-value', date: 'record-lt-date', unit: '°C'},
    {type: 'high_humidity', value: 'record-high-h-value', date: 'record-hh-date', unit: '%'},
    {type: 'low_humidity', value: 'record-low-h-value', date: 'record-lh-date', unit: '%'},
];

export function setStatus(text, isError = false) {
    const el = $('status');
    el.textContent = text;
    el.classList.toggle('error', isError);
}

function formatTime(date) {
    if (!date) return 'N/A';
    const isToday = date.toDateString() === new Date().toDateString();
    return isToday ? date.toLocaleTimeString() : date.toLocaleString();
}

export function updateLatest(rows) {
    const newest = latest(rows);
    $('timestamp-value').textContent = formatTime(newest?.time);
    $('temp-value').textContent = fmt(newest?.temp, '°C');
    $('humidity-value').textContent = fmt(newest?.humidity, '%');

    const stale = !newest || Date.now() - newest.time.getTime() > STALE_AFTER_MS;
    $('timestamp-value').classList.toggle('stale', stale);
}

export function updateRecords(records) {
    for (const {type, value, date, unit} of RECORDS) {
        const record = records.find(r => r.type === type);
        $(value).textContent = fmt(record?.value, unit);
        $(date).textContent = record?.timestamp ? parseUtcTimestamp(record.timestamp).toLocaleString() : 'N/A';
    }
}

// rebuild the options, keeping the current selection if that sensor still exists
export function fillSensorFilter(select, sensors) {
    const current = select.value;
    const names = [...new Set(sensors.map(sensorName))];

    select.replaceChildren(new Option('All sensors', 'all'));
    for (const name of names) select.add(new Option(name, name));
    select.value = names.includes(current) ? current : 'all';
}
