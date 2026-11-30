import React, { useState } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, ActivityIndicator, KeyboardAvoidingView, Platform,
} from 'react-native';
import { useApp } from '../AppContext/AppContext';

export default function LoginScreen() {
  const { state, login, clearError } = useApp();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    if (!username.trim() || !password) return;
    setBusy(true);
    clearError();
    await login(username.trim(), password);
    setBusy(false);
  };

  return (
    <KeyboardAvoidingView style={styles.wrap} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <View style={styles.card}>
        <Text style={styles.logo}>🎟️</Text>
        <Text style={styles.title}>Lottery Inventory</Text>
        <Text style={styles.subtitle}>Sign in to start your shift</Text>

        <TextInput
          style={styles.input}
          placeholder="Username"
          autoCapitalize="none"
          value={username}
          onChangeText={setUsername}
        />
        <TextInput
          style={styles.input}
          placeholder="Password"
          secureTextEntry
          value={password}
          onChangeText={setPassword}
          onSubmitEditing={submit}
        />

        {!!state.error && <Text style={styles.err}>{String(state.error)}</Text>}

        <TouchableOpacity style={[styles.btn, busy && styles.dis]} onPress={submit} disabled={busy}>
          {busy ? <ActivityIndicator color="#fff" /> : <Text style={styles.btnText}>Log In</Text>}
        </TouchableOpacity>

        <Text style={styles.hint}>Demo: admin/admin123 · jdoe/emp123</Text>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  wrap: { flex: 1, backgroundColor: '#1f3a5f', justifyContent: 'center', padding: 24 },
  card: { backgroundColor: '#fff', borderRadius: 20, padding: 28 },
  logo: { fontSize: 44, textAlign: 'center' },
  title: { fontSize: 26, fontWeight: '900', color: '#1f3a5f', textAlign: 'center', marginTop: 4 },
  subtitle: { color: '#777', textAlign: 'center', marginTop: 4, marginBottom: 22 },
  input: {
    borderWidth: 1, borderColor: '#cbd5e1', borderRadius: 10, paddingHorizontal: 14,
    paddingVertical: 12, fontSize: 16, marginBottom: 12,
  },
  err: { color: '#c0392b', marginBottom: 10 },
  btn: { backgroundColor: '#1f3a5f', borderRadius: 12, paddingVertical: 15, alignItems: 'center', marginTop: 6 },
  dis: { opacity: 0.6 },
  btnText: { color: '#fff', fontSize: 17, fontWeight: '800' },
  hint: { textAlign: 'center', color: '#999', marginTop: 16, fontSize: 12 },
});
