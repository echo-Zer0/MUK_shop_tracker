import {PermissionsAndroid, Platform} from 'react-native';
import AudioRecorderPlayer, {
  AudioEncoderAndroidType,
  AudioSet,
  AudioSourceAndroidType,
  AVEncodingOption,
  OutputFormatAndroidType,
} from 'react-native-audio-recorder-player';
import RNFS from 'react-native-fs';

const audioRecorderPlayer = new AudioRecorderPlayer();

export async function requestMicrophonePermission(): Promise<boolean> {
  if (Platform.OS !== 'android') {
    return true;
  }
  const already = await PermissionsAndroid.check(
    PermissionsAndroid.PERMISSIONS.RECORD_AUDIO,
  );
  if (already) {
    return true;
  }

  const status = await PermissionsAndroid.request(
    PermissionsAndroid.PERMISSIONS.RECORD_AUDIO,
    {
      title: 'Microphone Permission',
      message:
        'Shop Visit Tracker needs microphone access to record your 30-second shop visit voice note.',
      buttonPositive: 'Allow',
      buttonNegative: 'Deny',
    },
  );
  return status === PermissionsAndroid.RESULTS.GRANTED;
}

export function buildVisitAudioPath(clientVisitId: string): string {
  return `${RNFS.DocumentDirectoryPath}/visit_${clientVisitId}.m4a`;
}

export async function startAudioRecording(targetPath: string): Promise<string> {
  const audioSet: AudioSet = {
    AudioEncoderAndroid: AudioEncoderAndroidType.AAC,
    AudioSourceAndroid: AudioSourceAndroidType.MIC,
    OutputFormatAndroid: OutputFormatAndroidType.MPEG_4,
    AudioChannelsAndroid: 1,
    AudioSamplingRateAndroid: 44100,
    AudioEncodingBitRateAndroid: 64000,
    AVFormatIDKeyIOS: AVEncodingOption.aac,
    AVNumberOfChannelsKeyIOS: 1,
    AVSampleRateKeyIOS: 44100,
  };
  await audioRecorderPlayer.setSubscriptionDuration(0.2);
  return audioRecorderPlayer.startRecorder(targetPath, audioSet);
}

export async function stopAudioRecording(): Promise<string> {
  return audioRecorderPlayer.stopRecorder();
}

export async function startAudioPlayback(
  path: string,
  onComplete: () => void,
): Promise<string> {
  audioRecorderPlayer.removePlayBackListener();
  audioRecorderPlayer.addPlayBackListener(e => {
    if (e.duration > 0 && e.currentPosition >= e.duration - 100) {
      audioRecorderPlayer.stopPlayer().catch(() => undefined);
      audioRecorderPlayer.removePlayBackListener();
      onComplete();
    }
  });
  return audioRecorderPlayer.startPlayer(path);
}

export async function stopAudioPlayback(): Promise<void> {
  audioRecorderPlayer.removePlayBackListener();
  await audioRecorderPlayer.stopPlayer().catch(() => undefined);
}

export async function deleteLocalAudioFile(path: string): Promise<void> {
  const clean = path.replace(/^file:\/\//, '');
  const exists = await RNFS.exists(clean).catch(() => false);
  if (exists) {
    await RNFS.unlink(clean).catch(() => undefined);
  }
}
