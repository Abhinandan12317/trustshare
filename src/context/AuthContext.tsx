import React, {createContext, useCallback, useContext, useEffect, useState} from 'react';
import {
  apiClient,
  registerRefreshHandler,
  setAccessToken,
} from '../services/apiClient';
import type {TokenResponse, User} from '../types/api';

interface LoginResult {
  mfaRequired: boolean;
  mfaToken?: string;
  user?: User;
}

interface AuthContextValue {
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<LoginResult>;
  verifyMfaLogin: (mfaToken: string, code: string) => Promise<User>;
  completeOAuthLogin: (accessToken: string) => Promise<User>;
  register: (fullName: string, email: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({children}: {children: React.ReactNode}) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const attemptRefresh = useCallback(async (): Promise<string | null> => {
    try {
      const res = await apiClient.post<TokenResponse>('/auth/refresh', {});
      if (res.data.access_token && res.data.user) {
        setAccessToken(res.data.access_token);
        setUser(res.data.user);
        return res.data.access_token;
      }
      return null;
    } catch {
      setAccessToken(null);
      setUser(null);
      return null;
    }
  }, []);

  useEffect(() => {
    registerRefreshHandler(attemptRefresh);
    let active = true;
    (async () => {
      await attemptRefresh();
      if (active) {
        setIsLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [attemptRefresh]);

  const login = useCallback(async (email: string, password: string): Promise<LoginResult> => {
    const res = await apiClient.post<TokenResponse>('/auth/login', {email, password});
    if (res.data.mfa_required && res.data.mfa_token) {
      return {mfaRequired: true, mfaToken: res.data.mfa_token};
    }
    if (res.data.access_token && res.data.user) {
      setAccessToken(res.data.access_token);
      setUser(res.data.user);
      return {mfaRequired: false, user: res.data.user};
    }
    throw new Error('Unexpected authentication response.');
  }, []);

  const verifyMfaLogin = useCallback(async (mfaToken: string, code: string): Promise<User> => {
    const res = await apiClient.post<TokenResponse>('/auth/mfa/verify', {
      mfa_token: mfaToken,
      code: code.trim(),
    });
    if (!res.data.access_token || !res.data.user) {
      throw new Error('MFA verification did not return a session.');
    }
    setAccessToken(res.data.access_token);
    setUser(res.data.user);
    return res.data.user;
  }, []);

  const completeOAuthLogin = useCallback(async (accessToken: string): Promise<User> => {
    setAccessToken(accessToken);
    const res = await apiClient.get<User>('/users/me');
    setUser(res.data);
    return res.data;
  }, []);

  const register = useCallback(
    async (fullName: string, email: string, password: string): Promise<User> => {
      const res = await apiClient.post<TokenResponse>('/auth/register', {
        full_name: fullName,
        email,
        password,
      });
      if (!res.data.access_token || !res.data.user) {
        throw new Error('Registration did not return a session.');
      }
      setAccessToken(res.data.access_token);
      setUser(res.data.user);
      return res.data.user;
    },
    [],
  );

  const logout = useCallback(async () => {
    try {
      await apiClient.post('/auth/logout', {});
    } catch {
      // Ignore network errors during logout cleanup
    } finally {
      setAccessToken(null);
      setUser(null);
    }
  }, []);

  const refreshUser = useCallback(async () => {
    const res = await apiClient.get<User>('/users/me');
    setUser(res.data);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: Boolean(user),
        isLoading,
        login,
        verifyMfaLogin,
        completeOAuthLogin,
        register,
        logout,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within AuthProvider');
  }
  return ctx;
}
