// Thin wrapper around fetch for the dashboard API.
// A 401 means the session has expired, so send the user back to the login page.

export class AuthError extends Error {
}

async function request(url, {params, ...options} = {}) {
    const query = params ? `?${new URLSearchParams(params)}` : '';
    const res = await fetch(url + query, options);

    if (res.status === 401) {
        location.replace('/login');
        throw new AuthError('Not logged in');
    }
    if (!res.ok) throw new Error(`API error ${res.status}: ${res.statusText}`);
    return res.json();
}

// readings for the last `hours`, averaged into buckets sized for that span (raw up to 2 days)
export const getConsolidated = hours => request('/api/data/consol', {params: {hours}});
export const getDaily = () => request('/api/data/daily');
export const getRecords = () => request('/api/data/records');
// no type: every sensor but the cameras
export const getSensors = sensor_type => request('/api/data/sensors', sensor_type ? {params: {sensor_type}} : {});
// mean absolute humidity per sensor per 6h UTC bucket; timestamp is the bucket start
export const getAbsHumidity = hours => request('/api/data/absolute-humidity', {params: {hours, bucket_hours: 6}});
export const getOutdoor = hours => request('/api/data/outdoor', {params: {hours}});

export const logout = () => fetch('/auth/logout', {method: 'POST'});
