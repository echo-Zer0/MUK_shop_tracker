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
  BiomimeticBackdrop,
  OrganicIconOrb,
} from '../components/BiomimeticBackdrop';
import {
  clearResetState,
  getResetState,
  saveResetState,
} from '../services/secureStore';
import {bioColors} from '../theme/biomimetic';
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
    if (!email.trim()) {
      setError('Please enter your DSR ID or email address.');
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
    <View style={styles.screen}>
      <BiomimeticBackdrop />
      <ScrollView contentContainerStyle={styles.container}>
        <View style={styles.card}>
          <View style={styles.headerRow}>
            <OrganicIconOrb size={36} />
            <Text style={styles.title}>Reset Password</Text>
          </View>

          {error ? <Text style={styles.errorText}>{error}</Text> : null}
          {info ? <Text style={styles.infoText}>{info}</Text> : null}

          {!resetToken ? (
            <>
              <Text style={styles.muted}>
                Enter your DSR ID or email to submit a reset request for admin
                approval.
              </Text>
              <Text style={styles.label}>DSR ID / Email</Text>
              <TextInput
                style={styles.input}
                value={email}
                onChangeText={setEmail}
                placeholder="19109152035 or rahim@demo.local"
                placeholderTextColor={bioColors.placeholder}
                autoCapitalize="none"
                keyboardType="default"
                accessibilityLabel="DSR ID or Email address"
              />
              <TouchableOpacity
                style={[styles.primaryBtn, loading && styles.disabledBtn]}
                onPress={handleRequestReset}
                disabled={loading}
                accessibilityRole="button"
                accessibilityLabel="Request Password Reset">
                {loading ? (
                  <ActivityIndicator color={bioColors.textPrimary} />
                ) : (
                  <Text style={styles.primaryBtnText}>Request Reset</Text>
                )}
              </TouchableOpacity>
            </>
          ) : (
            <>
              <Text style={styles.muted}>Account: {email}</Text>
              <View style={styles.statusBox}>
                <Text style={styles.statusLabel}>Current Status</Text>
                <View style={styles.statusPill}>
                  <Text style={styles.statusValue}>
                    {(status ?? 'pending').toUpperCase()}
                  </Text>
                </View>
              </View>

              <TouchableOpacity
                style={styles.secondaryBtn}
                onPress={() => checkStatus()}
                disabled={loading}
                accessibilityRole="button"
                accessibilityLabel="Refresh Reset Status">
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
                    placeholderTextColor={bioColors.placeholder}
                    accessibilityLabel="New password"
                  />
                  <Text style={styles.label}>Confirm Password</Text>
                  <TextInput
                    style={styles.input}
                    value={confirmPassword}
                    onChangeText={setConfirmPassword}
                    secureTextEntry
                    placeholder="Confirm new password"
                    placeholderTextColor={bioColors.placeholder}
                    accessibilityLabel="Confirm new password"
                  />
                  <TouchableOpacity
                    style={[styles.primaryBtn, loading && styles.disabledBtn]}
                    onPress={handleSetNewPassword}
                    disabled={loading}
                    accessibilityRole="button"
                    accessibilityLabel="Set New Password">
                    <Text style={styles.primaryBtnText}>Set New Password</Text>
                  </TouchableOpacity>
                </View>
              ) : null}

              <TouchableOpacity
                style={styles.linkBtn}
                onPress={handleStartOver}
                accessibilityRole="button"
                accessibilityLabel="Request Again or Use Another Email">
                <Text style={styles.linkText}>
                  Request Again / Use Another Email
                </Text>
              </TouchableOpacity>
            </>
          )}
        </View>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {flex: 1, backgroundColor: bioColors.deep},
  container: {
    flexGrow: 1,
    padding: 20,
    justifyContent: 'center',
  },
  card: {
    backgroundColor: bioColors.cardBg,
    borderRadius: 24,
    padding: 22,
    borderWidth: 1,
    borderColor: bioColors.cardBorder,
  },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    marginBottom: 12,
  },
  title: {fontSize: 22, fontWeight: '600', color: bioColors.textPrimary},
  muted: {fontSize: 14, color: bioColors.textMuted, marginBottom: 12},
  label: {
    fontSize: 14,
    fontWeight: '600',
    color: bioColors.textPrimary,
    marginTop: 12,
    marginBottom: 6,
  },
  input: {
    borderWidth: 1,
    borderColor: bioColors.inputBorder,
    borderRadius: 14,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 16,
    color: bioColors.textPrimary,
    backgroundColor: bioColors.inputBg,
  },
  statusBox: {
    backgroundColor: bioColors.infoBg,
    borderColor: bioColors.infoBorder,
    borderWidth: 1,
    borderRadius: 16,
    padding: 14,
    marginBottom: 12,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  statusLabel: {fontSize: 15, color: bioColors.textPrimary, fontWeight: '600'},
  statusPill: {
    backgroundColor: bioColors.badgeBg,
    borderColor: bioColors.badgeBorder,
    borderWidth: 1,
    paddingHorizontal: 12,
    paddingVertical: 4,
    borderRadius: 9999,
  },
  statusValue: {fontSize: 13, color: bioColors.badgeText, fontWeight: '700'},
  resetForm: {
    marginTop: 14,
    borderTopWidth: 1,
    borderTopColor: bioColors.cardBorder,
    paddingTop: 10,
  },
  primaryBtn: {
    backgroundColor: bioColors.buttonBg,
    borderColor: bioColors.buttonBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 12,
    paddingHorizontal: 20,
    alignItems: 'center',
    marginTop: 18,
  },
  disabledBtn: {opacity: 0.65},
  primaryBtnText: {
    color: bioColors.textPrimary,
    fontSize: 15,
    fontWeight: '600',
  },
  secondaryBtn: {
    borderWidth: 1,
    borderColor: bioColors.secondaryBorder,
    borderRadius: 9999,
    paddingVertical: 11,
    paddingHorizontal: 18,
    alignItems: 'center',
    backgroundColor: bioColors.secondaryBg,
  },
  secondaryBtnText: {
    color: bioColors.textPrimary,
    fontSize: 14,
    fontWeight: '600',
  },
  linkBtn: {marginTop: 18, alignItems: 'center', paddingVertical: 8},
  linkText: {color: bioColors.cyan, fontSize: 14, fontWeight: '600'},
  errorText: {
    backgroundColor: bioColors.dangerBg,
    borderColor: bioColors.dangerBorder,
    borderWidth: 1,
    color: bioColors.dangerText,
    padding: 12,
    borderRadius: 14,
    marginBottom: 10,
  },
  infoText: {
    backgroundColor: bioColors.infoBg,
    borderColor: bioColors.infoBorder,
    borderWidth: 1,
    color: bioColors.infoText,
    padding: 12,
    borderRadius: 14,
    marginBottom: 10,
  },
});
