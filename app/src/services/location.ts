import {PermissionsAndroid, Platform} from 'react-native';
import Geolocation from 'react-native-geolocation-service';
import {GPS_TIMEOUT_MS} from '../config';

export interface GpsCoords {
  lat: number;
  lng: number;
}

export async function requestLocationPermission(): Promise<boolean> {
  if (Platform.OS !== 'android') {
    const auth = await Geolocation.requestAuthorization('whenInUse');
    return auth === 'granted';
  }

  const already = await PermissionsAndroid.check(
    PermissionsAndroid.PERMISSIONS.ACCESS_FINE_LOCATION,
  );
  if (already) {
    return true;
  }

  const status = await PermissionsAndroid.request(
    PermissionsAndroid.PERMISSIONS.ACCESS_FINE_LOCATION,
    {
      title: 'Location Permission',
      message:
        'Shop Visit Tracker records your GPS location when visiting a shop so the admin can verify your visit distance.',
      buttonPositive: 'Allow',
      buttonNegative: 'Continue Without GPS',
    },
  );
  return status === PermissionsAndroid.RESULTS.GRANTED;
}

/**
 * Captures current GPS coordinates with a 10-second timeout.
 * Never rejects: returns null if permission is denied or GPS times out.
 */
export async function captureGpsBestEffort(): Promise<GpsCoords | null> {
  const granted = await requestLocationPermission();
  if (!granted) {
    return null;
  }

  return new Promise(resolve => {
    let settled = false;
    const hardTimer = setTimeout(() => {
      if (!settled) {
        settled = true;
        resolve(null);
      }
    }, GPS_TIMEOUT_MS + 500);

    Geolocation.getCurrentPosition(
      pos => {
        if (!settled) {
          settled = true;
          clearTimeout(hardTimer);
          resolve({
            lat: pos.coords.latitude,
            lng: pos.coords.longitude,
          });
        }
      },
      () => {
        if (!settled) {
          settled = true;
          clearTimeout(hardTimer);
          resolve(null);
        }
      },
      {
        enableHighAccuracy: true,
        timeout: GPS_TIMEOUT_MS,
        maximumAge: 15000,
      },
    );
  });
}
