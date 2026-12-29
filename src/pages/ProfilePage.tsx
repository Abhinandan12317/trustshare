import React, {useCallback, useEffect, useState} from 'react';
import {useNavigate} from 'react-router-dom';
import {AppLayout} from '../components/AppLayout';
import {useAuth} from '../context/AuthContext';
import {useToast} from '../context/ToastContext';
import {apiClient, extractApiError} from '../services/apiClient';
import {formatBytes, formatDateTime} from '../utils/format';

export function ProfilePage() {
  const {user, refreshUser, logout} = useAuth();
  const {showToast} = useToast();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState(user?.full_name || '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [changingPw, setChangingPw] = useState(false);
  const [pwError, setPwError] = useState<string | null>(null);

  // MFA state
  const [mfaSetup, setMfaSetup] = useState<{
    secret: string;
    otpauth_uri: string;
    recovery_codes: string[];
  } | null>(null);
  const [mfaCode, setMfaCode] = useState('');
  const [disablePw, setDisablePw] = useState('');
  const [disableCode, setDisableCode] = useState('');
  const [mfaBusy, setMfaBusy] = useState(false);
  const [mfaError, setMfaError] = useState<string | null>(null);

  // Role request state (Organization Admin / Manager require Super Admin approval)
  const [requestedRole, setRequestedRole] = useState<'Organization Admin' | 'Manager'>('Manager');
  const [roleReason, setRoleReason] = useState('');
  const [roleReqBusy, setRoleReqBusy] = useState(false);
  const [roleRequests, setRoleRequests] = useState<
    Array<{
      id: string;
      requested_role: string;
      status: string;
      reason: string | null;
      review_note: string | null;
      created_at: string;
    }>
  >([]);

  const loadRoleRequests = useCallback(async () => {
    try {
      const res = await apiClient.get('/users/role-requests/me');
      setRoleRequests(res.data);
    } catch {
      // non-blocking
    }
  }, []);

  useEffect(() => {
    void loadRoleRequests();
  }, [loadRoleRequests]);

  const handleSubmitRoleRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setRoleReqBusy(true);
    try {
      await apiClient.post('/users/role-requests', {
        requested_role: requestedRole,
        reason: roleReason.trim() || null,
      });
      setRoleReason('');
      showToast(`Role request for ${requestedRole} submitted for admin approval.`, 'success');
      await loadRoleRequests();
    } catch (err) {
      showToast(extractApiError(err, 'Could not submit role request.'), 'error');
    } finally {
      setRoleReqBusy(false);
    }
  };

  const handleStartMfa = async () => {
    setMfaError(null);
    setMfaBusy(true);
    try {
      const res = await apiClient.post<{
        secret: string;
        otpauth_uri: string;
        recovery_codes: string[];
      }>('/auth/mfa/setup');
      setMfaSetup(res.data);
    } catch (err) {
      setMfaError(extractApiError(err, 'Could not start MFA setup.'));
    } finally {
      setMfaBusy(false);
    }
  };

  const handleEnableMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    setMfaError(null);
    setMfaBusy(true);
    try {
      await apiClient.post('/auth/mfa/enable', {code: mfaCode.trim()});
      setMfaSetup(null);
      setMfaCode('');
      await refreshUser();
      showToast('Two-factor authentication enabled.', 'success');
    } catch (err) {
      setMfaError(extractApiError(err, 'Invalid authenticator code.'));
    } finally {
      setMfaBusy(false);
    }
  };

  const handleDisableMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    setMfaError(null);
    setMfaBusy(true);
    try {
      await apiClient.post('/auth/mfa/disable', {
        password: disablePw,
        code: disableCode.trim(),
      });
      setDisablePw('');
      setDisableCode('');
      await refreshUser();
      showToast('Two-factor authentication disabled.', 'success');
    } catch (err) {
      setMfaError(extractApiError(err, 'Could not disable MFA.'));
    } finally {
      setMfaBusy(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSavedMsg(null);
    setSaving(true);
    try {
      await apiClient.patch('/users/me', {full_name: fullName.trim()});
      await refreshUser();
      setSavedMsg('Profile updated.');
    } catch (err) {
      setError(extractApiError(err, 'Could not update profile.'));
    } finally {
      setSaving(false);
    }
  };

  const handlePasswordChange = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwError(null);
    if (newPassword !== confirmPassword) {
      setPwError('New password and confirmation do not match.');
      return;
    }
    setChangingPw(true);
    try {
      await apiClient.patch('/users/me/password', {
        current_password: currentPassword,
        new_password: newPassword,
      });
      showToast('Password updated. Please sign in with your new password.', 'success');
      await logout();
      navigate('/login', {replace: true});
    } catch (err) {
      setPwError(extractApiError(err, 'Could not change password.'));
    } finally {
      setChangingPw(false);
    }
  };

  return (
    <AppLayout title="Account Settings" breadcrumb="Profile">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          <section className="bg-white border border-slate-200 rounded-lg p-6">
            <h2 className="text-sm font-semibold text-slate-900">User Profile</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Update your display name for collaborator sharing records.
            </p>

            <form onSubmit={handleSave} className="mt-5 space-y-4 max-w-md">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1.5">Full Name</label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-md text-slate-900"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1.5">
                  Email Address
                </label>
                <input
                  type="email"
                  readOnly
                  value={user?.email || ''}
                  className="w-full px-3 py-2 text-sm bg-slate-50 border border-slate-200 rounded-md text-slate-600 font-mono"
                />
              </div>

              {savedMsg && (
                <div className="p-3 text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-md">
                  {savedMsg}
                </div>
              )}
              {error && (
                <div className="p-3 text-xs text-red-700 bg-red-50 border border-red-200 rounded-md">
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={saving}
                className="px-4 py-2 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
              >
                {saving ? 'Saving...' : 'Save Changes'}
              </button>
            </form>
          </section>

          <section className="bg-white border border-slate-200 rounded-lg p-6">
            <h2 className="text-sm font-semibold text-slate-900">Change Password</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Changing your password revokes your current session immediately and notifies your inbox.
            </p>

            <form onSubmit={handlePasswordChange} className="mt-5 space-y-4 max-w-md">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1.5">
                  Current Password
                </label>
                <input
                  type="password"
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-md text-slate-900"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1.5">
                  New Password
                </label>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-md text-slate-900"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1.5">
                  Confirm New Password
                </label>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-md text-slate-900"
                />
              </div>

              {pwError && (
                <div className="p-3 text-xs text-red-700 bg-red-50 border border-red-200 rounded-md">
                  {pwError}
                </div>
              )}

              <button
                type="submit"
                disabled={changingPw}
                className="px-4 py-2 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
              >
                {changingPw ? 'Updating...' : 'Update Password'}
              </button>
            </form>
          </section>

          <section className="bg-white border border-slate-200 rounded-lg p-6">
            <div className="flex items-center justify-between gap-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Two-Factor Authentication (TOTP MFA)
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Protect your account with an authenticator app (Google Authenticator, Authy, 1Password).
                </p>
              </div>
              <span
                className={`px-2 py-0.5 text-[11px] font-medium rounded-sm ${
                  user?.mfa_enabled
                    ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                    : 'bg-slate-100 text-slate-600'
                }`}
              >
                {user?.mfa_enabled ? 'Enabled' : 'Disabled'}
              </span>
            </div>

            {mfaError && (
              <div className="mt-4 p-3 text-xs text-red-700 bg-red-50 border border-red-200 rounded-md">
                {mfaError}
              </div>
            )}

            {!user?.mfa_enabled && !mfaSetup && (
              <button
                type="button"
                disabled={mfaBusy}
                onClick={handleStartMfa}
                className="mt-4 px-4 py-2 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
              >
                {mfaBusy ? 'Preparing...' : 'Set Up MFA'}
              </button>
            )}

            {!user?.mfa_enabled && mfaSetup && (
              <form onSubmit={handleEnableMfa} className="mt-4 space-y-4 max-w-lg">
                <div className="p-3 bg-slate-50 border border-slate-200 rounded-md space-y-2 text-xs">
                  <p className="font-medium text-slate-800">
                    1. Add this setup key to your authenticator app:
                  </p>
                  <code className="block p-2 bg-white border border-slate-200 rounded font-mono text-slate-900 break-all">
                    {mfaSetup.secret}
                  </code>
                  <p className="font-medium text-slate-800 pt-2">
                    2. Save these one-time recovery codes securely:
                  </p>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 font-mono text-[11px]">
                    {mfaSetup.recovery_codes.map((code) => (
                      <span
                        key={code}
                        className="px-2 py-1 bg-white border border-slate-200 rounded text-center text-slate-800"
                      >
                        {code}
                      </span>
                    ))}
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1.5">
                    3. Enter the 6-digit code from your app to activate
                  </label>
                  <input
                    type="text"
                    required
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value)}
                    placeholder="123456"
                    className="w-48 px-3 py-2 text-sm font-mono border border-slate-200 rounded-md text-slate-900"
                  />
                </div>
                <div className="flex gap-2">
                  <button
                    type="submit"
                    disabled={mfaBusy}
                    className="px-4 py-2 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
                  >
                    {mfaBusy ? 'Activating...' : 'Enable MFA'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setMfaSetup(null)}
                    className="px-3 py-2 text-xs text-slate-600 hover:text-slate-900 cursor-pointer"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            )}

            {user?.mfa_enabled && (
              <form onSubmit={handleDisableMfa} className="mt-4 space-y-3 max-w-md">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Current Password
                  </label>
                  <input
                    type="password"
                    required
                    value={disablePw}
                    onChange={(e) => setDisablePw(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-slate-200 rounded-md text-slate-900"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Authenticator or Recovery Code
                  </label>
                  <input
                    type="text"
                    required
                    value={disableCode}
                    onChange={(e) => setDisableCode(e.target.value)}
                    className="w-full px-3 py-2 text-sm font-mono border border-slate-200 rounded-md text-slate-900"
                  />
                </div>
                <button
                  type="submit"
                  disabled={mfaBusy}
                  className="px-4 py-2 text-xs font-medium text-red-700 bg-red-50 border border-red-200 rounded-md hover:bg-red-100 cursor-pointer"
                >
                  {mfaBusy ? 'Disabling...' : 'Disable MFA'}
                </button>
              </form>
            )}
          </section>

          {user?.role.name !== 'Super Admin' && (
            <section className="bg-white border border-slate-200 rounded-lg p-6">
              <h2 className="text-sm font-semibold text-slate-900">
                Request Organization Admin or Manager Role
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Elevated roles require approval from a Platform Administrator (Super Admin).
              </p>

              <form onSubmit={handleSubmitRoleRequest} className="mt-4 space-y-3 max-w-md">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Requested Role
                  </label>
                  <select
                    value={requestedRole}
                    onChange={(e) =>
                      setRequestedRole(e.target.value as 'Organization Admin' | 'Manager')
                    }
                    className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-md text-slate-900"
                  >
                    <option value="Manager">Manager</option>
                    <option value="Organization Admin">Organization Admin</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Justification (optional)
                  </label>
                  <input
                    type="text"
                    value={roleReason}
                    onChange={(e) => setRoleReason(e.target.value)}
                    placeholder="e.g. Leading the Security Engineering team"
                    className="w-full px-3 py-2 text-sm border border-slate-200 rounded-md text-slate-900"
                  />
                </div>
                <button
                  type="submit"
                  disabled={roleReqBusy}
                  className="px-4 py-2 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
                >
                  {roleReqBusy ? 'Submitting...' : 'Submit Role Request'}
                </button>
              </form>

              {roleRequests.length > 0 && (
                <div className="mt-5 pt-4 border-t border-slate-100 divide-y divide-slate-100 text-xs">
                  {roleRequests.map((req) => (
                    <div key={req.id} className="py-2 flex items-center justify-between gap-4">
                      <div>
                        <span className="font-semibold text-slate-900">{req.requested_role}</span>
                        <span className="ml-2 text-slate-500 font-mono">
                          {formatDateTime(req.created_at)}
                        </span>
                        {req.review_note && (
                          <p className="text-slate-600 mt-0.5">Admin note: {req.review_note}</p>
                        )}
                      </div>
                      <span
                        className={`px-2 py-0.5 text-[11px] font-medium rounded-sm ${
                          req.status === 'APPROVED'
                            ? 'bg-emerald-50 text-emerald-700'
                            : req.status === 'REJECTED'
                              ? 'bg-red-50 text-red-700'
                              : 'bg-amber-50 text-amber-800'
                        }`}
                      >
                        {req.status}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}
        </div>

        <section className="bg-white border border-slate-200 rounded-lg p-6 self-start">
          <h2 className="text-sm font-semibold text-slate-900 mb-4">Role &amp; Vault Quota</h2>
          {user && (
            <dl className="divide-y divide-slate-100 text-xs">
              <div className="py-2.5 flex justify-between">
                <dt className="text-slate-500">Assigned Role</dt>
                <dd className="font-semibold text-slate-900">{user.role.name}</dd>
              </div>
              <div className="py-2.5 flex justify-between">
                <dt className="text-slate-500">Account Status</dt>
                <dd className="text-emerald-700 font-medium">
                  {user.is_active ? 'Active' : 'Inactive'}
                </dd>
              </div>
              <div className="py-2.5 flex justify-between">
                <dt className="text-slate-500">Storage Used</dt>
                <dd className="font-mono tabular-nums text-slate-900">
                  {formatBytes(user.storage_used_bytes)}
                </dd>
              </div>
              <div className="py-2.5 flex justify-between">
                <dt className="text-slate-500">Total Quota</dt>
                <dd className="font-mono tabular-nums text-slate-900">
                  {formatBytes(user.storage_quota_bytes)}
                </dd>
              </div>
              <div className="py-2.5 flex justify-between">
                <dt className="text-slate-500">Member Since</dt>
                <dd className="font-mono tabular-nums text-slate-900">
                  {formatDateTime(user.created_at)}
                </dd>
              </div>
            </dl>
          )}
        </section>
      </div>
    </AppLayout>
  );
}
