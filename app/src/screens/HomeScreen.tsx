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
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {getMyVisitsApi} from '../api/visits';
import {
  BiomimeticBackdrop,
  OrganicIconOrb,
} from '../components/BiomimeticBackdrop';
import {subscribeQueue} from '../services/queue';
import {clearAuthSession} from '../services/secureStore';
import {bioColors} from '../theme/biomimetic';
import {
  Employee,
  QueueItem,
  RootStackParamList,
  VisitSummary,
} from '../types';
import {formatLocalDateTime12h} from '../utils/time';

type Props = NativeStackScreenProps<RootStackParamList, 'Home'> & {
  employee: Employee | null;
  onLogout: () => void;
};

export function HomeScreen({navigation, employee, onLogout}: Props) {
  const insets = useSafeAreaInsets();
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
      subtitle: `${q.duration_seconds}s · ${formatLocalDateTime12h(
        q.recorded_at_client,
      )}`,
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
    <View style={styles.screen}>
      <BiomimeticBackdrop />
      <ScrollView
        style={styles.scroll}
        contentContainerStyle={[
          styles.content,
          {paddingTop: Math.max(18, insets.top + 12)},
        ]}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={loadRecent}
            tintColor={bioColors.cyan}
          />
        }>
        <View style={styles.headerRow}>
          <View style={styles.identityRow}>
            <OrganicIconOrb size={34} />
            <View style={styles.identityText}>
              <Text style={styles.greeting}>
                {employee ? employee.name : 'DSR'}
              </Text>
              <Text style={styles.email}>
                {employee?.phone || employee?.email || ''}
              </Text>
              <Text style={styles.routeText}>
                Route: {employee?.route_name || 'Not set'}
              </Text>
            </View>
          </View>
          <TouchableOpacity
            style={styles.logoutBtn}
            onPress={handleLogout}
            accessibilityRole="button"
            accessibilityLabel="Logout">
            <Text style={styles.logoutText}>Logout</Text>
          </TouchableOpacity>
        </View>

        <TouchableOpacity
          style={styles.scanBtn}
          onPress={() => navigation.navigate('Scanner')}
          accessibilityRole="button"
          accessibilityLabel="Scan Shop QR">
          <Text style={styles.scanBtnText}>Scan Shop QR</Text>
        </TouchableOpacity>

        <View style={styles.actionRow}>
          <TouchableOpacity
            style={[styles.secondaryActionBtn, styles.halfBtn]}
            onPress={() => navigation.navigate('DailyReport')}
            accessibilityRole="button"
            accessibilityLabel="Daily DSR Report">
            <Text style={styles.secondaryActionText}>Daily DSR Report</Text>
          </TouchableOpacity>
          <TouchableOpacity
            style={[styles.secondaryActionBtn, styles.halfBtn]}
            onPress={() => navigation.navigate('ManageInfo')}
            accessibilityRole="button"
            accessibilityLabel="Edit DSR and Agents">
            <Text style={styles.secondaryActionText}>Edit DSR &amp; Agents</Text>
          </TouchableOpacity>
        </View>

        <TouchableOpacity
          style={styles.queueBanner}
          onPress={() => navigation.navigate('PendingUploads')}
          accessibilityRole="button"
          accessibilityLabel="Manage Pending Uploads">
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
                  <Text
                    style={[
                      styles.badgeText,
                      row.status === 'synced'
                        ? styles.badgeTextOk
                        : row.status === 'failed'
                        ? styles.badgeTextFail
                        : styles.badgeTextPending,
                    ]}>
                    {row.status.toUpperCase()}
                  </Text>
                </View>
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
  scroll: {flex: 1},
  content: {paddingHorizontal: 18, paddingBottom: 24},
  headerRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 18,
  },
  identityRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    flex: 1,
    paddingRight: 10,
  },
  identityText: {flex: 1},
  greeting: {fontSize: 19, fontWeight: '600', color: bioColors.textPrimary},
  email: {fontSize: 13, color: bioColors.textMuted, marginTop: 2},
  routeText: {fontSize: 13, color: bioColors.cyan, fontWeight: '600', marginTop: 2},
  actionRow: {flexDirection: 'row', gap: 10, marginBottom: 14},
  halfBtn: {flex: 1},
  secondaryActionBtn: {
    backgroundColor: bioColors.secondaryBg,
    borderColor: bioColors.secondaryBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 11,
    paddingHorizontal: 12,
    alignItems: 'center',
  },
  secondaryActionText: {
    color: bioColors.textPrimary,
    fontSize: 13,
    fontWeight: '600',
  },
  logoutBtn: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 9999,
    borderWidth: 1,
    borderColor: bioColors.badgeBorder,
    backgroundColor: bioColors.badgeBg,
  },
  logoutText: {color: bioColors.badgeText, fontWeight: '600', fontSize: 13},
  scanBtn: {
    backgroundColor: bioColors.buttonBg,
    borderColor: bioColors.buttonBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 13,
    paddingHorizontal: 20,
    alignItems: 'center',
    marginBottom: 14,
  },
  scanBtnText: {
    color: bioColors.textPrimary,
    fontSize: 16,
    fontWeight: '600',
  },
  queueBanner: {
    backgroundColor: bioColors.secondaryBg,
    borderRadius: 18,
    padding: 15,
    borderWidth: 1,
    borderColor: bioColors.secondaryBorder,
    marginBottom: 16,
  },
  queueTitle: {fontSize: 15, fontWeight: '600', color: bioColors.cyan},
  queueSub: {fontSize: 13, color: bioColors.textMuted, marginTop: 4},
  section: {
    backgroundColor: bioColors.cardBg,
    borderRadius: 20,
    padding: 16,
    borderWidth: 1,
    borderColor: bioColors.cardBorder,
  },
  sectionTitle: {
    fontSize: 15,
    fontWeight: '600',
    color: bioColors.textPrimary,
    marginBottom: 10,
  },
  emptyText: {fontSize: 14, color: bioColors.textMuted},
  visitCard: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 11,
    borderTopWidth: 1,
    borderTopColor: 'rgba(0, 255, 65, 0.16)',
  },
  visitMain: {flex: 1, paddingRight: 10},
  visitShop: {fontSize: 15, fontWeight: '600', color: bioColors.textPrimary},
  visitSub: {fontSize: 13, color: bioColors.textMuted, marginTop: 3},
  visitError: {fontSize: 12, color: bioColors.dangerText, marginTop: 3},
  badge: {
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 9999,
    borderWidth: 1,
  },
  badgeOk: {
    backgroundColor: bioColors.badgeOkBg,
    borderColor: bioColors.badgeOkBorder,
  },
  badgePending: {
    backgroundColor: bioColors.badgeBg,
    borderColor: bioColors.badgeBorder,
  },
  badgeFail: {
    backgroundColor: bioColors.dangerBg,
    borderColor: bioColors.dangerBorder,
  },
  badgeText: {fontSize: 11, fontWeight: '700'},
  badgeTextOk: {color: bioColors.badgeOkText},
  badgeTextPending: {color: bioColors.badgeText},
  badgeTextFail: {color: bioColors.dangerText},
});
