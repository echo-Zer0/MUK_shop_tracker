export interface Employee {
  id: number;
  name: string;
  phone?: string;
  route_name?: string;
}

export interface DsrShop {
  id: number;
  shop_name: string;
  location: string;
  agent_number: string;
  manager_name: string;
  manager_phone: string;
  manager_details: string;
  is_active: boolean;
}

export interface DsrReportInput {
  cash_in: number;
  cash_out: number;
  kyc_today: number;
  kyc_till_date: number;
  today_agent_hit: number;
  retail_merchant_till_date: number;
  today_txn_target: number;
  today_txn_achieved: number;
}

export interface VerifiedShop {
  shop_id: number;
  shop_name: string;
  location: string;
  manager_name: string;
}

export interface VisitSummary {
  id: number;
  client_visit_id: string;
  shop_id: number;
  shop_name: string;
  location: string;
  duration_seconds: number;
  flags: string[];
  visit_time: string;
  received_at: string;
  day_of_week: string;
  local_date: string;
  local_time: string;
}

export type QueueStatus = 'pending' | 'uploading' | 'failed';

export interface QueueItem {
  client_visit_id: string;
  qr_token: string;
  shop_name: string;
  shop_location: string;
  audio_path: string;
  duration_seconds: number;
  recorded_at_client: string;
  gps_lat?: number;
  gps_lng?: number;
  status: QueueStatus;
  attempts: number;
  last_error?: string;
  next_retry_at?: number;
}

export type ResetStatusValue =
  | 'pending'
  | 'approved'
  | 'rejected'
  | 'used'
  | 'expired';

export type RootStackParamList = {
  Login: undefined;
  ForgotPassword: undefined;
  Home: undefined;
  Scanner: undefined;
  Recorder: {
    qrToken: string;
    shopName: string;
    shopLocation: string;
    managerName: string;
    clientVisitId: string;
    recordedAtClient: string;
  };
  PendingUploads: undefined;
  DailyReport: undefined;
};
