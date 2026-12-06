import {apiClient} from './client';
import {Employee, ResetStatusValue} from '../types';

export interface LoginResponse {
  token: string;
  employee: Employee;
}

export async function loginApi(
  dsrNumber: string,
  password: string,
): Promise<LoginResponse> {
  const resp = await apiClient.post<LoginResponse>('/api/auth/login', {
    dsr_number: dsrNumber.trim(),
    password,
  });
  return resp.data;
}

export async function getMeApi(): Promise<Employee> {
  const resp = await apiClient.get<{employee: Employee}>('/api/me');
  return resp.data.employee;
}

export async function updateMeApi(payload: {
  name?: string;
  route_name?: string;
  dsr_number?: string;
}): Promise<Employee> {
  const resp = await apiClient.patch<{employee: Employee}>('/api/me', payload);
  return resp.data.employee;
}

export async function forgotPasswordApi(
  dsrNumber: string,
): Promise<{reset_token: string; message: string}> {
  const resp = await apiClient.post<{reset_token: string; message: string}>(
    '/api/auth/forgot-password',
    {dsr_number: dsrNumber.trim()},
  );
  return resp.data;
}

export async function resetStatusApi(
  resetToken: string,
): Promise<ResetStatusValue> {
  const resp = await apiClient.post<{status: ResetStatusValue}>(
    '/api/auth/reset-status',
    {reset_token: resetToken},
  );
  return resp.data.status;
}

export async function resetPasswordApi(
  resetToken: string,
  newPassword: string,
): Promise<void> {
  await apiClient.post('/api/auth/reset-password', {
    reset_token: resetToken,
    new_password: newPassword,
  });
}
