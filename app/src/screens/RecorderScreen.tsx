import React, {useCallback, useEffect, useRef, useState} from 'react';
import {
  ActivityIndicator,
  Alert,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import {NativeStackScreenProps} from '@react-navigation/native-stack';
import {
  BiomimeticBackdrop,
  OrganicIconOrb,
} from '../components/BiomimeticBackdrop';
import {MAX_RECORDING_SECONDS, MIN_RECORDING_SECONDS} from '../config';
import {captureGpsBestEffort, GpsCoords} from '../services/location';
import {enqueueVisit} from '../services/queue';
import {
  buildVisitAudioPath,
  deleteLocalAudioFile,
  requestMicrophonePermission,
  startAudioPlayback,
  startAudioRecording,
  stopAudioPlayback,
  stopAudioRecording,
} from '../services/recorder';
import {bioColors} from '../theme/biomimetic';
import {RootStackParamList} from '../types';

type Props = NativeStackScreenProps<RootStackParamList, 'Recorder'>;

export function RecorderScreen({route, navigation}: Props) {
  const {
    qrToken,
    shopName,
    shopLocation,
    managerName,
    clientVisitId,
    recordedAtClient,
  } = route.params;

  const [gpsStatus, setGpsStatus] = useState<'loading' | 'ready' | 'none'>(
    'loading',
  );
  const [coords, setCoords] = useState<GpsCoords | null>(null);

  const [isRecording, setIsRecording] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [recordedSec, setRecordedSec] = useState(0);
  const [audioPath, setAudioPath] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const elapsedRef = useRef(0);
  const isStoppingRef = useRef(false);

  useEffect(() => {
    let mounted = true;
    captureGpsBestEffort().then(result => {
      if (!mounted) {
        return;
      }
      if (result) {
        setCoords(result);
        setGpsStatus('ready');
      } else {
        setGpsStatus('none');
      }
    });
    return () => {
      mounted = false;
    };
  }, []);

  const clearCountdownTimer = () => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
  };

  const handleStopRecording = useCallback(async () => {
    if (isStoppingRef.current) {
      return;
    }
    isStoppingRef.current = true;
    clearCountdownTimer();
    try {
      await stopAudioRecording();
      setIsRecording(false);
      setRecordedSec(elapsedRef.current);
      if (elapsedRef.current < MIN_RECORDING_SECONDS) {
        setError(
          `Recording too short (${elapsedRef.current}s). Minimum is ${MIN_RECORDING_SECONDS} seconds.`,
        );
      }
    } catch {
      setIsRecording(false);
    } finally {
      isStoppingRef.current = false;
    }
  }, []);

  useEffect(() => {
    return () => {
      clearCountdownTimer();
      stopAudioPlayback().catch(() => undefined);
      stopAudioRecording().catch(() => undefined);
    };
  }, []);

  const handleStartRecording = async () => {
    setError(null);
    const granted = await requestMicrophonePermission();
    if (!granted) {
      setError('Microphone permission is required to record your visit note.');
      return;
    }

    if (isPlaying) {
      await stopAudioPlayback();
      setIsPlaying(false);
    }
    if (audioPath) {
      await deleteLocalAudioFile(audioPath);
    }

    const targetPath = buildVisitAudioPath(clientVisitId);
    try {
      const startedPath = await startAudioRecording(targetPath);
      setAudioPath(startedPath || targetPath);
      setRecordedSec(0);
      elapsedRef.current = 0;
      setElapsedSec(0);
      setIsRecording(true);

      timerRef.current = setInterval(() => {
        elapsedRef.current += 1;
        setElapsedSec(elapsedRef.current);
        if (elapsedRef.current >= MAX_RECORDING_SECONDS) {
          handleStopRecording().catch(() => undefined);
        }
      }, 1000);
    } catch {
      setError('Failed to start audio recording.');
      setIsRecording(false);
    }
  };

  const handleTogglePlayback = async () => {
    if (!audioPath) {
      return;
    }
    if (isPlaying) {
      await stopAudioPlayback();
      setIsPlaying(false);
    } else {
      setIsPlaying(true);
      try {
        await startAudioPlayback(audioPath, () => setIsPlaying(false));
      } catch {
        setIsPlaying(false);
      }
    }
  };

  const handleReRecord = async () => {
    if (isPlaying) {
      await stopAudioPlayback();
      setIsPlaying(false);
    }
    if (audioPath) {
      await deleteLocalAudioFile(audioPath);
    }
    setAudioPath(null);
    setRecordedSec(0);
    setElapsedSec(0);
    setError(null);
  };

  const handleSubmit = async () => {
    if (!audioPath || recordedSec < MIN_RECORDING_SECONDS) {
      setError(`Please record at least ${MIN_RECORDING_SECONDS} seconds.`);
      return;
    }
    if (isPlaying) {
      await stopAudioPlayback();
      setIsPlaying(false);
    }

    setSubmitting(true);
    try {
      const result = await enqueueVisit({
        client_visit_id: clientVisitId,
        qr_token: qrToken,
        shop_name: shopName,
        shop_location: shopLocation,
        audio_path: audioPath,
        duration_seconds: recordedSec,
        recorded_at_client: recordedAtClient,
        gps_lat: coords?.lat,
        gps_lng: coords?.lng,
      });

      Alert.alert(
        result.uploadedImmediately ? 'Visit Submitted' : 'Saved Offline',
        result.uploadedImmediately
          ? 'Your shop visit has been uploaded.'
          : 'Saved, will upload when online.',
        [{text: 'OK', onPress: () => navigation.popToTop()}],
      );
    } catch {
      setError('Failed to save visit locally.');
    } finally {
      setSubmitting(false);
    }
  };

  const remaining = Math.max(0, MAX_RECORDING_SECONDS - elapsedSec);
  const canSubmit =
    !isRecording &&
    !submitting &&
    Boolean(audioPath) &&
    recordedSec >= MIN_RECORDING_SECONDS;

  return (
    <View style={styles.container}>
      <BiomimeticBackdrop />
      <View style={styles.shopCard}>
        <View style={styles.shopHeader}>
          <OrganicIconOrb size={34} />
          <View style={styles.shopTextWrap}>
            <Text style={styles.shopName}>{shopName}</Text>
            <Text style={styles.shopMeta}>{shopLocation}</Text>
          </View>
        </View>
        {managerName ? (
          <Text style={styles.shopMeta}>Manager: {managerName}</Text>
        ) : null}
        <Text style={styles.gpsBadge}>
          {gpsStatus === 'loading'
            ? 'GPS: Acquiring location (10s max)...'
            : gpsStatus === 'ready'
            ? 'GPS: Location captured'
            : 'GPS: Continuing without GPS'}
        </Text>
      </View>

      <View style={styles.timerCard}>
        <Text style={styles.countdown}>
          {isRecording
            ? `${remaining}s`
            : recordedSec > 0
            ? `${recordedSec}s recorded`
            : `${MAX_RECORDING_SECONDS}s`}
        </Text>
        <Text style={styles.timerHint}>
          {isRecording
            ? 'Recording voice note (auto-stops at 30s)...'
            : 'Record 3 to 30 seconds'}
        </Text>
      </View>

      {error ? <Text style={styles.errorText}>{error}</Text> : null}

      <View style={styles.controls}>
        {isRecording ? (
          <TouchableOpacity
            style={styles.stopBtn}
            onPress={handleStopRecording}
            accessibilityRole="button"
            accessibilityLabel="Stop Recording">
            <Text style={styles.btnTextWhite}>Stop Recording</Text>
          </TouchableOpacity>
        ) : !audioPath ? (
          <TouchableOpacity
            style={styles.recordBtn}
            onPress={handleStartRecording}
            accessibilityRole="button"
            accessibilityLabel="Start Recording">
            <Text style={styles.btnTextWhite}>Start Recording</Text>
          </TouchableOpacity>
        ) : (
          <>
            <View style={styles.row}>
              <TouchableOpacity
                style={[styles.secondaryBtn, styles.halfBtn]}
                onPress={handleTogglePlayback}
                accessibilityRole="button"
                accessibilityLabel={isPlaying ? 'Stop Playback' : 'Play Back'}>
                <Text style={styles.btnTextWhite}>
                  {isPlaying ? 'Stop Playback' : 'Play Back'}
                </Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[styles.secondaryBtn, styles.halfBtn]}
                onPress={handleReRecord}
                accessibilityRole="button"
                accessibilityLabel="Re-record">
                <Text style={styles.btnTextWhite}>Re-record</Text>
              </TouchableOpacity>
            </View>

            <TouchableOpacity
              style={[styles.submitBtn, !canSubmit && styles.disabledBtn]}
              onPress={handleSubmit}
              disabled={!canSubmit}
              accessibilityRole="button"
              accessibilityLabel="Submit Visit">
              {submitting ? (
                <ActivityIndicator color={bioColors.textPrimary} />
              ) : (
                <Text style={styles.btnTextWhite}>Submit Visit</Text>
              )}
            </TouchableOpacity>
          </>
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {flex: 1, backgroundColor: bioColors.deep, padding: 20},
  shopCard: {
    backgroundColor: bioColors.cardBg,
    borderRadius: 24,
    padding: 18,
    borderWidth: 1,
    borderColor: bioColors.cardBorder,
    marginBottom: 20,
  },
  shopHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    marginBottom: 4,
  },
  shopTextWrap: {flex: 1},
  shopName: {fontSize: 20, fontWeight: '600', color: bioColors.textPrimary},
  shopMeta: {fontSize: 14, color: bioColors.textMuted, marginTop: 3},
  gpsBadge: {
    marginTop: 10,
    fontSize: 13,
    fontWeight: '600',
    color: bioColors.cyan,
  },
  timerCard: {
    backgroundColor: bioColors.cardBg,
    borderRadius: 24,
    padding: 28,
    borderWidth: 1,
    borderColor: bioColors.cardBorder,
    alignItems: 'center',
    marginBottom: 18,
  },
  countdown: {fontSize: 44, fontWeight: '700', color: bioColors.cyan},
  timerHint: {fontSize: 14, color: bioColors.textMuted, marginTop: 6},
  errorText: {
    backgroundColor: bioColors.dangerBg,
    borderColor: bioColors.dangerBorder,
    borderWidth: 1,
    color: bioColors.dangerText,
    padding: 12,
    borderRadius: 14,
    marginBottom: 14,
  },
  controls: {gap: 12},
  row: {flexDirection: 'row', gap: 12},
  halfBtn: {flex: 1},
  recordBtn: {
    backgroundColor: bioColors.badgeBg,
    borderColor: bioColors.blush,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 13,
    paddingHorizontal: 20,
    alignItems: 'center',
  },
  stopBtn: {
    backgroundColor: bioColors.dangerBg,
    borderColor: bioColors.dangerBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 13,
    paddingHorizontal: 20,
    alignItems: 'center',
  },
  secondaryBtn: {
    backgroundColor: bioColors.secondaryBg,
    borderWidth: 1,
    borderColor: bioColors.secondaryBorder,
    borderRadius: 9999,
    paddingVertical: 12,
    paddingHorizontal: 16,
    alignItems: 'center',
  },
  submitBtn: {
    backgroundColor: bioColors.buttonBg,
    borderColor: bioColors.buttonBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 13,
    paddingHorizontal: 20,
    alignItems: 'center',
    marginTop: 6,
  },
  disabledBtn: {opacity: 0.5},
  btnTextWhite: {
    color: bioColors.textPrimary,
    fontSize: 15,
    fontWeight: '600',
  },
});
