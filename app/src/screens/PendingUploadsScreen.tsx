import React, {useEffect, useState} from 'react';
import {
  Alert,
  FlatList,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import {
  discardQueuedItem,
  processQueue,
  subscribeQueue,
} from '../services/queue';
import {QueueItem} from '../types';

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
      <TouchableOpacity
        style={[styles.retryBtn, retrying && styles.disabledBtn]}
        onPress={handleRetryAll}
        disabled={retrying}>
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
            <Text style={styles.meta}>
              Captured: {new Date(item.recorded_at_client).toLocaleString()} ·{' '}
              {item.duration_seconds}s · Attempts: {item.attempts}
            </Text>
            {item.last_error ? (
              <Text style={styles.errMsg}>Reason: {item.last_error}</Text>
            ) : null}

            <TouchableOpacity
              style={styles.discardBtn}
              onPress={() => handleDiscard(item)}>
              <Text style={styles.discardText}>Discard</Text>
            </TouchableOpacity>
          </View>
        )}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {flex: 1, backgroundColor: '#f4f6f9', padding: 16},
  retryBtn: {
    backgroundColor: '#175cd3',
    borderRadius: 10,
    paddingVertical: 15,
    alignItems: 'center',
    marginBottom: 14,
  },
  disabledBtn: {opacity: 0.65},
  retryBtnText: {color: '#ffffff', fontSize: 16, fontWeight: '700'},
  listContent: {gap: 12},
  emptyText: {
    textAlign: 'center',
    marginTop: 40,
    fontSize: 15,
    color: '#5b6778',
  },
  card: {
    backgroundColor: '#ffffff',
    borderRadius: 10,
    padding: 15,
    borderWidth: 1,
    borderColor: '#dce2eb',
  },
  rowTop: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  shopName: {fontSize: 16, fontWeight: '700', color: '#1b2430', flex: 1},
  status: {fontSize: 12, fontWeight: '700'},
  statusFail: {color: '#b42318'},
  statusPending: {color: '#b54708'},
  meta: {fontSize: 13, color: '#5b6778', marginTop: 6},
  errMsg: {fontSize: 13, color: '#b42318', marginTop: 6},
  discardBtn: {
    marginTop: 12,
    alignSelf: 'flex-start',
    borderWidth: 1,
    borderColor: '#fda29b',
    backgroundColor: '#fef3f2',
    borderRadius: 8,
    paddingHorizontal: 14,
    paddingVertical: 8,
  },
  discardText: {color: '#b42318', fontWeight: '700', fontSize: 13},
});
