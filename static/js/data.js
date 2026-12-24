// Pure data helpers: no DOM, no network.

export function sensorName(sensor) {
    if (!sensor) return 'Unknown sensor';
    return sensor.name || `Sensor ${sensor.id}`;
}

// the API returns naive UTC timestamps, so add a Z if there's no timezone
export function parseUtcTimestamp(timestamp) {
    if (!timestamp) return null;
    const hasTimezone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(timestamp);
    return new Date(hasTimezone ? timestamp : `${timestamp}Z`);
}

// parse each row's timestamp and sensor name once, up front
export function normalise(rows) {
    return rows.map(r => ({
        ...r,
        time: parseUtcTimestamp(r.timestamp),
        sensorId: r.sensor?.id ?? r.sensor_id ?? 0,
        sensorName: sensorName(r.sensor),
    }));
}

// sensor: a sensor name or 'all'; hours: 0 for no time limit
export function filterBy(rows, {sensor = 'all', hours = 0} = {}) {
    const cutoff = hours > 0 ? Date.now() - hours * 3600_000 : -Infinity;
    return rows.filter(r =>
        (sensor === 'all' || r.sensorName === sensor) && r.time?.getTime() >= cutoff
    );
}

// Map of sensor name -> {id, rows}, in first-seen order
export function groupBySensor(rows) {
    const groups = new Map();
    for (const r of rows) {
        if (!groups.has(r.sensorName)) groups.set(r.sensorName, {id: r.sensorId, rows: []});
        groups.get(r.sensorName).rows.push(r);
    }
    return groups;
}

// [min, max] of the finite values, or null if there are none.
// A loop rather than Math.min(...values), which overflows the stack on big arrays.
export function extent(values) {
    let min = Infinity, max = -Infinity;
    for (const v of values) {
        if (!Number.isFinite(v)) continue;
        if (v < min) min = v;
        if (v > max) max = v;
    }
    return min <= max ? [min, max] : null;
}

export function latest(rows) {
    let newest = null;
    for (const r of rows) {
        if (r.time && (!newest || r.time > newest.time)) newest = r;
    }
    return newest;
}

export const fmt = (value, unit) => (Number.isFinite(value) ? `${value.toFixed(1)} ${unit}` : 'N/A');

const GAP_FACTOR = 3;   // a gap is 3x a series' usual spacing (15 min for raw readings, 3 days for daily rows)

// The rows with a {time, gap: true} row added inside every gap, which charts plot as null so the line breaks.
// "Usual spacing" is the median time between rows, so it suits raw readings, any bucket size, and daily rows.
export function withGaps(rows) {
    const sorted = [...rows].sort((a, b) => a.time - b.time);
    const steps = sorted.slice(1).map((r, i) => r.time - sorted[i].time).sort((a, b) => a - b);
    if (!steps.length) return sorted;
    const limit = steps[Math.floor(steps.length / 2)] * GAP_FACTOR;

    const out = [sorted[0]];
    for (let i = 1; i < sorted.length; i++) {
        const prev = sorted[i - 1].time, next = sorted[i].time;
        if (next - prev > limit) out.push({time: new Date((prev.getTime() + next.getTime()) / 2), gap: true});
        out.push(sorted[i]);
    }
    return out;
}

const DAY_MS = 86_400_000;

// days between the oldest and newest row
export function spanDays(rows) {
    const e = extent(rows.map(r => r.time?.getTime()));
    return e ? (e[1] - e[0]) / DAY_MS : 0;
}

// Monday 00:00 UTC of the week `date` is in
function weekStart(date) {
    const day = Math.floor(date.getTime() / DAY_MS);   // days since 1 Jan 1970, a Thursday
    return new Date((day - (day + 3) % 7) * DAY_MS);
}

const COMBINE = {
    min: values => Math.min(...values),
    max: values => Math.max(...values),
    avg: values => values.reduce((a, b) => a + b, 0) / values.length,
};

// Daily range rows to one row per sensor per week (Monday-Sunday, UTC): for every field ending
// in _min, _max or _avg, the week's lowest min, highest max and mean of the daily averages.
// Missing values are skipped; time is the start of the week.
export function weeklyRanges(rows) {
    const weeks = new Map();
    for (const r of rows) {
        const time = weekStart(r.time);
        const key = `${r.sensorId}|${time.getTime()}`;
        if (!weeks.has(key)) weeks.set(key, {base: r, time, days: []});
        weeks.get(key).days.push(r);
    }
    return [...weeks.values()].map(({base, time, days}) => {
        const week = {sensor: base.sensor, sensorId: base.sensorId, sensorName: base.sensorName, time, days: days.length};
        for (const field of Object.keys(base)) {
            const kind = field.match(/_(min|max|avg)$/)?.[1];
            if (!kind) continue;
            const values = days.map(d => d[field]).filter(Number.isFinite);
            week[field] = values.length ? COMBINE[kind](values) : null;
        }
        return week;
    });
}
