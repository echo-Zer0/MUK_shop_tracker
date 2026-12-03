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
import {saveAuthSession} from '../services/secureStore';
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
      <View style={styles.card}>
        <Text style={styles.title}>Shop Visit Tracker</Text>
        <Text style={styles.subtitle}>Field Employee Sign In</Text>

        {error ? <Text style={styles.errorText}>{error}</Text> : null}

        <Text style={styles.label}>Email</Text>
        <TextInput
          style={styles.input}
          value={email}
          onChangeText={setEmail}
          placeholder="rahim@demo.local"
          autoCapitalize="none"
          keyboardType="email-address"
          autoCorrect={false}
        />

        <Text style={styles.label}>Password</Text>
        <TextInput
          style={styles.input}
          value={password}
          onChangeText={setPassword}
          placeholder="Enter password"
          secureTextEntry
        />

        <TouchableOpacity
          style={[styles.primaryBtn, loading && styles.disabledBtn]}
          onPress={handleLogin}
          disabled={loading}>
          {loading ? (
            <ActivityIndicator color="#ffffff" />
          ) : (
            <Text style={styles.primaryBtnText}>Sign In</Text>
          )}
        </TouchableOpacity>

        <TouchableOpacity
          style={styles.linkBtn}
          onPress={() => navigation.navigate('ForgotPassword')}>
          <Text style={styles.linkText}>Forgot Password?</Text>
        </TouchableOpacity>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f4f6f9',
    justifyContent: 'center',
    padding: 20,
  },
  card: {
    backgroundColor: '#ffffff',
    borderRadius: 12,
    padding: 22,
    borderWidth: 1,
    borderColor: '#dce2eb',
  },
  title: {
    fontSize: 24,
    fontWeight: '700',
    color: '#1b2430',
  },
  subtitle: {
    fontSize: 15,
    color: '#5b6778',
    marginTop: 4,
    marginBottom: 18,
  },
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
    backgroundColor: '#ffffff',
  },
  errorText: {
    backgroundColor: '#fef3f2',
    borderColor: '#fda29b',
    borderWidth: 1,
    color: '#b42318',
    padding: 10,
    borderRadius: 8,
    marginBottom: 8,
    fontSize: 14,
  },
  primaryBtn: {
    backgroundColor: '#175cd3',
    borderRadius: 10,
    paddingVertical: 16,
    alignItems: 'center',
    marginTop: 22,
  },
  disabledBtn: {
    opacity: 0.65,
  },
  primaryBtnText: {
    color: '#ffffff',
    fontSize: 17,
    fontWeight: '700',
  },
  linkBtn: {
    marginTop: 18,
    alignItems: 'center',
    paddingVertical: 8,
  },
  linkText: {
    color: '#175cd3',
    fontSize: 15,
    fontWeight: '600',
  },
});
