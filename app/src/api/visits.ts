import {Platform} from 'react-native';
import {apiClient} from './client';
import {
  DsrReportInput,
  DsrShop,
  QueueItem,
  VerifiedShop,
  VisitSummary,
} from '../types';

export async function verifyQrApi(qrToken: string): Promise<VerifiedShop> {
  const resp = await apiClient.post<VerifiedShop>('/api/qr/verify', {
    qr_token: qrToken,
  });
  return resp.data;
}

export async function uploadVisitApi(item: QueueItem): Promise<VisitSummary> {
  const form = new FormData();
  form.append('qr_token', item.qr_token);
  form.append('client_visit_id', item.client_visit_id);
  form.append('duration_seconds', String(item.duration_seconds));
  form.append('recorded_at_client', item.recorded_at_client);

  if (item.gps_lat !== undefined && item.gps_lng !== undefined) {
    form.append('gps_lat', String(item.gps_lat));
    form.append('gps_lng', String(item.gps_lng));
  }

  const fileUri =
    Platform.OS === 'android' && !item.audio_path.startsWith('file://')
      ? `file://${item.audio_path}`
      : item.audio_path;

  form.append('audio', {
    uri: fileUri,
    type: 'audio/mp4',
    name: 'visit.m4a',
  } as unknown as Blob);

  const resp = await apiClient.post<{visit: VisitSummary}>('/api/visits', form, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
    timeout: 60000,
  });
  return resp.data.visit;
}

export async function getMyVisitsApi(limit = 5): Promise<VisitSummary[]> {
  const resp = await apiClient.get<{visits: VisitSummary[]}>(
    `/api/visits/mine?limit=${limit}`,
  );
  return resp.data.visits;
}

export async function getMyShopsApi(): Promise<DsrShop[]> {
  const resp = await apiClient.get<{shops: DsrShop[]}>('/api/dsr/shops');
  return resp.data.shops;
}

export async function updateDsrShopApi(
  shopId: number,
  payload: {
    shop_name?: string;
    location?: string;
    agent_number?: string;
    manager_name?: string;
    manager_details?: string;
  },
): Promise<DsrShop> {
  const resp = await apiClient.patch<{shop: DsrShop}>(
    `/api/shops/${shopId}`,
    payload,
  );
  return resp.data.shop;
}

export async function submitDsrReportApi(
  payload: DsrReportInput,
): Promise<void> {
  await apiClient.post('/api/dsr/reports', payload);
}
