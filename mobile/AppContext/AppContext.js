// Global app state: auth (JWT persisted in AsyncStorage), active shift session,
// live scan stats, and helper actions wrapping the API.
import React, { createContext, useContext, useEffect, useReducer, useCallback } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Api from '../services/api';
import { setAuthToken } from '../services/api';

const AppContext = createContext(null);

const initialState = {
  ready: false,
  user: null,
  token: null,
  error: null,
  activeInfo: null,      // { business_date, configs, active_shift_name, open_session }
  session: null,         // current ShiftSession
  inventoryType: 'OPENING',
  stats: { OPENING: null, CLOSING: null },
};

function reducer(state, action) {
  switch (action.type) {
    case 'HYDRATED':
      return { ...state, ...action.payload, ready: true };
    case 'LOGIN':
      return { ...state, user: action.user, token: action.token, error: null };
    case 'LOGOUT':
      return { ...initialState, ready: true };
    case 'ERROR':
      return { ...state, error: action.error };
    case 'ACTIVE_INFO':
      return { ...state, activeInfo: action.info, session: action.info?.open_session || null };
    case 'SESSION':
      return { ...state, session: action.session, inventoryType: action.inventoryType || state.inventoryType };
    case 'INVENTORY_TYPE':
      return { ...state, inventoryType: action.inventoryType };
    case 'STATS':
      return { ...state, stats: action.stats };
    default:
      return state;
  }
}

export function AppProvider({ children }) {
  const [state, dispatch] = useReducer(reducer, initialState);

  // Restore saved session on launch
  useEffect(() => {
    (async () => {
      try {
        const token = await AsyncStorage.getItem('token');
        const userJson = await AsyncStorage.getItem('user');
        if (token && userJson) {
          setAuthToken(token);
          dispatch({ type: 'HYDRATED', payload: { token, user: JSON.parse(userJson) } });
          return;
        }
      } catch (e) { /* ignore */ }
      dispatch({ type: 'HYDRATED', payload: {} });
    })();
  }, []);

  const refreshActive = useCallback(async () => {
    try {
      const info = await Api.getActiveShift();
      dispatch({ type: 'ACTIVE_INFO', info });
      if (info.open_session) {
        const stats = await Api.getLiveStats(info.open_session.id);
        dispatch({ type: 'STATS', stats });
      }
    } catch (e) {
      dispatch({ type: 'ERROR', error: e?.response?.data?.detail || 'Cannot reach server' });
    }
  }, []);

  useEffect(() => {
    if (state.token) refreshActive();
  }, [state.token]);

  const login = useCallback(async (username, password) => {
    try {
      const { access_token, user } = await Api.login(username, password);
      setAuthToken(access_token);
      await AsyncStorage.setItem('token', access_token);
      await AsyncStorage.setItem('user', JSON.stringify(user));
      dispatch({ type: 'LOGIN', token: access_token, user });
      return true;
    } catch (e) {
      dispatch({
        type: 'ERROR',
        error: e?.response?.data?.detail || 'Login failed. Check credentials/server.',
      });
      return false;
    }
  }, []);

  const logout = useCallback(async () => {
    await AsyncStorage.multiRemove(['token', 'user']);
    setAuthToken(null);
    dispatch({ type: 'LOGOUT' });
  }, []);

  const startShift = useCallback(async (shiftConfigId) => {
    try {
      const session = await Api.startShift({ shift_config_id: shiftConfigId });
      dispatch({ type: 'SESSION', session, inventoryType: 'OPENING' });
      await refreshActive();
      return session;
    } catch (e) {
      dispatch({ type: 'ERROR', error: e?.response?.data?.detail || 'Could not start shift' });
      return null;
    }
  }, [refreshActive]);

  const updateStats = useCallback((stats) => dispatch({ type: 'STATS', stats }), []);
  const setInventoryType = useCallback(
    (inventoryType) => dispatch({ type: 'INVENTORY_TYPE', inventoryType }), []);
  const clearError = useCallback(() => dispatch({ type: 'ERROR', error: null }), []);

  return (
    <AppContext.Provider
      value={{
        state, dispatch,
        login, logout, startShift, refreshActive,
        updateStats, setInventoryType, clearError,
      }}
    >
      {children}
    </AppContext.Provider>
  );
}

export const useApp = () => useContext(AppContext);
