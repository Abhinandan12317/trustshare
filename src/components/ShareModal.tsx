import React, {useEffect, useState} from 'react';
import {Building2, Check, Copy, Link2, Users, X} from 'lucide-react';
import {useAuth} from '../context/AuthContext';
import {apiClient, extractApiError} from '../services/apiClient';
import type {
  FileItem,
  PermissionLevel,
  ShareCreatedResponse,
  UserSearchItem,
} from '../types/api';

interface ShareModalProps {
  file: FileItem | null;
  onClose: () => void;
  onShared?: (share: ShareCreatedResponse) => void;
}

interface OrgOption {
  id: string;
  name: string;
}

interface TeamOption {
  id: string;
  name: string;
}

type ShareMode = 'user' | 'link' | 'org' | 'team';

export function ShareModal({file, onClose, onShared}: ShareModalProps) {
  const {user} = useAuth();
  const [mode, setMode] = useState<ShareMode>('user');
  const [recipientEmail, setRecipientEmail] = useState('');
  const [collaborators, setCollaborators] = useState<UserSearchItem[]>([]);
  const [orgs, setOrgs] = useState<OrgOption[]>([]);
  const [selectedOrgId, setSelectedOrgId] = useState('');
  const [teams, setTeams] = useState<TeamOption[]>([]);
  const [selectedTeamId, setSelectedTeamId] = useState('');
  const [permission, setPermission] = useState<PermissionLevel>('DOWNLOADER');
  const [expiresHours, setExpiresHours] = useState<string>('24');
  const [maxDownloads, setMaxDownloads] = useState<string>('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createdShare, setCreatedShare] = useState<ShareCreatedResponse | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const isRestrictedRole = user?.role.name === 'Super Admin' || user?.role.name === 'Guest';

  useEffect(() => {
    if (!file || mode !== 'user') return;
    let active = true;
    const timer = window.setTimeout(async () => {
      try {
        const res = await apiClient.get<UserSearchItem[]>('/users/collaborators', {
          params: {q: recipientEmail},
        });
        if (active) setCollaborators(res.data);
      } catch {
        // Ignore search transient errors
      }
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [file, mode, recipientEmail]);

  useEffect(() => {
    if (!file || (mode !== 'org' && mode !== 'team')) return;
    let active = true;
    apiClient
      .get<OrgOption[]>('/organizations/')
      .then((res) => {
        if (!active) return;
        setOrgs(res.data);
        if (res.data.length > 0 && !selectedOrgId) {
          setSelectedOrgId(res.data[0].id);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [file, mode, selectedOrgId]);

  useEffect(() => {
    if (!file || mode !== 'team' || !selectedOrgId) {
      setTeams([]);
      return;
    }
    let active = true;
    apiClient
      .get<TeamOption[]>(`/organizations/${selectedOrgId}/teams`)
      .then((res) => {
        if (!active) return;
        setTeams(res.data);
        setSelectedTeamId(res.data[0]?.id || '');
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [file, mode, selectedOrgId]);

  if (!file) return null;

  const generatedUrl = createdShare?.share_token
    ? `${window.location.origin}/share/${createdShare.share_token}`
    : null;

  const handleCopy = async () => {
    if (!generatedUrl) return;
    await navigator.clipboard.writeText(generatedUrl);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (mode === 'user' && !recipientEmail.trim()) {
      setError('Enter or select a recipient email address.');
      return;
    }
    if ((mode === 'org' || mode === 'team') && !selectedOrgId) {
      setError('Select an organization first.');
      return;
    }
    if (mode === 'team' && !selectedTeamId) {
      setError('Select a team first.');
      return;
    }

    setSubmitting(true);
    try {
      const expiresAt =
        expiresHours && Number(expiresHours) > 0
          ? new Date(Date.now() + Number(expiresHours) * 3600 * 1000).toISOString()
          : null;

      if (mode === 'org') {
        const res = await apiClient.post<{message: string}>(
          `/organizations/${selectedOrgId}/files`,
          {file_id: file.id, permission_level: permission, expires_at: expiresAt},
        );
        setSuccessMessage(res.data.message);
        return;
      }

      if (mode === 'team') {
        await apiClient.post(`/organizations/${selectedOrgId}/teams/${selectedTeamId}/files`, {
          file_id: file.id,
          permission_level: permission,
          expires_at: expiresAt,
        });
        setSuccessMessage(`Shared '${file.original_filename}' with the selected team.`);
        return;
      }

      const payload: Record<string, unknown> = {
        file_id: file.id,
        is_link_share: mode === 'link',
        permission_level: permission,
      };
      if (mode === 'user') {
        payload.recipient_email = recipientEmail.trim();
      }
      if (expiresHours && Number(expiresHours) > 0) {
        payload.expires_in_hours = Number(expiresHours);
      }
      if (maxDownloads && Number(maxDownloads) > 0) {
        payload.max_downloads = Number(maxDownloads);
      }

      const res = await apiClient.post<ShareCreatedResponse>('/shares/', payload);
      setCreatedShare(res.data);
      onShared?.(res.data);
    } catch (err) {
      setError(extractApiError(err, 'Could not create share.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleClose = () => {
    setCreatedShare(null);
    setSuccessMessage(null);
    setRecipientEmail('');
    setError(null);
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 px-4"
      role="dialog"
      aria-modal="true"
    >
      <div className="w-full max-w-lg bg-white border border-slate-200 rounded-lg p-6">
        <div className="flex items-center justify-between pb-4 border-b border-slate-200">
          <div className="min-w-0 pr-4">
            <h2 className="text-lg font-semibold text-slate-900 truncate">
              Share {file.original_filename}
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Share individually, with your organization or team, or via temporary link.
            </p>
          </div>
          <button
            type="button"
            onClick={handleClose}
            className="p-1.5 text-slate-500 hover:text-slate-900 rounded-md cursor-pointer"
            aria-label="Close share dialog"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {isRestrictedRole ? (
          <div className="mt-5 p-4 bg-amber-50 border border-amber-200 rounded-md text-xs text-amber-900">
            {user?.role.name === 'Super Admin'
              ? 'Platform Administrators cannot share files. Admins monitor activity, review role requests, and control platform access.'
              : 'Guest accounts cannot share files. Guests can only receive and view shared files.'}
          </div>
        ) : createdShare || successMessage ? (
          <div className="mt-5 space-y-4">
            <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-md">
              <p className="text-sm font-medium text-emerald-900">
                {successMessage
                  ? successMessage
                  : createdShare?.is_link_share
                    ? 'Temporary access link generated'
                    : `Shared with ${createdShare?.recipient_email}`}
              </p>
              {createdShare && (
                <p className="text-xs text-emerald-700 mt-1">
                  Permission: {createdShare.permission_level}
                  {createdShare.max_downloads ? ` · Max downloads: ${createdShare.max_downloads}` : ''}
                </p>
              )}
            </div>

            {generatedUrl && (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1.5">
                  One-Time Shareable Link (stored hashed on server)
                </label>
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    readOnly
                    value={generatedUrl}
                    className="flex-1 px-3 py-2 text-xs font-mono bg-slate-50 border border-slate-200 rounded-md text-slate-800"
                  />
                  <button
                    type="button"
                    onClick={handleCopy}
                    className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 whitespace-nowrap shrink-0 cursor-pointer"
                  >
                    {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                    {copied ? 'Copied' : 'Copy Link'}
                  </button>
                </div>
              </div>
            )}

            <div className="flex justify-end pt-2">
              <button
                type="button"
                onClick={handleClose}
                className="px-4 py-2 text-sm font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 cursor-pointer"
              >
                Done
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-1 p-1 bg-slate-100 rounded-md">
              {[
                {id: 'user' as ShareMode, label: 'User', Icon: Users},
                {id: 'org' as ShareMode, label: 'Org', Icon: Building2},
                {id: 'team' as ShareMode, label: 'Team', Icon: Users},
                {id: 'link' as ShareMode, label: 'Link', Icon: Link2},
              ].map(({id, label, Icon}) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => {
                    setMode(id);
                    setError(null);
                  }}
                  className={`flex items-center justify-center gap-1.5 py-2 text-xs font-medium rounded transition-colors cursor-pointer ${
                    mode === id
                      ? 'bg-white text-slate-900 shadow-xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {label}
                </button>
              ))}
            </div>

            {mode === 'user' && (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1.5">
                  Recipient Email
                </label>
                <input
                  type="email"
                  value={recipientEmail}
                  onChange={(e) => setRecipientEmail(e.target.value)}
                  placeholder="colleague@company.com"
                  className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-md text-slate-900"
                />
                {collaborators.length > 0 && (
                  <div className="mt-2 max-h-28 overflow-y-auto border border-slate-200 rounded-md divide-y divide-slate-100">
                    {collaborators.map((collab) => (
                      <button
                        key={collab.id}
                        type="button"
                        onClick={() => setRecipientEmail(collab.email)}
                        className="w-full px-3 py-1.5 text-left text-xs hover:bg-slate-50 flex items-center justify-between cursor-pointer"
                      >
                        <span className="font-medium text-slate-800">{collab.full_name}</span>
                        <span className="text-slate-500 font-mono">{collab.email}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {(mode === 'org' || mode === 'team') && (
              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1.5">
                    Organization
                  </label>
                  <select
                    value={selectedOrgId}
                    onChange={(e) => setSelectedOrgId(e.target.value)}
                    className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-md text-slate-900"
                  >
                    {orgs.length === 0 && <option value="">No organizations found</option>}
                    {orgs.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name}
                      </option>
                    ))}
                  </select>
                </div>
                {mode === 'team' && (
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1.5">Team</label>
                    <select
                      value={selectedTeamId}
                      onChange={(e) => setSelectedTeamId(e.target.value)}
                      className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-md text-slate-900"
                    >
                      {teams.length === 0 && <option value="">No teams in this organization</option>}
                      {teams.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1.5">
                  Permission
                </label>
                <select
                  value={permission}
                  onChange={(e) => setPermission(e.target.value as PermissionLevel)}
                  className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-md text-slate-900"
                >
                  <option value="VIEWER">View Only</option>
                  <option value="DOWNLOADER">Download</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1.5">
                  Expires In
                </label>
                <select
                  value={expiresHours}
                  onChange={(e) => setExpiresHours(e.target.value)}
                  className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-md text-slate-900"
                >
                  <option value="1">1 Hour</option>
                  <option value="24">24 Hours</option>
                  <option value="168">7 Days</option>
                  <option value="720">30 Days</option>
                  <option value="">No Expiration</option>
                </select>
              </div>
              {(mode === 'user' || mode === 'link') && (
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1.5">
                    Max Downloads
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={10000}
                    value={maxDownloads}
                    onChange={(e) => setMaxDownloads(e.target.value)}
                    placeholder="Unlimited"
                    className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-md text-slate-900 font-mono tabular-nums"
                  />
                </div>
              )}
            </div>

            {error && (
              <div className="p-3 text-xs text-red-700 bg-red-50 border border-red-200 rounded-md">
                {error}
              </div>
            )}

            <div className="flex justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={handleClose}
                className="px-4 py-2 text-sm font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-50 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="px-4 py-2 text-sm font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
              >
                {submitting
                  ? 'Sharing...'
                  : mode === 'link'
                    ? 'Generate Share Link'
                    : mode === 'org'
                      ? 'Share With Organization'
                      : mode === 'team'
                        ? 'Share With Team'
                        : 'Share With User'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
