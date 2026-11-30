import React, { useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet, Modal } from 'react-native';
import * as Api from '../services/api';
import { useApp } from '../AppContext/AppContext';

/**
 * Shown when a scanned UPC is not in the registered database.
 * Admin can register game name + denomination inline; employees see a notice.
 */
export default function RegisterUpcModal({ visible, upc, onRegistered, onDismiss }) {
  const { state } = useApp();
  const isAdmin = state.user?.role === 'admin';
  const [gameName, setGameName] = useState('');
  const [denom, setDenom] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);

  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      await Api.registerUpc({ upc, game_name: gameName.trim(), denomination: Number(denom) });
      onRegistered?.();
    } catch (e) {
      setErr(e?.response?.data?.detail || 'Registration failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal visible={visible} transparent animationType="fade">
      <View style={styles.backdrop}>
        <View style={styles.card}>
          <Text style={styles.title}>New UPC detected</Text>
          <Text style={styles.sub}>UPC {upc} is not registered yet.</Text>
          {isAdmin ? (
            <>
              <TextInput style={styles.input} placeholder="Game name (e.g. Powerball)"
                value={gameName} onChangeText={setGameName} />
              <TextInput style={styles.input} placeholder="Ticket denomination ($)"
                value={denom} onChangeText={setDenom} keyboardType="decimal-pad" />
              {!!err && <Text style={styles.err}>{String(err)}</Text>}
              <View style={styles.row}>
                <TouchableOpacity style={[styles.btn, styles.cancel]} onPress={onDismiss}>
                  <Text style={styles.cancelText}>Cancel</Text>
                </TouchableOpacity>
                <TouchableOpacity
                  style={[styles.btn, styles.save, (!gameName.trim() || !Number(denom) || busy) && styles.dis]}
                  disabled={!gameName.trim() || !Number(denom) || busy}
                  onPress={submit}
                >
                  <Text style={styles.saveText}>{busy ? 'Saving…' : 'Register UPC'}</Text>
                </TouchableOpacity>
              </View>
            </>
          ) : (
            <>
              <Text style={styles.notice}>
                Only an administrator can register this UPC. Please ask a manager to add
                the game name and ticket value for this UPC in Settings → Games.
              </Text>
              <TouchableOpacity style={[styles.btn, styles.full]} onPress={onDismiss}>
                <Text style={styles.saveText}>OK</Text>
              </TouchableOpacity>
            </>
          )}
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.5)', justifyContent: 'center', padding: 24 },
  card: { backgroundColor: '#fff', borderRadius: 16, padding: 22 },
  title: { fontSize: 19, fontWeight: '800', color: '#1f3a5f' },
  sub: { marginTop: 6, color: '#555' },
  input: { borderWidth: 1, borderColor: '#cbd5e1', borderRadius: 10, padding: 12, marginTop: 12, fontSize: 15 },
  err: { color: '#c0392b', marginTop: 8 },
  notice: { marginTop: 12, color: '#7a5b00', backgroundColor: '#fdf3d7', padding: 12, borderRadius: 10, lineHeight: 20 },
  row: { flexDirection: 'row', gap: 12, marginTop: 18 },
  full: { backgroundColor: '#1f3a5f', marginTop: 18, paddingVertical: 14, borderRadius: 10, alignItems: 'center' },
  btn: { flex: 1, paddingVertical: 14, borderRadius: 10, alignItems: 'center' },
  save: { backgroundColor: '#1f3a5f' },
  cancel: { backgroundColor: '#e8ecf2' },
  dis: { opacity: 0.4 },
  saveText: { color: '#fff', fontWeight: '800' },
  cancelText: { color: '#1f3a5f', fontWeight: '800' },
});
