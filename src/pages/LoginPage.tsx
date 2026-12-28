import React, {useEffect, useState} from 'react';
import {Link, Navigate, useLocation, useNavigate} from 'react-router-dom';
import {Lock, ShieldCheck} from 'lucide-react';
import {useAuth} from '../context/AuthContext';
import {apiClient, extractApiError} from '../services/apiClient';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1';

export function LoginPage() {
  const {login, verifyMfaLogin, isAuthenticated} = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as {from?: string} | null)?.from || '/dashboard';

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [mfaCode, setMfaCode] = useState('');
  const [oauthProviders, setOauthProviders] = useState<{google: boolean; github: boolean}>({
    google: false,
    github: false,
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiClient
      .get<{google: boolean; github: boolean}>('/auth/oauth/providers')
      .then((res) => setOauthProviders(res.data))
      .catch(() => {
        // non-blocking
      });
  }, []);

  if (isAuthenticated) {
    return <Navigate to={from} replace />;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError('Enter both your email address and password.');
      return;
    }
    setSubmitting(true);
    try {
      const result = await login(email.trim(), password);
      if (result.mfaRequired && result.mfaToken) {
        setMfaToken(result.mfaToken);
      } else {
        navigate(from, {replace: true});
      }
    } catch (err) {
      setError(extractApiError(err, 'Invalid credentials.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleMfaSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mfaToken) return;
    setError(null);
    setSubmitting(true);
    try {
      await verifyMfaLogin(mfaToken, mfaCode);
      navigate(from, {replace: true});
    } catch (err) {
      setError(extractApiError(err, 'Invalid verification code.'));
    } finally {
      setSubmitting(false);
    }
  };

  const hasOAuth = oauthProviders.google || oauthProviders.github;

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="sm:mx-auto sm:w-full sm:max-w-md">
        <div className="flex items-center justify-center gap-2.5 mb-6">
          <div className="h-9 w-9 rounded-md bg-slate-900 text-white flex items-center justify-center">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <span className="text-xl font-bold tracking-tight text-slate-900">TrustShare</span>
        </div>

        <div className="bg-white border border-slate-200 rounded-lg p-8">
          <h1 className="text-xl font-semibold text-slate-900">
            {mfaToken ? 'Two-factor verification' : 'Sign in to your workspace'}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            {mfaToken
              ? 'Enter the 6-digit code from your authenticator app or a recovery code.'
              : 'Encrypted file management and controlled team collaboration.'}
          </p>

          {!mfaToken ? (
            <form onSubmit={handleSubmit} className="mt-6 space-y-4">
              <div>
                <label htmlFor="login-email" className="block text-xs font-medium text-slate-700 mb-1.5">
                  Work Email
                </label>
                <input
                  id="login-email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="alice@company.com"
                  className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-md text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-600/20 focus:border-blue-600"
                />
              </div>

              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label htmlFor="login-password" className="block text-xs font-medium text-slate-700">
                    Password
                  </label>
                  <Link to="/forgot-password" className="text-xs font-medium text-blue-700 hover:underline">
                    Forgot password?
                  </Link>
                </div>
                <input
                  id="login-password"
                  type="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••••••"
                  className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-md text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-600/20 focus:border-blue-600"
                />
              </div>

              {error && (
                <div className="p-3 text-xs text-red-700 bg-red-50 border border-red-200 rounded-md">
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2.5 px-4 text-sm font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 disabled:opacity-60 transition-colors cursor-pointer"
              >
                {submitting ? 'Signing in...' : 'Sign In'}
              </button>
            </form>
          ) : (
            <form onSubmit={handleMfaSubmit} className="mt-6 space-y-4">
              <div>
                <label htmlFor="mfa-code" className="block text-xs font-medium text-slate-700 mb-1.5">
                  Authenticator or Recovery Code
                </label>
                <input
                  id="mfa-code"
                  type="text"
                  autoFocus
                  required
                  value={mfaCode}
                  onChange={(e) => setMfaCode(e.target.value)}
                  placeholder="123456 or ABCD-EF12"
                  className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-md text-slate-900 font-mono focus:outline-none focus:ring-2 focus:ring-blue-600/20 focus:border-blue-600"
                />
              </div>

              {error && (
                <div className="p-3 text-xs text-red-700 bg-red-50 border border-red-200 rounded-md">
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2.5 px-4 text-sm font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 disabled:opacity-60 transition-colors cursor-pointer"
              >
                {submitting ? 'Verifying...' : 'Verify & Sign In'}
              </button>
              <button
                type="button"
                onClick={() => {
                  setMfaToken(null);
                  setMfaCode('');
                  setError(null);
                }}
                className="w-full py-2 px-4 text-xs font-medium text-slate-600 hover:text-slate-900 cursor-pointer"
              >
                Back to password sign in
              </button>
            </form>
          )}

          {!mfaToken && hasOAuth && (
            <div className="mt-5 pt-5 border-t border-slate-100 space-y-2.5">
              <p className="text-[11px] font-medium text-slate-500 text-center uppercase tracking-wider">
                Or continue with SSO
              </p>
              {oauthProviders.google && (
                <a
                  href={`${API_BASE}/auth/oauth/google/login`}
                  className="w-full flex items-center justify-center gap-2 py-2 px-4 text-xs font-medium text-slate-800 bg-white border border-slate-300 rounded-md hover:bg-slate-50"
                >
                  Continue with Google
                </a>
              )}
              {oauthProviders.github && (
                <a
                  href={`${API_BASE}/auth/oauth/github/login`}
                  className="w-full flex items-center justify-center gap-2 py-2 px-4 text-xs font-medium text-slate-800 bg-white border border-slate-300 rounded-md hover:bg-slate-50"
                >
                  Continue with GitHub
                </a>
              )}
            </div>
          )}

          <div className="mt-6 pt-5 border-t border-slate-100 flex items-center justify-between text-xs text-slate-600">
            <span>New to TrustShare?</span>
            <Link to="/register" className="font-semibold text-blue-700 hover:underline">
              Create an account
            </Link>
          </div>
        </div>

        <div className="mt-4 flex items-center justify-center gap-2 text-xs text-slate-500">
          <Lock className="h-3.5 w-3.5" />
          <span>AES-256-GCM Encryption · MFA · OAuth2 &amp; JWT Control</span>
        </div>
      </div>
    </div>
  );
}
