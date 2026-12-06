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
import {updateMeApi} from '../api/auth';
import {getApiErrorMessage} from '../api/client';
import {getMyShopsApi, updateDsrShopApi} from '../api/visits';
import {BiomimeticBackdrop} from '../components/BiomimeticBackdrop';
import {getAuthToken, saveAuthSession} from '../services/secureStore';
import {bioColors} from '../theme/biomimetic';
import {DsrShop, Employee} from '../types';

interface Props {
  employee: Employee | null;
  onEmployeeUpdated: (emp: Employee) => void;
}

export function ManageInfoScreen({employee, onEmployeeUpdated}: Props) {
  const [dsrName, setDsrName] = useState(employee?.name ?? '');
  const [dsrNumber, setDsrNumber] = useState(employee?.phone ?? '');
  const [routeName, setRouteName] = useState(employee?.route_name ?? '');
  const [savingDsr, setSavingDsr] = useState(false);

  const [shops, setShops] = useState<DsrShop[]>([]);
  const [loadingShops, setLoadingShops] = useState(true);
  const [editingShopId, setEditingShopId] = useState<number | null>(null);
  const [shopName, setShopName] = useState('');
  const [agentNumber, setAgentNumber] = useState('');
  const [location, setLocation] = useState('');
  const [savingShop, setSavingShop] = useState(false);

  const loadShops = useCallback(async () => {
    setLoadingShops(true);
    try {
      const list = await getMyShopsApi();
      setShops(list);
    } catch (err) {
      Alert.alert('Error', getApiErrorMessage(err));
    } finally {
      setLoadingShops(false);
    }
  }, []);

  useEffect(() => {
    loadShops();
  }, [loadShops]);

  const handleSaveDsr = async () => {
    if (!dsrName.trim()) {
      Alert.alert('Validation', 'DSR name is required.');
      return;
    }
    setSavingDsr(true);
    try {
      const updated = await updateMeApi({
        name: dsrName.trim(),
        route_name: routeName.trim(),
        dsr_number: dsrNumber.trim() || undefined,
      });
      const token = await getAuthToken();
      if (token) {
        await saveAuthSession(token, updated);
      }
      onEmployeeUpdated(updated);
      Alert.alert('Saved', 'DSR profile updated.');
    } catch (err) {
      Alert.alert('Error', getApiErrorMessage(err));
    } finally {
      setSavingDsr(false);
    }
  };

  const startEditShop = (s: DsrShop) => {
    setEditingShopId(s.id);
    setShopName(s.shop_name);
    setAgentNumber(s.agent_number || s.manager_phone || '');
    setLocation(s.location);
  };

  const handleSaveShop = async () => {
    if (editingShopId === null) {
      return;
    }
    if (!shopName.trim() || !location.trim()) {
      Alert.alert('Validation', 'Agent/shop name and location are required.');
      return;
    }
    setSavingShop(true);
    try {
      const updated = await updateDsrShopApi(editingShopId, {
        shop_name: shopName.trim(),
        agent_number: agentNumber.trim(),
        location: location.trim(),
      });
      setShops(prev => prev.map(s => (s.id === updated.id ? updated : s)));
      setEditingShopId(null);
      Alert.alert('Saved', 'Agent details updated.');
    } catch (err) {
      Alert.alert('Error', getApiErrorMessage(err));
    } finally {
      setSavingShop(false);
    }
  };

  return (
    <View style={styles.screen}>
      <BiomimeticBackdrop />
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.card}>
          <Text style={styles.title}>Edit DSR Info</Text>
          <Text style={styles.label}>DSR Name</Text>
          <TextInput
            style={styles.input}
            value={dsrName}
            onChangeText={setDsrName}
            placeholder="DSR Name"
            placeholderTextColor={bioColors.placeholder}
          />
          <Text style={styles.label}>DSR Number</Text>
          <TextInput
            style={styles.input}
            value={dsrNumber}
            onChangeText={setDsrNumber}
            keyboardType="phone-pad"
            placeholder="019109152035"
            placeholderTextColor={bioColors.placeholder}
          />
          <Text style={styles.label}>Route Name</Text>
          <TextInput
            style={styles.input}
            value={routeName}
            onChangeText={setRouteName}
            placeholder="Meherpur Sodor"
            placeholderTextColor={bioColors.placeholder}
          />
          <TouchableOpacity
            style={styles.primaryBtn}
            onPress={handleSaveDsr}
            disabled={savingDsr}
            accessibilityRole="button"
            accessibilityLabel="Save DSR Info">
            {savingDsr ? (
              <ActivityIndicator color={bioColors.textPrimary} />
            ) : (
              <Text style={styles.btnText}>Save DSR Info</Text>
            )}
          </TouchableOpacity>
        </View>

        <View style={styles.card}>
          <Text style={styles.title}>My Agents ({shops.length})</Text>
          {loadingShops ? (
            <ActivityIndicator color={bioColors.cyan} style={styles.loader} />
          ) : shops.length === 0 ? (
            <Text style={styles.muted}>No agents assigned to you yet.</Text>
          ) : (
            shops.map(s => (
              <View key={s.id} style={styles.agentRow}>
                {editingShopId === s.id ? (
                  <View style={styles.editBox}>
                    <Text style={styles.label}>Agent / Shop Name</Text>
                    <TextInput
                      style={styles.input}
                      value={shopName}
                      onChangeText={setShopName}
                    />
                    <Text style={styles.label}>Agent Number</Text>
                    <TextInput
                      style={styles.input}
                      value={agentNumber}
                      onChangeText={setAgentNumber}
                      keyboardType="phone-pad"
                    />
                    <Text style={styles.label}>Location / Route</Text>
                    <TextInput
                      style={styles.input}
                      value={location}
                      onChangeText={setLocation}
                    />
                    <View style={styles.btnRow}>
                      <TouchableOpacity
                        style={[styles.primaryBtn, styles.halfBtn]}
                        onPress={handleSaveShop}
                        disabled={savingShop}>
                        <Text style={styles.btnText}>
                          {savingShop ? 'Saving...' : 'Save Agent'}
                        </Text>
                      </TouchableOpacity>
                      <TouchableOpacity
                        style={[styles.secondaryBtn, styles.halfBtn]}
                        onPress={() => setEditingShopId(null)}>
                        <Text style={styles.btnText}>Cancel</Text>
                      </TouchableOpacity>
                    </View>
                  </View>
                ) : (
                  <View style={styles.agentHeader}>
                    <View style={styles.agentInfo}>
                      <Text style={styles.agentName}>{s.shop_name}</Text>
                      <Text style={styles.muted}>
                        No: {s.agent_number || '-'} · {s.location}
                      </Text>
                    </View>
                    <TouchableOpacity
                      style={styles.editBtn}
                      onPress={() => startEditShop(s)}>
                      <Text style={styles.editBtnText}>Edit</Text>
                    </TouchableOpacity>
                  </View>
                )}
              </View>
            ))
          )}
        </View>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {flex: 1, backgroundColor: bioColors.deep},
  content: {padding: 18, paddingBottom: 32, gap: 16},
  card: {
    backgroundColor: bioColors.cardBg,
    borderRadius: 20,
    padding: 18,
    borderWidth: 1,
    borderColor: bioColors.cardBorder,
  },
  title: {fontSize: 18, fontWeight: '600', color: bioColors.textPrimary, marginBottom: 8},
  label: {
    fontSize: 13,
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
    paddingVertical: 9,
    fontSize: 15,
    color: bioColors.textPrimary,
    backgroundColor: bioColors.inputBg,
  },
  primaryBtn: {
    backgroundColor: bioColors.buttonBg,
    borderColor: bioColors.buttonBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 11,
    paddingHorizontal: 18,
    alignItems: 'center',
    marginTop: 14,
  },
  secondaryBtn: {
    backgroundColor: bioColors.secondaryBg,
    borderColor: bioColors.secondaryBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 11,
    paddingHorizontal: 18,
    alignItems: 'center',
    marginTop: 14,
  },
  btnText: {color: bioColors.textPrimary, fontSize: 14, fontWeight: '600'},
  muted: {fontSize: 13, color: bioColors.textMuted, marginTop: 2},
  agentRow: {
    borderTopWidth: 1,
    borderTopColor: 'rgba(0, 255, 65, 0.16)',
    paddingVertical: 12,
  },
  agentHeader: {flexDirection: 'row', alignItems: 'center'},
  agentInfo: {flex: 1, paddingRight: 8},
  loader: {marginTop: 12},
  agentName: {fontSize: 15, fontWeight: '600', color: bioColors.textPrimary},
  editBtn: {
    borderWidth: 1,
    borderColor: bioColors.secondaryBorder,
    backgroundColor: bioColors.secondaryBg,
    borderRadius: 9999,
    paddingHorizontal: 14,
    paddingVertical: 6,
  },
  editBtnText: {color: bioColors.cyan, fontSize: 13, fontWeight: '600'},
  editBox: {gap: 4},
  btnRow: {flexDirection: 'row', gap: 10},
  halfBtn: {flex: 1},
});
