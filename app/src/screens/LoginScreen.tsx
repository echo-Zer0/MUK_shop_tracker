import React, {useState} from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import {NativeStackScreenProps} from '@react-navigation/native-stack';
import {loginApi} from '../api/auth';
import {getApiErrorMessage} from '../api/client';
import {
  BiomimeticBackdrop,
  OrganicIconOrb,
} from '../components/BiomimeticBackdrop';
import {saveAuthSession} from '../services/secureStore';
import {bioColors} from '../theme/biomimetic';
import {Employee, RootStackParamList} from '../types';

type Props = NativeStackScreenProps<RootStackParamList, 'Login'> & {
  onLoginSuccess: (employee: Employee) => void;
};

export function LoginScreen({navigation, onLoginSuccess}: Props) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleLogin = async () => {
    setError(null);
    if (!email.trim() || !password) {
      setError('Please enter your email and password.');
      return;
    }

    setLoading(true);
    try {
      const res = await loginApi(email, password);
      await saveAuthSession(res.token, res.employee);
      onLoginSuccess(res.employee);
    } catch (err) {
      setError(getApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <BiomimeticBackdrop />
      <View style={styles.card}>
        <View style={styles.brandHeader}>
          <OrganicIconOrb size={42} />
          <View style={styles.brandTextWrap}>
            <Text style={styles.title}>Shop Visit Tracker</Text>
            <Text style={styles.subtitle}>DSR Sign In</Text>
          </View>
        </View>

        {error ? <Text style={styles.errorText}>{error}</Text> : null}

        <Text style={styles.label}>DSR ID / Email</Text>
        <TextInput
          style={styles.input}
          value={email}
          onChangeText={setEmail}
          placeholder="19109152035 or rahim@demo.local"
          placeholderTextColor={bioColors.placeholder}
          autoCapitalize="none"
          keyboardType="default"
          autoCorrect={false}
          accessibilityLabel="DSR ID or Email address"
        />

        <Text style={styles.label}>Password</Text>
        <TextInput
          style={styles.input}
          value={password}
          onChangeText={setPassword}
          placeholder="Enter password"
          placeholderTextColor={bioColors.placeholder}
          secureTextEntry
          accessibilityLabel="Password"
        />

        <TouchableOpacity
          style={[styles.primaryBtn, loading && styles.disabledBtn]}
          onPress={handleLogin}
          disabled={loading}
          accessibilityRole="button"
          accessibilityLabel="Sign In">
          {loading ? (
            <ActivityIndicator color={bioColors.textPrimary} />
          ) : (
            <Text style={styles.primaryBtnText}>Sign In</Text>
          )}
        </TouchableOpacity>

        <TouchableOpacity
          style={styles.linkBtn}
          onPress={() => navigation.navigate('ForgotPassword')}
          accessibilityRole="button"
          accessibilityLabel="Forgot Password">
          <Text style={styles.linkText}>Forgot Password?</Text>
        </TouchableOpacity>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: bioColors.deep,
    justifyContent: 'center',
    padding: 20,
  },
  card: {
    backgroundColor: bioColors.cardBg,
    borderRadius: 24,
    padding: 24,
    borderWidth: 1,
    borderColor: bioColors.cardBorder,
  },
  brandHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    marginBottom: 18,
  },
  brandTextWrap: {
    flex: 1,
  },
  title: {
    fontSize: 24,
    fontWeight: '600',
    color: bioColors.textPrimary,
  },
  subtitle: {
    fontSize: 14,
    color: bioColors.textMuted,
    marginTop: 2,
  },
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
  errorText: {
    backgroundColor: bioColors.dangerBg,
    borderColor: bioColors.dangerBorder,
    borderWidth: 1,
    color: bioColors.dangerText,
    padding: 12,
    borderRadius: 14,
    marginBottom: 8,
    fontSize: 14,
  },
  primaryBtn: {
    backgroundColor: bioColors.buttonBg,
    borderColor: bioColors.buttonBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 12,
    paddingHorizontal: 20,
    alignItems: 'center',
    marginTop: 20,
  },
  disabledBtn: {
    opacity: 0.65,
  },
  primaryBtnText: {
    color: bioColors.textPrimary,
    fontSize: 15,
    fontWeight: '600',
  },
  linkBtn: {
    marginTop: 18,
    alignItems: 'center',
    paddingVertical: 8,
  },
  linkText: {
    color: bioColors.cyan,
    fontSize: 15,
    fontWeight: '600',
  },
});
