import React, {useCallback, useEffect, useState} from 'react';
import {
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import {useFocusEffect} from '@react-navigation/native';
import {NativeStackScreenProps} from '@react-navigation/native-stack';
import {getMyVisitsApi} from '../api/visits';
import {subscribeQueue} from '../services/queue';
import {clearAuthSession} from '../services/secureStore';
import {
  Employee,
  QueueItem,
  RootStackParamList,
  VisitSummary,
} from '../types';

type Props = NativeStackScreenProps<RootStackParamList, 'Home'> & {
  employee: Employee | null;
  onLogout: () => void;
};

export function HomeScreen({navigation, employee, onLogout}: Props) {
  const [recentVisits, setRecentVisits] = useState<VisitSummary[]>([]);
  const [queueItems, setQueueItems] = useState<QueueItem[]>([]);
  const [refreshing, setRefreshing] = useState(false);

  const loadRecent = useCallback(async () => {
    setRefreshing(true);
    try {
      const visits = await getMyVisitsApi(5);
      setRecentVisits(visits);
    } catch {
      // Offline or transient error: keep last known list
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    return subscribeQueue(items => setQueueItems(items));
  }, []);

  useFocusEffect(
    useCallback(() => {
      loadRecent();
    }, [loadRecent]),
  );

  const handleLogout = async () => {
    await clearAuthSession();
    onLogout();
  };

  const combinedRows = [
    ...queueItems.map(q => ({
      key: `q-${q.client_visit_id}`,
      shopName: q.shop_name,
      subtitle: `${q.duration_seconds}s · ${new Date(
        q.recorded_at_client,
      ).toLocaleString()}`,
      status: q.status,
      error: q.last_error,
    })),
    ...recentVisits
      .filter(
        v => !queueItems.some(q => q.client_visit_id === v.client_visit_id),
      )
      .map(v => ({
        key: `v-${v.id}`,
        shopName: v.shop_name,
        subtitle: `${v.local_date} ${v.local_time} (${v.day_of_week}) · ${v.duration_seconds}s`,
        status: 'synced' as const,
        error: undefined,
      })),
  ].slice(0, 5);

  const pendingCount = queueItems.filter(q => q.status !== 'failed').length;
  const failedCount = queueItems.filter(q => q.status === 'failed').length;

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.content}
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={loadRecent} />
      }>
      <View style={styles.headerRow}>
        <View>
          <Text style={styles.greeting}>
            {employee ? employee.name : 'Field Employee'}
          </Text>
          <Text style={styles.email}>{employee?.email ?? ''}</Text>
        </View>
        <TouchableOpacity style={styles.logoutBtn} onPress={handleLogout}>
          <Text style={styles.logoutText}>Logout</Text>
        </TouchableOpacity>
      </View>

      <TouchableOpacity
        style={styles.scanBtn}
        onPress={() => navigation.navigate('Scanner')}>
        <Text style={styles.scanBtnText}>Scan Shop QR</Text>
      </TouchableOpacity>

      <TouchableOpacity
        style={styles.queueBanner}
        onPress={() => navigation.navigate('PendingUploads')}>
        <Text style={styles.queueTitle}>
          Pending Uploads ({queueItems.length})
        </Text>
        <Text style={styles.queueSub}>
          {pendingCount} waiting · {failedCount} failed — Tap to manage
        </Text>
      </TouchableOpacity>

      <View style={styles.section}>
        <Text style={styles.sectionTitle}>Recent Submissions (Last 5)</Text>
        {combinedRows.length === 0 ? (
          <Text style={styles.emptyText}>
            No visits yet. Tap Scan Shop QR to record your first visit.
          </Text>
        ) : (
          combinedRows.map(row => (
            <View key={row.key} style={styles.visitCard}>
              <View style={styles.visitMain}>
                <Text style={styles.visitShop}>{row.shopName}</Text>
                <Text style={styles.visitSub}>{row.subtitle}</Text>
                {row.error ? (
                  <Text style={styles.visitError}>{row.error}</Text>
                ) : null}
              </View>
              <View
                style={[
                  styles.badge,
                  row.status === 'synced'
                    ? styles.badgeOk
                    : row.status === 'failed'
                    ? styles.badgeFail
                    : styles.badgePending,
                ]}>
                <Text style={styles.badgeText}>{row.status.toUpperCase()}</Text>
              </View>
            </View>
          ))
        )}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: {flex: 1, backgroundColor: '#f4f6f9'},
  content: {padding: 18},
  headerRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 18,
  },
  greeting: {fontSize: 20, fontWeight: '700', color: '#1b2430'},
  email: {fontSize: 13, color: '#5b6778', marginTop: 2},
  logoutBtn: {
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#d0d7e2',
    backgroundColor: '#ffffff',
  },
  logoutText: {color: '#b42318', fontWeight: '600', fontSize: 14},
  scanBtn: {
    backgroundColor: '#175cd3',
    borderRadius: 14,
    paddingVertical: 24,
    alignItems: 'center',
    marginBottom: 14,
  },
  scanBtnText: {color: '#ffffff', fontSize: 22, fontWeight: '700'},
  queueBanner: {
    backgroundColor: '#ffffff',
    borderRadius: 10,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce2eb',
    marginBottom: 18,
  },
  queueTitle: {fontSize: 16, fontWeight: '700', color: '#1b2430'},
  queueSub: {fontSize: 13, color: '#5b6778', marginTop: 4},
  section: {
    backgroundColor: '#ffffff',
    borderRadius: 12,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce2eb',
  },
  sectionTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: '#1b2430',
    marginBottom: 10,
  },
  emptyText: {fontSize: 14, color: '#5b6778'},
  visitCard: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 12,
    borderTopWidth: 1,
    borderTopColor: '#eef1f6',
  },
  visitMain: {flex: 1, paddingRight: 10},
  visitShop: {fontSize: 15, fontWeight: '600', color: '#1b2430'},
  visitSub: {fontSize: 13, color: '#5b6778', marginTop: 3},
  visitError: {fontSize: 12, color: '#b42318', marginTop: 3},
  badge: {paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999},
  badgeOk: {backgroundColor: '#ecfdf3'},
  badgePending: {backgroundColor: '#fffaeb'},
  badgeFail: {backgroundColor: '#fef3f2'},
  badgeText: {fontSize: 11, fontWeight: '700', color: '#1b2430'},
});
