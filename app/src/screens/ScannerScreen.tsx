import React, {useRef, useState} from 'react';
import {
  ActivityIndicator,
  Linking,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import {NativeStackScreenProps} from '@react-navigation/native-stack';
import {
  Camera,
  useCameraDevice,
  useCameraPermission,
  useCodeScanner,
} from 'react-native-vision-camera';
import {v4 as uuidv4} from 'uuid';
import {getApiErrorMessage, isNetworkError} from '../api/client';
import {verifyQrApi} from '../api/visits';
import {
  BiomimeticBackdrop,
  OrganicIconOrb,
} from '../components/BiomimeticBackdrop';
import {QR_PREFIX} from '../config';
import {bioColors} from '../theme/biomimetic';
import {RootStackParamList} from '../types';

type Props = NativeStackScreenProps<RootStackParamList, 'Scanner'>;

export function ScannerScreen({navigation}: Props) {
  const {hasPermission, requestPermission} = useCameraPermission();
  const device = useCameraDevice('back');

  const [scanningActive, setScanningActive] = useState(true);
  const [verifying, setVerifying] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [offlineToken, setOfflineToken] = useState<string | null>(null);
  const lastInvalidAtRef = useRef<number>(0);

  const openRecorder = (params: {
    qrToken: string;
    shopName: string;
    shopLocation: string;
    managerName: string;
  }) => {
    navigation.replace('Recorder', {
      ...params,
      clientVisitId: uuidv4(),
      recordedAtClient: new Date().toISOString(),
    });
  };

  const handleValidToken = async (qrToken: string) => {
    setScanningActive(false);
    setVerifying(true);
    setStatusError(null);
    setOfflineToken(null);

    try {
      const shop = await verifyQrApi(qrToken);
      openRecorder({
        qrToken,
        shopName: shop.shop_name,
        shopLocation: shop.location,
        managerName: shop.manager_name,
      });
    } catch (err) {
      if (isNetworkError(err)) {
        setStatusError(
          'Offline: cannot verify shop details right now. You can retry or continue offline.',
        );
        setOfflineToken(qrToken);
      } else {
        setStatusError(getApiErrorMessage(err, 'Invalid or inactive shop QR.'));
      }
    } finally {
      setVerifying(false);
    }
  };

  const codeScanner = useCodeScanner({
    codeTypes: ['qr'],
    onCodeScanned: codes => {
      if (!scanningActive || verifying || codes.length === 0) {
        return;
      }
      const value = codes[0]?.value?.trim();
      if (!value) {
        return;
      }
      if (!value.startsWith(QR_PREFIX)) {
        const now = Date.now();
        if (now - lastInvalidAtRef.current > 1500) {
          lastInvalidAtRef.current = now;
          setStatusError('Not a shop QR code');
        }
        return;
      }
      const qrToken = value.slice(QR_PREFIX.length).trim();
      if (!qrToken) {
        setStatusError('Not a shop QR code');
        return;
      }
      handleValidToken(qrToken);
    },
  });

  if (!hasPermission) {
    return (
      <View style={styles.centerBox}>
        <BiomimeticBackdrop />
        <View style={styles.permissionCard}>
          <OrganicIconOrb size={40} />
          <Text style={styles.title}>Camera Access Required</Text>
          <Text style={styles.desc}>
            Camera permission is needed to scan the shop&apos;s QR code before
            recording a visit.
          </Text>
          <TouchableOpacity
            style={styles.primaryBtn}
            accessibilityRole="button"
            accessibilityLabel="Allow Camera"
            onPress={async () => {
              const granted = await requestPermission();
              if (!granted) {
                Linking.openSettings().catch(() => undefined);
              }
            }}>
            <Text style={styles.primaryBtnText}>Allow Camera</Text>
          </TouchableOpacity>
        </View>
      </View>
    );
  }

  if (!device) {
    return (
      <View style={styles.centerBox}>
        <BiomimeticBackdrop />
        <View style={styles.permissionCard}>
          <Text style={styles.title}>No Back Camera Found</Text>
          <Text style={styles.desc}>
            Could not initialize the device camera for QR scanning.
          </Text>
        </View>
      </View>
    );
  }

  return (
    <View style={styles.container}>
      <Camera
        style={StyleSheet.absoluteFill}
        device={device}
        isActive={scanningActive && !verifying}
        codeScanner={codeScanner}
      />

      <View style={styles.overlayTop}>
        <Text style={styles.overlayTitle}>Point camera at Shop QR</Text>
        {statusError ? (
          <View style={styles.errorBanner}>
            <Text style={styles.errorText}>{statusError}</Text>
          </View>
        ) : null}
      </View>

      {verifying ? (
        <View style={styles.overlayBottom}>
          <ActivityIndicator color={bioColors.cyan} size="large" />
          <Text style={styles.verifyingText}>Verifying shop QR...</Text>
        </View>
      ) : !scanningActive ? (
        <View style={styles.overlayBottom}>
          {offlineToken ? (
            <TouchableOpacity
              style={styles.primaryBtn}
              accessibilityRole="button"
              accessibilityLabel="Record Offline Anyway"
              onPress={() =>
                openRecorder({
                  qrToken: offlineToken,
                  shopName: 'Offline Shop (verifies on upload)',
                  shopLocation: 'Offline mode',
                  managerName: '',
                })
              }>
              <Text style={styles.primaryBtnText}>Record Offline Anyway</Text>
            </TouchableOpacity>
          ) : null}
          <TouchableOpacity
            style={styles.secondaryBtn}
            accessibilityRole="button"
            accessibilityLabel="Scan Again"
            onPress={() => {
              setStatusError(null);
              setOfflineToken(null);
              setScanningActive(true);
            }}>
            <Text style={styles.secondaryBtnText}>Scan Again</Text>
          </TouchableOpacity>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {flex: 1, backgroundColor: '#000000'},
  centerBox: {
    flex: 1,
    justifyContent: 'center',
    padding: 24,
    backgroundColor: bioColors.deep,
  },
  permissionCard: {
    backgroundColor: bioColors.cardBg,
    borderColor: bioColors.cardBorder,
    borderWidth: 1,
    borderRadius: 24,
    padding: 24,
    gap: 12,
  },
  title: {fontSize: 20, fontWeight: '600', color: bioColors.textPrimary},
  desc: {fontSize: 15, color: bioColors.textMuted, marginBottom: 8},
  overlayTop: {
    position: 'absolute',
    top: 24,
    left: 16,
    right: 16,
    alignItems: 'center',
  },
  overlayTitle: {
    backgroundColor: 'rgba(0, 30, 60, 0.85)',
    borderColor: bioColors.buttonBorder,
    borderWidth: 1,
    color: bioColors.textPrimary,
    fontSize: 16,
    fontWeight: '600',
    paddingHorizontal: 18,
    paddingVertical: 10,
    borderRadius: 9999,
  },
  errorBanner: {
    marginTop: 12,
    backgroundColor: 'rgba(72, 12, 20, 0.92)',
    borderColor: bioColors.dangerBorder,
    borderWidth: 1,
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 16,
  },
  errorText: {
    color: bioColors.dangerText,
    fontWeight: '600',
    textAlign: 'center',
  },
  overlayBottom: {
    position: 'absolute',
    bottom: 32,
    left: 20,
    right: 20,
    gap: 10,
  },
  verifyingText: {
    color: bioColors.textPrimary,
    textAlign: 'center',
    fontWeight: '600',
    marginTop: 8,
  },
  primaryBtn: {
    backgroundColor: bioColors.buttonBg,
    borderColor: bioColors.buttonBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 12,
    paddingHorizontal: 20,
    alignItems: 'center',
  },
  primaryBtnText: {
    color: bioColors.textPrimary,
    fontSize: 15,
    fontWeight: '600',
  },
  secondaryBtn: {
    backgroundColor: 'rgba(0, 30, 60, 0.9)',
    borderColor: bioColors.secondaryBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 12,
    paddingHorizontal: 20,
    alignItems: 'center',
  },
  secondaryBtnText: {
    color: bioColors.textPrimary,
    fontSize: 15,
    fontWeight: '600',
  },
});
