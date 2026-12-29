import React, {useCallback, useEffect, useState} from 'react';
import {Link, useNavigate, useParams} from 'react-router-dom';
import {ArrowLeft, Download, Eye, Lock, RotateCcw, Share2, Trash2, Upload} from 'lucide-react';
import {AppLayout} from '../components/AppLayout';
import {ConfirmDialog} from '../components/ConfirmDialog';
import {DocumentPreviewModal} from '../components/DocumentPreviewModal';
import {ShareModal} from '../components/ShareModal';
import {useAuth} from '../context/AuthContext';
import {apiClient, extractApiError} from '../services/apiClient';
import type {FileDetail, PermissionLevel} from '../types/api';
import {formatBytes, formatDateTime, triggerBlobDownload} from '../utils/format';

export function FileDetailPage() {
  const {fileId} = useParams<{fileId: string}>();
  const navigate = useNavigate();
  const {user} = useAuth();
  const isSuperAdmin = user?.role.name === 'Super Admin';
  const isGuest = user?.role.name === 'Guest';

  const [file, setFile] = useState<FileDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [shareOpen, setShareOpen] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [metaName, setMetaName] = useState('');
  const [metaDesc, setMetaDesc] = useState('');
  const [metaTags, setMetaTags] = useState('');
  const [savingMeta, setSavingMeta] = useState(false);
  const [uploadingVersion, setUploadingVersion] = useState(false);

  const loadDetail = useCallback(async () => {
    if (!fileId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.get<FileDetail>(`/files/${fileId}`);
      setFile(res.data);
      setMetaName(res.data.original_filename);
      setMetaDesc(res.data.description || '');
      setMetaTags((res.data.tags || []).join(', '));
    } catch (err) {
      setError(extractApiError(err, 'Unable to load file details.'));
    } finally {
      setLoading(false);
    }
  }, [fileId]);

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  const handleDownload = async () => {
    if (!file) return;
    try {
      const res = await apiClient.get<Blob>(`/files/${file.id}/download`, {
        responseType: 'blob',
      });
      triggerBlobDownload(res.data, file.original_filename);
    } catch (err) {
      setError(extractApiError(err, 'Decryption or download failed.'));
    }
  };

  const handleSaveMetadata = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setSavingMeta(true);
    setError(null);
    try {
      await apiClient.patch(`/files/${file.id}`, {
        original_filename: metaName.trim(),
        description: metaDesc.trim(),
        tags: metaTags
          .split(',')
          .map((t) => t.trim())
          .filter(Boolean),
      });
      await loadDetail();
    } catch (err) {
      setError(extractApiError(err, 'Could not update file metadata.'));
    } finally {
      setSavingMeta(false);
    }
  };

  const handleVersionUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0];
    if (!file || !selected) return;
    setUploadingVersion(true);
    setError(null);
    try {
      const form = new FormData();
      form.append('file', selected);
      const res = await apiClient.post<FileDetail>(`/files/${file.id}/versions`, form);
      setFile(res.data);
      setMetaName(res.data.original_filename);
    } catch (err) {
      setError(extractApiError(err, 'Could not upload new version.'));
    } finally {
      setUploadingVersion(false);
      e.target.value = '';
    }
  };

  const handleDownloadVersion = async (versionNumber: number) => {
    if (!file) return;
    try {
      const res = await apiClient.get<Blob>(
        `/files/${file.id}/versions/${versionNumber}/download`,
        {responseType: 'blob'},
      );
      triggerBlobDownload(res.data, `v${versionNumber}-${file.original_filename}`);
    } catch (err) {
      setError(extractApiError(err, 'Could not download version.'));
    }
  };

  const handleRestoreVersion = async (versionNumber: number) => {
    if (!file) return;
    try {
      const res = await apiClient.post<FileDetail>(
        `/files/${file.id}/versions/${versionNumber}/restore`,
      );
      setFile(res.data);
    } catch (err) {
      setError(extractApiError(err, 'Could not restore version.'));
    }
  };

  const handlePermissionChange = async (targetUserId: string, level: PermissionLevel) => {
    if (!file) return;
    try {
      await apiClient.put(`/files/${file.id}/permissions/${targetUserId}`, {
        permission_level: level,
      });
      await loadDetail();
    } catch (err) {
      setError(extractApiError(err, 'Failed to update permission.'));
    }
  };

  const handleDelete = async () => {
    if (!file) return;
    setDeleting(true);
    try {
      await apiClient.delete(`/files/${file.id}`);
      navigate('/files', {replace: true});
    } catch (err) {
      setError(extractApiError(err, 'Failed to delete file.'));
      setDeleting(false);
    }
  };

  const isOwner = file?.effective_permission === 'OWNER';
  const canShare = isOwner && !isSuperAdmin && !isGuest;
  const canDownload =
    !isGuest &&
    (file?.effective_permission === 'OWNER' ||
      file?.effective_permission === 'EDITOR' ||
      file?.effective_permission === 'DOWNLOADER');

  return (
    <AppLayout title={file?.original_filename || 'File Details'} breadcrumb="Files / Details">
      <div className="mb-5">
        <Link
          to="/files"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to My Files
        </Link>
      </div>

      {error && (
        <div className="mb-5 p-3.5 text-sm text-red-700 bg-red-50 border border-red-200 rounded-md">
          {error}
        </div>
      )}

      {loading ? (
        <div className="bg-white border border-slate-200 rounded-lg p-8 animate-pulse space-y-4">
          <div className="h-6 w-64 bg-slate-200 rounded" />
          <div className="h-4 w-96 bg-slate-100 rounded" />
        </div>
      ) : file ? (
        <div className="space-y-6">
          <section className="bg-white border border-slate-200 rounded-lg p-6 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div className="min-w-0">
              <h2 className="text-lg font-semibold text-slate-900 truncate">
                {file.original_filename}
              </h2>
              <p className="text-xs text-slate-500 mt-1 font-mono tabular-nums">
                {file.category} · {formatBytes(file.file_size)} · {file.content_type} · Version{' '}
                {file.current_version} · Access: {file.effective_permission}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setPreviewOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-50 whitespace-nowrap cursor-pointer"
              >
                <Eye className="h-3.5 w-3.5" />
                Preview
              </button>
              {canDownload && (
                <button
                  type="button"
                  onClick={handleDownload}
                  className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 whitespace-nowrap cursor-pointer"
                >
                  <Download className="h-3.5 w-3.5" />
                  Decrypt &amp; Download
                </button>
              )}
              {isOwner && !isGuest && (
                <>
                  {canShare && (
                    <button
                      type="button"
                      onClick={() => setShareOpen(true)}
                      className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-50 whitespace-nowrap cursor-pointer"
                    >
                      <Share2 className="h-3.5 w-3.5" />
                      Share
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setDeleteOpen(true)}
                    className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-red-600 bg-white border border-red-200 rounded-md hover:bg-red-50 whitespace-nowrap cursor-pointer"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Delete
                  </button>
                </>
              )}
            </div>
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <section className="bg-white border border-slate-200 rounded-lg p-6">
              <div className="flex items-center gap-2 mb-4">
                <Lock className="h-4 w-4 text-emerald-700" />
                <h3 className="text-sm font-semibold text-slate-900">
                  Cryptographic &amp; Storage Metadata
                </h3>
              </div>

              <dl className="divide-y divide-slate-100 text-xs">
                <div className="py-2.5 flex justify-between gap-4">
                  <dt className="text-slate-500">Encryption Algorithm</dt>
                  <dd className="font-mono text-slate-900">
                    {file.encryption?.algorithm || 'AES-256-GCM'}
                  </dd>
                </div>
                <div className="py-2.5 flex justify-between gap-4">
                  <dt className="text-slate-500">Container Format</dt>
                  <dd className="font-mono text-slate-900">
                    {file.encryption?.format_version || 'TSAEAD1'} ({file.encryption?.total_chunks || 1}{' '}
                    chunks)
                  </dd>
                </div>
                <div className="py-2.5 flex justify-between gap-4">
                  <dt className="text-slate-500">Envelope Key Version</dt>
                  <dd className="font-mono text-slate-900">
                    {file.encryption?.key_version || 'v1'}
                  </dd>
                </div>
                <div className="py-2.5 flex justify-between gap-4">
                  <dt className="text-slate-500">Storage Backend</dt>
                  <dd className="font-mono text-slate-900 uppercase">{file.storage_provider}</dd>
                </div>
                <div className="py-2.5 flex justify-between gap-4">
                  <dt className="text-slate-500">Plaintext SHA-256</dt>
                  <dd className="font-mono text-slate-900 truncate max-w-xs">
                    {file.encryption?.plaintext_sha256 || '—'}
                  </dd>
                </div>
                <div className="py-2.5 flex justify-between gap-4">
                  <dt className="text-slate-500">Uploaded At</dt>
                  <dd className="font-mono tabular-nums text-slate-900">
                    {formatDateTime(file.created_at)}
                  </dd>
                </div>
              </dl>
            </section>

            <section className="bg-white border border-slate-200 rounded-lg p-6">
              <div className="flex items-center justify-between gap-2 mb-4">
                <h3 className="text-sm font-semibold text-slate-900">Version History</h3>
                {(isOwner || file.effective_permission === 'EDITOR') && (
                  <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 cursor-pointer">
                    <Upload className="h-3.5 w-3.5" />
                    {uploadingVersion ? 'Uploading...' : 'Upload New Version'}
                    <input
                      type="file"
                      className="hidden"
                      disabled={uploadingVersion}
                      onChange={handleVersionUpload}
                    />
                  </label>
                )}
              </div>
              <div className="divide-y divide-slate-100 text-xs">
                {file.versions.map((ver) => (
                  <div key={ver.id} className="py-2.5 flex items-center justify-between gap-3">
                    <div>
                      <p className="font-medium text-slate-900 font-mono">
                        Version {ver.version_number}
                        {ver.version_number === file.current_version && (
                          <span className="ml-2 px-1.5 py-0.5 text-[10px] bg-blue-50 text-blue-700 rounded-sm">
                            Current
                          </span>
                        )}
                      </p>
                      <p className="text-slate-500 font-mono tabular-nums">
                        {formatDateTime(ver.created_at)}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono tabular-nums text-slate-700">
                        {formatBytes(ver.file_size)}
                      </span>
                      {canDownload && (
                        <button
                          type="button"
                          title="Download this version"
                          onClick={() => handleDownloadVersion(ver.version_number)}
                          className="p-1 text-slate-500 hover:text-slate-900 cursor-pointer"
                        >
                          <Download className="h-3.5 w-3.5" />
                        </button>
                      )}
                      {isOwner && ver.version_number !== file.current_version && (
                        <button
                          type="button"
                          title="Restore this version"
                          onClick={() => handleRestoreVersion(ver.version_number)}
                          className="p-1 text-slate-500 hover:text-blue-700 cursor-pointer"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </div>

          {isOwner && (
            <section className="bg-white border border-slate-200 rounded-lg p-6">
              <h3 className="text-sm font-semibold text-slate-900 mb-3">File Metadata</h3>
              <form onSubmit={handleSaveMetadata} className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                <div>
                  <label className="block text-slate-600 mb-1">Display Name</label>
                  <input
                    type="text"
                    required
                    value={metaName}
                    onChange={(e) => setMetaName(e.target.value)}
                    className="w-full px-3 py-1.5 border border-slate-200 rounded-md"
                  />
                </div>
                <div>
                  <label className="block text-slate-600 mb-1">Tags (comma-separated)</label>
                  <input
                    type="text"
                    value={metaTags}
                    onChange={(e) => setMetaTags(e.target.value)}
                    placeholder="finance, q4, confidential"
                    className="w-full px-3 py-1.5 border border-slate-200 rounded-md"
                  />
                </div>
                <div>
                  <label className="block text-slate-600 mb-1">Description</label>
                  <input
                    type="text"
                    value={metaDesc}
                    onChange={(e) => setMetaDesc(e.target.value)}
                    placeholder="Optional notes"
                    className="w-full px-3 py-1.5 border border-slate-200 rounded-md"
                  />
                </div>
                <div className="md:col-span-3">
                  <button
                    type="submit"
                    disabled={savingMeta}
                    className="px-4 py-1.5 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
                  >
                    {savingMeta ? 'Saving...' : 'Save Metadata'}
                  </button>
                </div>
              </form>
            </section>
          )}

          {isOwner && (
            <section className="bg-white border border-slate-200 rounded-lg p-6">
              <h3 className="text-sm font-semibold text-slate-900 mb-4">
                Authorized Collaborator Permissions
              </h3>
              {file.permissions.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No collaborators have explicit permissions yet. Use the Share button to invite users.
                </p>
              ) : (
                <div className="divide-y divide-slate-100">
                  {file.permissions.map((perm) => (
                    <div
                      key={perm.id}
                      className="py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
                    >
                      <div>
                        <p className="text-sm font-medium text-slate-900">{perm.user_name}</p>
                        <p className="text-xs text-slate-500 font-mono">{perm.user_email}</p>
                      </div>
                      <select
                        value={perm.permission_level}
                        onChange={(e) =>
                          handlePermissionChange(perm.user_id, e.target.value as PermissionLevel)
                        }
                        className="px-3 py-1.5 text-xs bg-white border border-slate-200 rounded-md text-slate-800"
                      >
                        <option value="VIEWER">VIEWER (Preview Only)</option>
                        <option value="DOWNLOADER">DOWNLOADER (Preview &amp; Download)</option>
                        <option value="EDITOR">EDITOR</option>
                      </select>
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}
        </div>
      ) : null}

      {file && (
        <DocumentPreviewModal
          isOpen={previewOpen}
          onClose={() => setPreviewOpen(false)}
          fileName={file.original_filename}
          contentType={file.content_type}
          fileSize={file.file_size}
          previewUrl={`/files/${file.id}/preview`}
          canDownload={canDownload}
          onDownload={() => void handleDownload()}
        />
      )}

      <ShareModal
        file={shareOpen ? file : null}
        onClose={() => setShareOpen(false)}
        onShared={() => loadDetail()}
      />

      <ConfirmDialog
        open={deleteOpen}
        title="Delete Encrypted File"
        description={`Permanently delete "${file?.original_filename}" and revoke all shares?`}
        confirmLabel="Delete"
        destructive
        busy={deleting}
        onCancel={() => setDeleteOpen(false)}
        onConfirm={handleDelete}
      />
    </AppLayout>
  );
}
