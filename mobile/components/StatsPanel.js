import React from 'react';
import { View, Text, StyleSheet } from 'react-native';

/** Live counters shown under the scanner: total count/value + activated value. */
export default function StatsPanel({ stats }) {
  const s = stats || {};
  return (
    <View style={styles.wrap}>
      <Text style={styles.header}>— Live Stats —</Text>
      <View style={styles.row}>
        <Stat label="Confirmed tickets" value={String(s.count ?? 0)} />
        <Stat label="Total ticket value" value={`$${Number(s.value ?? 0).toFixed(2)}`} />
      </View>
      <View style={styles.row}>
        <Stat label="Activated" value={`${s.activated_count ?? 0} / $${Number(s.activated_value ?? 0).toFixed(2)}`} color="#1e8449" />
        <Stat label="Non-activated" value={`${s.nonactivated_count ?? 0} / $${Number(s.nonactivated_value ?? 0).toFixed(2)}`} color="#b9770e" />
      </View>
    </View>
  );
}

function Stat({ label, value, color = '#1f3a5f' }) {
  return (
    <View style={styles.stat}>
      <Text style={[styles.value, { color }]}>{value}</Text>
      <Text style={styles.label}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { backgroundColor: '#eef3f9', borderRadius: 12, padding: 14, marginVertical: 10 },
  header: { textAlign: 'center', fontWeight: '700', color: '#1f3a5f', marginBottom: 8 },
  row: { flexDirection: 'row', gap: 10, marginBottom: 6 },
  stat: { flex: 1, backgroundColor: '#fff', borderRadius: 10, padding: 10, alignItems: 'center' },
  value: { fontSize: 18, fontWeight: '800' },
  label: { fontSize: 12, color: '#666', marginTop: 2 },
});
