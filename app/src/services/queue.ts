import AsyncStorage from '@react-native-async-storage/async-storage';
import NetInfo from '@react-native-community/netinfo';
import axios from 'axios';
import {AppState, AppStateStatus} from 'react-native';
import {getApiErrorMessage, isNetworkError} from '../api/client';
import {uploadVisitApi} from '../api/visits';
import {QueueItem} from '../types';
import {deleteLocalAudioFile} from './recorder';
import {getAuthToken} from './secureStore';

const QUEUE_STORAGE_KEY = 'visit_upload_queue_v1';

type QueueListener = (items: QueueItem[]) => void;

const listeners = new Set<QueueListener>();
let isWorkerRunning = false;
let rerunRequested = false;
let retryTimer: ReturnType<typeof setTimeout> | null = null;
let authExpiredCallback: (() => void) | null = null;

async function readQueue(): Promise<QueueItem[]> {
  try {
    const raw = await AsyncStorage.getItem(QUEUE_STORAGE_KEY);
    return raw ? (JSON.parse(raw) as QueueItem[]) : [];
  } catch {
    return [];
  }
}

async function writeQueue(items: QueueItem[]): Promise<void> {
  await AsyncStorage.setItem(QUEUE_STORAGE_KEY, JSON.stringify(items));
  listeners.forEach(cb => cb([...items]));
}

export function subscribeQueue(listener: QueueListener): () => void {
  listeners.add(listener);
  readQueue().then(items => listener(items));
  return () => {
    listeners.delete(listener);
  };
}

export async function getQueueItems(): Promise<QueueItem[]> {
  return readQueue();
}

export async function enqueueVisit(
  item: Omit<QueueItem, 'status' | 'attempts'>,
): Promise<{uploadedImmediately: boolean; error?: string}> {
  const newItem: QueueItem = {
    ...item,
    status: 'pending',
    attempts: 0,
  };
  const current = await readQueue();
  await writeQueue([...current, newItem]);

  const net = await NetInfo.fetch();
  if (!net.isConnected) {
    return {uploadedImmediately: false};
  }

  await processQueue(true);
  const after = await readQueue();
  const stillQueued = after.find(
    q => q.client_visit_id === item.client_visit_id,
  );
  if (!stillQueued) {
    return {uploadedImmediately: true};
  }
  return {
    uploadedImmediately: false,
    error: stillQueued.last_error,
  };
}

export async function discardQueuedItem(clientVisitId: string): Promise<void> {
  const current = await readQueue();
  const target = current.find(q => q.client_visit_id === clientVisitId);
  const filtered = current.filter(q => q.client_visit_id !== clientVisitId);
  await writeQueue(filtered);
  if (target) {
    await deleteLocalAudioFile(target.audio_path);
  }
}

function scheduleBackoffRetry(delayMs: number): void {
  if (retryTimer) {
    clearTimeout(retryTimer);
  }
  retryTimer = setTimeout(() => {
    processQueue(false).catch(() => undefined);
  }, delayMs);
}

export async function processQueue(forceIgnoreBackoff = false): Promise<void> {
  if (isWorkerRunning) {
    rerunRequested = true;
    return;
  }

  const token = await getAuthToken();
  if (!token) {
    return;
  }

  isWorkerRunning = true;
  try {
    const items = await readQueue();
    const now = Date.now();
    let shortestWaitMs: number | null = null;

    for (const item of items) {
      if (item.status === 'failed') {
        continue;
      }
      if (!forceIgnoreBackoff && item.next_retry_at && item.next_retry_at > now) {
        const wait = item.next_retry_at - now;
        shortestWaitMs =
          shortestWaitMs === null ? wait : Math.min(shortestWaitMs, wait);
        continue;
      }

      // Mark uploading
      const latestBefore = await readQueue();
      await writeQueue(
        latestBefore.map(q =>
          q.client_visit_id === item.client_visit_id
            ? {...q, status: 'uploading'}
            : q,
        ),
      );

      try {
        await uploadVisitApi(item);
        // Success: remove item and delete local audio file
        const latestAfter = await readQueue();
        await writeQueue(
          latestAfter.filter(q => q.client_visit_id !== item.client_visit_id),
        );
        await deleteLocalAudioFile(item.audio_path);
      } catch (err) {
        if (axios.isAxiosError(err) && err.response?.status === 401) {
          // Keep queued items on 401 and route to Login
          const latestOn401 = await readQueue();
          await writeQueue(
            latestOn401.map(q =>
              q.client_visit_id === item.client_visit_id
                ? {...q, status: 'pending'}
                : q,
            ),
          );
          if (authExpiredCallback) {
            authExpiredCallback();
          }
          return;
        }

        const latestErr = await readQueue();
        const message = getApiErrorMessage(err);

        if (
          axios.isAxiosError(err) &&
          err.response &&
          err.response.status >= 400 &&
          err.response.status < 500
        ) {
          // 4xx validation error (not 401): mark failed for user inspection/discard
          await writeQueue(
            latestErr.map(q =>
              q.client_visit_id === item.client_visit_id
                ? {
                    ...q,
                    status: 'failed',
                    attempts: q.attempts + 1,
                    last_error: message,
                  }
                : q,
            ),
          );
        } else if (isNetworkError(err) || true) {
          // Network or 5xx error: keep pending with exponential backoff
          const nextAttempts = item.attempts + 1;
          const backoffMs = Math.min(300000, 5000 * Math.pow(2, nextAttempts - 1));
          shortestWaitMs =
            shortestWaitMs === null
              ? backoffMs
              : Math.min(shortestWaitMs, backoffMs);

          await writeQueue(
            latestErr.map(q =>
              q.client_visit_id === item.client_visit_id
                ? {
                    ...q,
                    status: 'pending',
                    attempts: nextAttempts,
                    last_error: message,
                    next_retry_at: Date.now() + backoffMs,
                  }
                : q,
            ),
          );
        }
      }
    }

    if (shortestWaitMs !== null) {
      scheduleBackoffRetry(shortestWaitMs);
    }
  } finally {
    isWorkerRunning = false;
    if (rerunRequested) {
      rerunRequested = false;
      processQueue(false).catch(() => undefined);
    }
  }
}

export function startQueueListeners(onAuthExpired: () => void): () => void {
  authExpiredCallback = onAuthExpired;

  const unsubscribeNetInfo = NetInfo.addEventListener(state => {
    if (state.isConnected) {
      processQueue(true).catch(() => undefined);
    }
  });

  let prevAppState: AppStateStatus = AppState.currentState;
  const appStateSub = AppState.addEventListener('change', nextState => {
    if (
      (prevAppState === 'background' || prevAppState === 'inactive') &&
      nextState === 'active'
    ) {
      processQueue(true).catch(() => undefined);
    }
    prevAppState = nextState;
  });

  const intervalId = setInterval(() => {
    processQueue(false).catch(() => undefined);
  }, 30000);

  return () => {
    unsubscribeNetInfo();
    appStateSub.remove();
    clearInterval(intervalId);
    if (retryTimer) {
      clearTimeout(retryTimer);
      retryTimer = null;
    }
    authExpiredCallback = null;
  };
}
