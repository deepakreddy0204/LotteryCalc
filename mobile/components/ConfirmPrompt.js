import React from 'react';
import { View, Text, TouchableOpacity, Modal, StyleSheet } from 'react-native';

/**
 * Two-choice confirmation prompt used across the scanning workflow:
 *  - "Is this the correct ticket number?" (Confirm / Edit Number)
 *  - "Is this ticket activated?" (YES / NO)
 *  - Duplicate confirmation, Finish Scanning confirmation, etc.
 */
export default function ConfirmPrompt({
  visible, title, subtitle, primaryLabel, secondaryLabel,
  onPrimary, onSecondary, tone = 'primary',
}) {
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={() => {}}>
      <View style={styles.backdrop}>
        <View style={styles.card}>
          <Text style={styles.title}>{title}</Text>
          {!!subtitle && <Text style={styles.subtitle}>{subtitle}</Text>}
          <View style={styles.buttons}>
            {!!secondaryLabel && (
              <TouchableOpacity style={[styles.btn, styles.secondary]} onPress={onSecondary}>
                <Text style={styles.secondaryText}>{secondaryLabel}</Text>
              </TouchableOpacity>
            )}
            <TouchableOpacity
              style={[styles.btn, tone === 'danger' ? styles.danger : styles.primary]}
              onPress={onPrimary}
            >
              <Text style={styles.primaryText}>{primaryLabel || 'Yes'}</Text>
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.55)', justifyContent: 'center', padding: 24 },
  card: { backgroundColor: '#fff', borderRadius: 16, padding: 22 },
  title: { fontSize: 19, fontWeight: '700', color: '#1f3a5f' },
  subtitle: { marginTop: 8, fontSize: 14, color: '#555', lineHeight: 20 },
  buttons: { flexDirection: 'row', marginTop: 20, gap: 12 },
  btn: { flex: 1, paddingVertical: 14, borderRadius: 10, alignItems: 'center' },
  primary: { backgroundColor: '#1f3a5f' },
  danger: { backgroundColor: '#c0392b' },
  secondary: { backgroundColor: '#e8ecf2' },
  primaryText: { color: '#fff', fontWeight: '700', fontSize: 15 },
  secondaryText: { color: '#1f3a5f', fontWeight: '700', fontSize: 15 },
});
