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
      <View style={styles.shopCard}>
        <Text style={styles.shopName}>{shopName}</Text>
        <Text style={styles.shopMeta}>{shopLocation}</Text>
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
            onPress={handleStopRecording}>
            <Text style={styles.btnTextWhite}>Stop Recording</Text>
          </TouchableOpacity>
        ) : !audioPath ? (
          <TouchableOpacity
            style={styles.recordBtn}
            onPress={handleStartRecording}>
            <Text style={styles.btnTextWhite}>Start Recording</Text>
          </TouchableOpacity>
        ) : (
          <>
            <View style={styles.row}>
              <TouchableOpacity
                style={[styles.secondaryBtn, styles.halfBtn]}
                onPress={handleTogglePlayback}>
                <Text style={styles.btnTextDark}>
                  {isPlaying ? 'Stop Playback' : 'Play Back'}
                </Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[styles.secondaryBtn, styles.halfBtn]}
                onPress={handleReRecord}>
                <Text style={styles.btnTextDark}>Re-record</Text>
              </TouchableOpacity>
            </View>

            <TouchableOpacity
              style={[styles.submitBtn, !canSubmit && styles.disabledBtn]}
              onPress={handleSubmit}
              disabled={!canSubmit}>
              {submitting ? (
                <ActivityIndicator color="#ffffff" />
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
  container: {flex: 1, backgroundColor: '#f4f6f9', padding: 20},
  shopCard: {
    backgroundColor: '#ffffff',
    borderRadius: 12,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce2eb',
    marginBottom: 20,
  },
  shopName: {fontSize: 20, fontWeight: '700', color: '#1b2430'},
  shopMeta: {fontSize: 14, color: '#5b6778', marginTop: 4},
  gpsBadge: {
    marginTop: 10,
    fontSize: 13,
    fontWeight: '600',
    color: '#175cd3',
  },
  timerCard: {
    backgroundColor: '#ffffff',
    borderRadius: 12,
    padding: 28,
    borderWidth: 1,
    borderColor: '#dce2eb',
    alignItems: 'center',
    marginBottom: 18,
  },
  countdown: {fontSize: 44, fontWeight: '800', color: '#1b2430'},
  timerHint: {fontSize: 14, color: '#5b6778', marginTop: 6},
  errorText: {
    backgroundColor: '#fef3f2',
    borderColor: '#fda29b',
    borderWidth: 1,
    color: '#b42318',
    padding: 12,
    borderRadius: 8,
    marginBottom: 14,
  },
  controls: {gap: 12},
  row: {flexDirection: 'row', gap: 12},
  halfBtn: {flex: 1},
  recordBtn: {
    backgroundColor: '#b42318',
    borderRadius: 12,
    paddingVertical: 20,
    alignItems: 'center',
  },
  stopBtn: {
    backgroundColor: '#1b2430',
    borderRadius: 12,
    paddingVertical: 20,
    alignItems: 'center',
  },
  secondaryBtn: {
    backgroundColor: '#ffffff',
    borderWidth: 1,
    borderColor: '#cbd3df',
    borderRadius: 10,
    paddingVertical: 16,
    alignItems: 'center',
  },
  submitBtn: {
    backgroundColor: '#175cd3',
    borderRadius: 12,
    paddingVertical: 18,
    alignItems: 'center',
    marginTop: 6,
  },
  disabledBtn: {opacity: 0.5},
  btnTextWhite: {color: '#ffffff', fontSize: 17, fontWeight: '700'},
  btnTextDark: {color: '#1b2430', fontSize: 15, fontWeight: '700'},
});
