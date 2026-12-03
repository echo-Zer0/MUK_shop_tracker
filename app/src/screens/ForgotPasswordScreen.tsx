import React, {useCallback, useEffect, useState} from 'react';
import {
  ActivityIndicator,
  Alert,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import {NativeStackScreenProps} from '@react-navigation/native-stack';
import {
  forgotPasswordApi,
  resetPasswordApi,
  resetStatusApi,
} from '../api/auth';
import {getApiErrorMessage} from '../api/client';
import {
  clearResetState,
  getResetState,
  saveResetState,
} from '../services/secureStore';
import {ResetStatusValue, RootStackParamList} from '../types';

type Props = NativeStackScreenProps<RootStackParamList, 'ForgotPassword'>;

export function ForgotPasswordScreen({navigation}: Props) {
  const [email, setEmail] = useState('');
  const [resetToken, setResetToken] = useState<string | null>(null);
  const [status, setStatus] = useState<ResetStatusValue | null>(null);
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [info, setInfo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const checkStatus = useCallback(
    async (tokenOverride?: string) => {
      const tok = tokenOverride ?? resetToken;
      if (!tok) {
        return;
      }
      setError(null);
      setLoading(true);
      try {
        const st = await resetStatusApi(tok);
        setStatus(st);
      } catch (err) {
        setError(getApiErrorMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [resetToken],
  );

  useEffect(() => {
    getResetState().then(saved => {
      if (saved) {
        setEmail(saved.email);
        setResetToken(saved.resetToken);
        checkStatus(saved.resetToken);
      }
    });
    // Only restore saved reset token once on mount
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRequestReset = async () => {
    setError(null);
    setInfo(null);
    if (!email.trim() || !email.includes('@')) {
      setError('Please enter a valid email address.');
      return;
    }

    setLoading(true);
    try {
      const res = await forgotPasswordApi(email);
      await saveResetState({
        email: email.trim().toLowerCase(),
        resetToken: res.reset_token,
      });
      setResetToken(res.reset_token);
      setStatus('pending');
      setInfo(res.message);
    } catch (err) {
      setError(getApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const handleSetNewPassword = async () => {
    if (!resetToken) {
      return;
    }
    setError(null);
    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }

    setLoading(true);
    try {
      await resetPasswordApi(resetToken, newPassword);
      await clearResetState();
      Alert.alert(
        'Password Updated',
        'Your password has been updated. Please sign in with your new password.',
        [{text: 'OK', onPress: () => navigation.goBack()}],
      );
    } catch (err) {
      setError(getApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const handleStartOver = async () => {
    await clearResetState();
    setResetToken(null);
    setStatus(null);
    setNewPassword('');
    setConfirmPassword('');
    setInfo(null);
    setError(null);
  };

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <View style={styles.card}>
        <Text style={styles.title}>Reset Password</Text>

        {error ? <Text style={styles.errorText}>{error}</Text> : null}
        {info ? <Text style={styles.infoText}>{info}</Text> : null}

        {!resetToken ? (
          <>
            <Text style={styles.muted}>
              Enter your account email to submit a reset request for admin
              approval.
            </Text>
            <Text style={styles.label}>Email</Text>
            <TextInput
              style={styles.input}
              value={email}
              onChangeText={setEmail}
              placeholder="rahim@demo.local"
              autoCapitalize="none"
              keyboardType="email-address"
            />
            <TouchableOpacity
              style={[styles.primaryBtn, loading && styles.disabledBtn]}
              onPress={handleRequestReset}
              disabled={loading}>
              {loading ? (
                <ActivityIndicator color="#ffffff" />
              ) : (
                <Text style={styles.primaryBtnText}>Request Reset</Text>
              )}
            </TouchableOpacity>
          </>
        ) : (
          <>
            <Text style={styles.muted}>Account: {email}</Text>
            <View style={styles.statusBox}>
              <Text style={styles.statusLabel}>Current Status:</Text>
              <Text style={styles.statusValue}>
                {(status ?? 'pending').toUpperCase()}
              </Text>
            </View>

            <TouchableOpacity
              style={styles.secondaryBtn}
              onPress={() => checkStatus()}
              disabled={loading}>
              <Text style={styles.secondaryBtnText}>
                {loading ? 'Checking...' : 'Refresh Status'}
              </Text>
            </TouchableOpacity>

            {status === 'approved' ? (
              <View style={styles.resetForm}>
                <Text style={styles.label}>New Password (min 8 chars)</Text>
                <TextInput
                  style={styles.input}
                  value={newPassword}
                  onChangeText={setNewPassword}
                  secureTextEntry
                  placeholder="Enter new password"
                />
                <Text style={styles.label}>Confirm Password</Text>
                <TextInput
                  style={styles.input}
                  value={confirmPassword}
                  onChangeText={setConfirmPassword}
                  secureTextEntry
                  placeholder="Confirm new password"
                />
                <TouchableOpacity
                  style={[styles.primaryBtn, loading && styles.disabledBtn]}
                  onPress={handleSetNewPassword}
                  disabled={loading}>
                  <Text style={styles.primaryBtnText}>Set New Password</Text>
                </TouchableOpacity>
              </View>
            ) : null}

            <TouchableOpacity
              style={styles.linkBtn}
              onPress={handleStartOver}>
              <Text style={styles.linkText}>Request Again / Use Another Email</Text>
            </TouchableOpacity>
          </>
        )}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flexGrow: 1,
    backgroundColor: '#f4f6f9',
    padding: 20,
    justifyContent: 'center',
  },
  card: {
    backgroundColor: '#ffffff',
    borderRadius: 12,
    padding: 20,
    borderWidth: 1,
    borderColor: '#dce2eb',
  },
  title: {fontSize: 22, fontWeight: '700', color: '#1b2430', marginBottom: 10},
  muted: {fontSize: 14, color: '#5b6778', marginBottom: 12},
  label: {
    fontSize: 14,
    fontWeight: '600',
    color: '#1b2430',
    marginTop: 12,
    marginBottom: 6,
  },
  input: {
    borderWidth: 1,
    borderColor: '#cbd3df',
    borderRadius: 8,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 16,
    color: '#1b2430',
  },
  statusBox: {
    backgroundColor: '#eff8ff',
    borderColor: '#b2ddff',
    borderWidth: 1,
    borderRadius: 8,
    padding: 14,
    marginBottom: 12,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  statusLabel: {fontSize: 15, color: '#1b2430', fontWeight: '600'},
  statusValue: {fontSize: 15, color: '#175cd3', fontWeight: '700'},
  resetForm: {marginTop: 14, borderTopWidth: 1, borderTopColor: '#e4e7ec', paddingTop: 10},
  primaryBtn: {
    backgroundColor: '#175cd3',
    borderRadius: 10,
    paddingVertical: 16,
    alignItems: 'center',
    marginTop: 18,
  },
  disabledBtn: {opacity: 0.65},
  primaryBtnText: {color: '#ffffff', fontSize: 16, fontWeight: '700'},
  secondaryBtn: {
    borderWidth: 1,
    borderColor: '#cbd3df',
    borderRadius: 10,
    paddingVertical: 14,
    alignItems: 'center',
    backgroundColor: '#ffffff',
  },
  secondaryBtnText: {color: '#1b2430', fontSize: 15, fontWeight: '600'},
  linkBtn: {marginTop: 18, alignItems: 'center', paddingVertical: 8},
  linkText: {color: '#175cd3', fontSize: 14, fontWeight: '600'},
  errorText: {
    backgroundColor: '#fef3f2',
    borderColor: '#fda29b',
    borderWidth: 1,
    color: '#b42318',
    padding: 10,
    borderRadius: 8,
    marginBottom: 10,
  },
  infoText: {
    backgroundColor: '#eff8ff',
    borderColor: '#b2ddff',
    borderWidth: 1,
    color: '#175cd3',
    padding: 10,
    borderRadius: 8,
    marginBottom: 10,
  },
});
