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
