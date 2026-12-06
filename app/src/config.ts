/**
 * Central application configuration.
 * API_BASE_URL defaults to http://localhost:5000 for USB debugging with `adb reverse tcp:5000 tcp:5000`.
 */
export const API_BASE_URL = 'http://localhost:5000';

export const QR_PREFIX = 'SHOPTRACK:';
export const MAX_RECORDING_SECONDS = 60;
export const MIN_RECORDING_SECONDS = 3;
export const GPS_TIMEOUT_MS = 10000;
