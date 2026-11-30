import React, { useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet, Modal } from 'react-native';

/**
 * Step 2 of the workflow: shows the OCR-detected printed ticket number and
 * asks "Is this the correct ticket number?" — Confirm / Edit Number.
 * The parent must not proceed until onConfirm fires.
 */
export default function TicketNumberModal({ visible, detected, confidence, onConfirm, onEdit }) {
  const [editing, setEditing] = useState(false);
  const [manual, useStateInit] = useState(detected || '');

  React.useEffect(() => {
    if (visible) {
      setEditing(false);
      useStateInit(detected || '');
    }
  }, [visible, detected]);

  return (
    <Modal visible={visible} transparent animationType="slide">
      <View style={styles.backdrop}>
        <View style={styles.card}>
          <Text style={styles.title}>Ticket detected!</Text>
          <Text style={styles.question}>Is this the correct ticket number?</Text>

          {!editing ? (
            <View style={styles.detectedBox}>
              <Text style={styles.number}>{detected || '(not readable)'}</Text>
              {!!confidence && (
                <Text style={styles.confidence}>OCR confidence: {(confidence * 100).toFixed(0)}%</Text>
              )}
            </View>
          ) : (
            <TextInput
              style={styles.input}
              value={manual}
              onChangeText={useStateInit}
              placeholder="Enter printed ticket number"
              keyboardType="number-pad"
              autoFocus
            />
          )}

          <View style={styles.buttons}>
            {editing ? (
              <>
                <TouchableOpacity style={[styles.btn, styles.secondary]} onPress={() => setEditing(false)}>
                  <Text style={styles.secondaryText}>Cancel</Text>
                </TouchableOpacity>
                <TouchableOpacity
                  style={[styles.btn, styles.primary, !manual.trim() && styles.disabled]}
                  disabled={!manual.trim()}
                  onPress={() => onConfirm(manual.trim(), 'MANUAL_EDIT')}
                >
                  <Text style={styles.primaryText}>Save Number</Text>
                </TouchableOpacity>
              </>
            ) : (
              <>
                <TouchableOpacity style={[styles.btn, styles.secondary]} onPress={() => setEditing(true)}>
                  <Text style={styles.secondaryText}>Edit Number</Text>
                </TouchableOpacity>
                <TouchableOpacity
                  style={[styles.btn, styles.primary, !detected && styles.disabled]}
                  disabled={!detected}
                  onPress={() => onConfirm(detected, 'OCR')}
                >
                  <Text style={styles.primaryText}>Confirm ✓</Text>
                </TouchableOpacity>
              </>
            )}
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.5)', justifyContent: 'flex-end' },
  card: { backgroundColor: '#fff', borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: 24 },
  title: { fontSize: 20, fontWeight: '800', color: '#1f3a5f' },
  question: { marginTop: 6, color: '#555', fontSize: 15 },
  detectedBox: {
    marginTop: 18, backgroundColor: '#eef3f9', borderRadius: 12,
    paddingVertical: 18, alignItems: 'center',
  },
  number: { fontSize: 30, fontWeight: '900', letterSpacing: 2, color: '#1f3a5f' },
  confidence: { marginTop: 6, color: '#777', fontSize: 12 },
  input: {
    marginTop: 18, borderWidth: 2, borderColor: '#1f3a5f', borderRadius: 10,
    padding: 14, fontSize: 22, fontWeight: '700', color: '#1f3a5f',
  },
  buttons: { flexDirection: 'row', gap: 12, marginTop: 22 },
  btn: { flex: 1, paddingVertical: 15, borderRadius: 10, alignItems: 'center' },
  primary: { backgroundColor: '#1f3a5f' },
  secondary: { backgroundColor: '#e8ecf2' },
  disabled: { opacity: 0.4 },
  primaryText: { color: '#fff', fontWeight: '800', fontSize: 15 },
  secondaryText: { color: '#1f3a5f', fontWeight: '800', fontSize: 15 },
});
