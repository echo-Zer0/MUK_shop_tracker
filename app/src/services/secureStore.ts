import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Keychain from 'react-native-keychain';
import {Employee} from '../types';

const KEYCHAIN_SERVICE = 'com.shoptracker.auth';
const EMPLOYEE_KEY = 'shoptracker_employee_v1';
const RESET_STATE_KEY = 'shoptracker_reset_state_v2';

export interface SavedResetState {
  dsrNumber: string;
  resetToken: string;
}

export async function saveAuthSession(
  token: string,
  employee: Employee,
): Promise<void> {
  await Keychain.setGenericPassword('employee', token, {
    service: KEYCHAIN_SERVICE,
    accessible: Keychain.ACCESSIBLE.AFTER_FIRST_UNLOCK,
  });
  await AsyncStorage.setItem(EMPLOYEE_KEY, JSON.stringify(employee));
}

export async function getAuthToken(): Promise<string | null> {
  try {
    const creds = await Keychain.getGenericPassword({
      service: KEYCHAIN_SERVICE,
    });
    if (creds && creds.password) {
      return creds.password;
    }
    return null;
  } catch {
    return null;
  }
}

export async function getSavedEmployee(): Promise<Employee | null> {
  try {
    const raw = await AsyncStorage.getItem(EMPLOYEE_KEY);
    return raw ? (JSON.parse(raw) as Employee) : null;
  } catch {
    return null;
  }
}

export async function clearAuthSession(): Promise<void> {
  await Keychain.resetGenericPassword({service: KEYCHAIN_SERVICE}).catch(
    () => undefined,
  );
  await AsyncStorage.removeItem(EMPLOYEE_KEY).catch(() => undefined);
}

export async function saveResetState(state: SavedResetState): Promise<void> {
  await AsyncStorage.setItem(RESET_STATE_KEY, JSON.stringify(state));
}

export async function getResetState(): Promise<SavedResetState | null> {
  try {
    const raw = await AsyncStorage.getItem(RESET_STATE_KEY);
    return raw ? (JSON.parse(raw) as SavedResetState) : null;
  } catch {
    return null;
  }
}

export async function clearResetState(): Promise<void> {
  await AsyncStorage.removeItem(RESET_STATE_KEY).catch(() => undefined);
}
