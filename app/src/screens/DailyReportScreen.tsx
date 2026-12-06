import React, {useState} from 'react';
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
import {getApiErrorMessage} from '../api/client';
import {submitDsrReportApi} from '../api/visits';
import {BiomimeticBackdrop} from '../components/BiomimeticBackdrop';
import {bioColors} from '../theme/biomimetic';
import {DsrReportInput, RootStackParamList} from '../types';

type Props = NativeStackScreenProps<RootStackParamList, 'DailyReport'>;

interface FieldConfig {
  key: keyof DsrReportInput;
  label: string;
  placeholder: string;
  integer?: boolean;
}

const FIELDS: FieldConfig[] = [
  {key: 'cash_in', label: 'Cash In *', placeholder: '330000'},
  {key: 'cash_out', label: 'Cash Out *', placeholder: '10000'},
  {key: 'collection', label: 'Collection *', placeholder: '50000'},
  {key: 'kyc_today', label: 'KYC Today *', placeholder: '5', integer: true},
  {
    key: 'kyc_till_date',
    label: 'KYC Till date *',
    placeholder: '120',
    integer: true,
  },
  {
    key: 'today_agent_hit',
    label: 'Today Agent Hit *',
    placeholder: '42',
    integer: true,
  },
  {
    key: 'total_agent_qt',
    label: 'Total Agent Qt *',
    placeholder: '131',
    integer: true,
  },
  {
    key: 'total_txn_target',
    label: 'Total TXN Target *',
    placeholder: '11800000',
  },
  {key: 'today_txn', label: 'Today TXN *', placeholder: '480000'},
  {key: 'achievement', label: 'Achievement *', placeholder: '450000'},
];

export function DailyReportScreen({navigation}: Props) {
  const [values, setValues] = useState<Record<keyof DsrReportInput, string>>({
    cash_in: '',
    cash_out: '',
    collection: '',
    kyc_today: '',
    kyc_till_date: '',
    today_agent_hit: '',
    total_agent_qt: '',
    total_txn_target: '',
    today_txn: '',
    achievement: '',
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async () => {
    setError(null);
    const payload: Partial<DsrReportInput> = {};

    for (const f of FIELDS) {
      const raw = values[f.key].trim();
      if (!raw) {
        setError(`Please enter ${f.label.replace(' *', '')}.`);
        return;
      }
      const num = f.integer ? parseInt(raw, 10) : Number(raw);
      if (!Number.isFinite(num) || num < 0) {
        setError(`${f.label.replace(' *', '')} must be a valid non-negative number.`);
        return;
      }
      payload[f.key] = num;
    }

    setSubmitting(true);
    try {
      await submitDsrReportApi(payload as DsrReportInput);
      Alert.alert('Report Submitted', 'Your daily DSR report has been saved.', [
        {text: 'OK', onPress: () => navigation.goBack()},
      ]);
    } catch (err) {
      setError(getApiErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <View style={styles.screen}>
      <BiomimeticBackdrop />
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.card}>
          <Text style={styles.title}>Daily DSR Report</Text>
          <Text style={styles.subtitle}>
            Fill in all required figures and submit for admin review.
          </Text>

          {error ? <Text style={styles.errorText}>{error}</Text> : null}

          {FIELDS.map(f => (
            <View key={f.key}>
              <Text style={styles.label}>{f.label}</Text>
              <TextInput
                style={styles.input}
                value={values[f.key]}
                onChangeText={txt =>
                  setValues(prev => ({...prev, [f.key]: txt}))
                }
                placeholder={f.placeholder}
                placeholderTextColor={bioColors.placeholder}
                keyboardType={f.integer ? 'number-pad' : 'decimal-pad'}
                accessibilityLabel={f.label}
              />
            </View>
          ))}

          <TouchableOpacity
            style={[styles.primaryBtn, submitting && styles.disabledBtn]}
            onPress={handleSubmit}
            disabled={submitting}
            accessibilityRole="button"
            accessibilityLabel="Submit Daily Report">
            {submitting ? (
              <ActivityIndicator color={bioColors.textPrimary} />
            ) : (
              <Text style={styles.primaryBtnText}>Submit Report</Text>
            )}
          </TouchableOpacity>
        </View>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {flex: 1, backgroundColor: bioColors.deep},
  content: {padding: 18, paddingBottom: 32},
  card: {
    backgroundColor: bioColors.cardBg,
    borderRadius: 20,
    padding: 18,
    borderWidth: 1,
    borderColor: bioColors.cardBorder,
  },
  title: {fontSize: 20, fontWeight: '600', color: bioColors.textPrimary},
  subtitle: {fontSize: 13, color: bioColors.textMuted, marginTop: 4, marginBottom: 10},
  label: {
    fontSize: 14,
    fontWeight: '600',
    color: bioColors.textPrimary,
    marginTop: 10,
    marginBottom: 4,
  },
  input: {
    borderWidth: 1,
    borderColor: bioColors.inputBorder,
    borderRadius: 12,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 15,
    color: bioColors.textPrimary,
    backgroundColor: bioColors.inputBg,
  },
  errorText: {
    backgroundColor: bioColors.dangerBg,
    borderColor: bioColors.dangerBorder,
    borderWidth: 1,
    color: bioColors.dangerText,
    padding: 10,
    borderRadius: 12,
    marginBottom: 8,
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
});
