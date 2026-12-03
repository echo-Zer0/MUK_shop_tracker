import React, {useEffect, useState} from 'react';
import {
  Alert,
  FlatList,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import {BiomimeticBackdrop} from '../components/BiomimeticBackdrop';
import {
  discardQueuedItem,
  processQueue,
  subscribeQueue,
} from '../services/queue';
import {bioColors} from '../theme/biomimetic';
import {QueueItem} from '../types';
import {formatLocalDateTime12h} from '../utils/time';

export function PendingUploadsScreen() {
  const [items, setItems] = useState<QueueItem[]>([]);
  const [retrying, setRetrying] = useState(false);

  useEffect(() => {
    return subscribeQueue(next => setItems(next));
  }, []);

  const handleRetryAll = async () => {
    setRetrying(true);
    try {
      await processQueue(true);
    } finally {
      setRetrying(false);
    }
  };

  const handleDiscard = (item: QueueItem) => {
    Alert.alert(
      'Discard Visit?',
      `Remove queued visit for "${item.shop_name}" and delete its audio file?`,
      [
        {text: 'Cancel', style: 'cancel'},
        {
          text: 'Discard',
          style: 'destructive',
          onPress: () => {
            discardQueuedItem(item.client_visit_id).catch(() => undefined);
          },
        },
      ],
    );
  };

  return (
    <View style={styles.container}>
      <BiomimeticBackdrop />
      <TouchableOpacity
        style={[styles.retryBtn, retrying && styles.disabledBtn]}
        onPress={handleRetryAll}
        disabled={retrying}
        accessibilityRole="button"
        accessibilityLabel="Retry Pending Uploads">
        <Text style={styles.retryBtnText}>
          {retrying ? 'Uploading...' : 'Retry Pending Uploads'}
        </Text>
      </TouchableOpacity>

      <FlatList
        data={items}
        keyExtractor={item => item.client_visit_id}
        contentContainerStyle={styles.listContent}
        ListEmptyComponent={
          <Text style={styles.emptyText}>No pending or failed uploads.</Text>
        }
        renderItem={({item}) => (
          <View style={styles.card}>
            <View style={styles.rowTop}>
              <Text style={styles.shopName}>{item.shop_name}</Text>
              <View
                style={[
                  styles.statusBadge,
                  item.status === 'failed'
                    ? styles.statusFailBg
                    : styles.statusPendingBg,
                ]}>
                <Text
                  style={[
                    styles.status,
                    item.status === 'failed'
                      ? styles.statusFail
                      : styles.statusPending,
                  ]}>
                  {item.status.toUpperCase()}
                </Text>
              </View>
            </View>
            <Text style={styles.meta}>
              Captured: {formatLocalDateTime12h(item.recorded_at_client)} ·{' '}
              {item.duration_seconds}s · Attempts: {item.attempts}
            </Text>
            {item.last_error ? (
              <Text style={styles.errMsg}>Reason: {item.last_error}</Text>
            ) : null}

            <TouchableOpacity
              style={styles.discardBtn}
              onPress={() => handleDiscard(item)}
              accessibilityRole="button"
              accessibilityLabel={`Discard upload for ${item.shop_name}`}>
              <Text style={styles.discardText}>Discard</Text>
            </TouchableOpacity>
          </View>
        )}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {flex: 1, backgroundColor: bioColors.deep, padding: 16},
  retryBtn: {
    backgroundColor: bioColors.buttonBg,
    borderColor: bioColors.buttonBorder,
    borderWidth: 1,
    borderRadius: 9999,
    paddingVertical: 12,
    paddingHorizontal: 18,
    alignItems: 'center',
    marginBottom: 14,
  },
  disabledBtn: {opacity: 0.65},
  retryBtnText: {
    color: bioColors.textPrimary,
    fontSize: 15,
    fontWeight: '600',
  },
  listContent: {gap: 12},
  emptyText: {
    textAlign: 'center',
    marginTop: 40,
    fontSize: 15,
    color: bioColors.textMuted,
  },
  card: {
    backgroundColor: bioColors.cardBg,
    borderRadius: 24,
    padding: 16,
    borderWidth: 1,
    borderColor: bioColors.cardBorder,
  },
  rowTop: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: 8,
  },
  shopName: {
    fontSize: 16,
    fontWeight: '600',
    color: bioColors.textPrimary,
    flex: 1,
  },
  statusBadge: {
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 9999,
    borderWidth: 1,
  },
  statusFailBg: {
    backgroundColor: bioColors.dangerBg,
    borderColor: bioColors.dangerBorder,
  },
  statusPendingBg: {
    backgroundColor: bioColors.badgeBg,
    borderColor: bioColors.badgeBorder,
  },
  status: {fontSize: 11, fontWeight: '700'},
  statusFail: {color: bioColors.dangerText},
  statusPending: {color: bioColors.badgeText},
  meta: {fontSize: 13, color: bioColors.textMuted, marginTop: 6},
  errMsg: {fontSize: 13, color: bioColors.dangerText, marginTop: 6},
  discardBtn: {
    marginTop: 12,
    alignSelf: 'flex-start',
    borderWidth: 1,
    borderColor: bioColors.dangerBorder,
    backgroundColor: bioColors.dangerBg,
    borderRadius: 9999,
    paddingHorizontal: 16,
    paddingVertical: 8,
  },
  discardText: {color: bioColors.dangerText, fontWeight: '600', fontSize: 13},
});
