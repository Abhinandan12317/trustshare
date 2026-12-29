import {useCallback, useEffect, useState} from 'react';
import {useNavigate} from 'react-router-dom';
import {
  ArrowRight,
  Bell,
  Building2,
  CheckCheck,
  CheckCircle2,
  FileText,
  FolderOpen,
  RefreshCw,
  Share2,
  ShieldAlert,
  UserCog,
  XCircle,
} from 'lucide-react';
import {AppLayout} from '../components/AppLayout';
import {useAuth} from '../context/AuthContext';
import {useToast} from '../context/ToastContext';
import {apiClient, extractApiError} from '../services/apiClient';
import {NotificationItem, PaginatedResponse} from '../types/api';
import {formatDateTime} from '../utils/format';

const CATEGORIES = ['ALL', 'SHARE', 'FILE', 'SECURITY', 'ADMIN'];

interface ActionDescriptor {
  label: string;
  to: string;
  icon: typeof FileText;
  refreshProfile?: boolean;
}

function resolveNotificationAction(
  notif: NotificationItem,
  isSuperAdmin: boolean,
  isAdmin: boolean,
): ActionDescriptor | null {
  const titleLower = notif.title.toLowerCase();
  const rType = (notif.resource_type || '').toLowerCase();
  const rId = notif.resource_id;

  if (rType === 'role_request') {
    if (isSuperAdmin && titleLower.startsWith('new role request')) {
      return {
        label: 'Review Request',
        to: rId ? `/admin?tab=requests&highlight=${encodeURIComponent(rId)}` : '/admin?tab=requests',
        icon: UserCog,
      };
    }
    return {
      label: 'View Role Status',
      to: '/profile',
      icon: UserCog,
      refreshProfile: true,
    };
  }

  if (rType === 'file') {
    if (titleLower.includes('revoked')) {
      return {label: 'View Shared Files', to: '/shared', icon: Share2};
    }
    return {
      label: titleLower.includes('downloaded') ? 'View File Activity' : 'Open File',
      to: rId ? `/files/${encodeURIComponent(rId)}` : '/shared',
      icon: FileText,
    };
  }

  if (rType === 'share') {
    return {
      label: titleLower.includes('expir') ? 'Manage Expiring Share' : 'Manage Shares',
      to: '/shared',
      icon: Share2,
    };
  }

  if (rType === 'folder') {
    return {label: 'Open Files', to: '/files', icon: FolderOpen};
  }

  if (rType === 'organization' || rType === 'team') {
    return {label: 'Open Organization', to: '/organizations', icon: Building2};
  }

  if (rType === 'security_alert' && isAdmin) {
    return {
      label: 'Inspect Alert',
      to: rId ? `/admin?tab=alerts&highlight=${encodeURIComponent(rId)}` : '/admin?tab=alerts',
      icon: ShieldAlert,
    };
  }

  if (rType === 'user') {
    return {
      label: 'Account Settings',
      to: '/profile',
      icon: UserCog,
      refreshProfile: true,
    };
  }

  return null;
}

export function NotificationsPage() {
  const {user, refreshUser} = useAuth();
  const {showToast} = useToast();
  const navigate = useNavigate();

  const isSuperAdmin = user?.role.name === 'Super Admin';
  const isAdmin = isSuperAdmin || user?.role.name === 'Organization Admin';

  const [items, setItems] = useState<NotificationItem[]>([]);
  const [roleReqStatus, setRoleReqStatus] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [category, setCategory] = useState('ALL');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [loading, setLoading] = useState(true);

  const loadRoleReqStatuses = useCallback(async () => {
    try {
      const endpoint = isSuperAdmin ? '/users/role-requests' : '/users/role-requests/me';
      const res = await apiClient.get<Array<{id: string; status: string}>>(endpoint);
      const map: Record<string, string> = {};
      for (const r of res.data) {
        map[r.id] = r.status;
      }
      setRoleReqStatus(map);
    } catch {
      // non-blocking
    }
  }, [isSuperAdmin]);

  const loadNotifications = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiClient.get<PaginatedResponse<NotificationItem>>('/notifications/', {
        params: {
          unread_only: unreadOnly,
          category: category === 'ALL' ? undefined : category,
          page,
          page_size: 20,
        },
      });
      setItems(res.data.items);
      setTotalPages(res.data.meta.total_pages);
      void loadRoleReqStatuses();
    } catch {
      showToast('Failed to load notifications.', 'error');
    } finally {
      setLoading(false);
    }
  }, [unreadOnly, category, page, showToast, loadRoleReqStatuses]);

  useEffect(() => {
    void loadNotifications();
  }, [loadNotifications]);

  const markRead = async (id: string) => {
    try {
      await apiClient.patch(`/notifications/${id}/read`);
      setItems((prev) => prev.map((n) => (n.id === id ? {...n, is_read: true} : n)));
    } catch {
      // ignore if already read
    }
  };

  const markAllRead = async () => {
    try {
      await apiClient.patch('/notifications/read-all');
      setItems((prev) => prev.map((n) => ({...n, is_read: true})));
      showToast('All notifications marked as read.', 'success');
    } catch {
      showToast('Could not update notifications.', 'error');
    }
  };

  const handleOpenNotification = async (notif: NotificationItem, action: ActionDescriptor) => {
    if (!notif.is_read) {
      await markRead(notif.id);
    }
    if (action.refreshProfile) {
      try {
        await refreshUser();
      } catch {
        // non-blocking
      }
    }
    navigate(action.to);
  };

  const handleInlineRoleReview = async (
    notif: NotificationItem,
    decision: 'APPROVED' | 'REJECTED',
  ) => {
    if (!notif.resource_id) return;
    setBusyId(notif.id);
    try {
      await apiClient.post(`/users/role-requests/${notif.resource_id}/review`, {decision});
      setRoleReqStatus((prev) => ({...prev, [notif.resource_id!]: decision}));
      if (!notif.is_read) {
        await markRead(notif.id);
      }
      showToast(
        decision === 'APPROVED'
          ? 'Role approved! The requester account has been updated and notified.'
          : 'Role request rejected and requester notified.',
        'success',
      );
    } catch (err) {
      showToast(extractApiError(err, 'Could not process role request.'), 'error');
      await loadRoleReqStatuses();
    } finally {
      setBusyId(null);
    }
  };

  const handleAckAlert = async (notif: NotificationItem) => {
    if (!notif.resource_id) return;
    setBusyId(notif.id);
    try {
      await apiClient.post(`/security/alerts/${notif.resource_id}/acknowledge`);
      if (!notif.is_read) {
        await markRead(notif.id);
      }
      showToast('Security alert acknowledged.', 'success');
    } catch (err) {
      showToast(extractApiError(err, 'Could not acknowledge alert.'), 'error');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <AppLayout title="Notifications" breadcrumb="Inbox">
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 bg-white border border-slate-200 rounded-md p-4">
          <div className="flex flex-wrap items-center gap-2">
            {CATEGORIES.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => {
                  setCategory(cat);
                  setPage(1);
                }}
                className={`px-3 py-1.5 text-xs font-medium rounded-md border transition-colors cursor-pointer ${
                  category === cat
                    ? 'bg-slate-900 text-white border-slate-900'
                    : 'bg-white text-slate-600 border-slate-200 hover:bg-slate-50'
                }`}
              >
                {cat === 'ALL' ? 'All Categories' : cat}
              </button>
            ))}
            <label className="ml-2 inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={unreadOnly}
                onChange={(e) => {
                  setUnreadOnly(e.target.checked);
                  setPage(1);
                }}
                className="rounded border-slate-300 text-slate-900 focus:ring-slate-900"
              />
              Unread only
            </label>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void markAllRead()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-50 cursor-pointer"
            >
              <CheckCheck className="h-3.5 w-3.5" />
              Mark all read
            </button>
            <button
              type="button"
              onClick={() => void loadNotifications()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-50 cursor-pointer"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-md divide-y divide-slate-100">
          {loading ? (
            <div className="p-8 text-center text-xs text-slate-500">Loading notifications…</div>
          ) : items.length === 0 ? (
            <div className="p-12 text-center space-y-2">
              <Bell className="h-7 w-7 text-slate-300 mx-auto" />
              <p className="text-sm font-medium text-slate-900">No notifications found</p>
              <p className="text-xs text-slate-500">
                File shares, role requests, permission updates, and security alerts appear here.
              </p>
            </div>
          ) : (
            items.map((notif) => {
              const action = resolveNotificationAction(notif, isSuperAdmin, isAdmin);
              const ActionIcon = action?.icon;
              const isRoleReqForAdmin =
                isSuperAdmin &&
                notif.resource_type === 'role_request' &&
                notif.resource_id &&
                notif.title.toLowerCase().startsWith('new role request');
              const currentReqStatus = notif.resource_id ? roleReqStatus[notif.resource_id] : undefined;
              const isSecurityAlertForAdmin =
                isAdmin && notif.resource_type === 'security_alert' && Boolean(notif.resource_id);
              const isBusy = busyId === notif.id;

              return (
                <div
                  key={notif.id}
                  onClick={() => {
                    if (action) void handleOpenNotification(notif, action);
                  }}
                  className={`p-4 sm:px-5 flex flex-col lg:flex-row lg:items-center justify-between gap-3 transition-colors ${
                    notif.is_read ? 'bg-white' : 'bg-blue-50/40'
                  } ${action ? 'hover:bg-slate-50 cursor-pointer' : ''}`}
                >
                  <div className="min-w-0 space-y-1 flex-1">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="font-mono font-semibold text-slate-600">
                        {notif.category}
                      </span>
                      <span className="text-slate-300">·</span>
                      <span className="text-slate-500 font-mono tabular-nums">
                        {formatDateTime(notif.created_at)}
                      </span>
                      {!notif.is_read && (
                        <span className="px-1.5 py-0.5 text-[10px] font-semibold bg-blue-100 text-blue-700 rounded-sm">
                          Unread
                        </span>
                      )}
                      {currentReqStatus && (
                        <span
                          className={`px-1.5 py-0.5 text-[10px] font-semibold rounded-sm ${
                            currentReqStatus === 'APPROVED'
                              ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                              : currentReqStatus === 'REJECTED'
                                ? 'bg-red-50 text-red-700 border border-red-200'
                                : 'bg-amber-50 text-amber-800 border border-amber-200'
                          }`}
                        >
                          {currentReqStatus}
                        </span>
                      )}
                    </div>
                    <p className="text-sm font-semibold text-slate-900">{notif.title}</p>
                    <p className="text-xs text-slate-600 leading-relaxed">{notif.message}</p>
                  </div>

                  <div
                    className="flex flex-wrap items-center gap-2 shrink-0"
                    onClick={(e) => e.stopPropagation()}
                  >
                    {isRoleReqForAdmin && currentReqStatus === 'PENDING' && (
                      <>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleInlineRoleReview(notif, 'APPROVED')}
                          className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium text-white bg-emerald-700 rounded-md hover:bg-emerald-800 disabled:opacity-60 cursor-pointer"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Approve
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleInlineRoleReview(notif, 'REJECTED')}
                          className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium text-red-700 bg-red-50 border border-red-200 rounded-md hover:bg-red-100 disabled:opacity-60 cursor-pointer"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Reject
                        </button>
                      </>
                    )}

                    {isSecurityAlertForAdmin && !notif.is_read && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleAckAlert(notif)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium text-amber-800 bg-amber-50 border border-amber-200 rounded-md hover:bg-amber-100 disabled:opacity-60 cursor-pointer"
                      >
                        Acknowledge
                      </button>
                    )}

                    {action && ActionIcon && (
                      <button
                        type="button"
                        onClick={() => void handleOpenNotification(notif, action)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 cursor-pointer"
                      >
                        <ActionIcon className="h-3.5 w-3.5" />
                        {action.label}
                        <ArrowRight className="h-3 w-3" />
                      </button>
                    )}

                    {!notif.is_read && (
                      <button
                        type="button"
                        onClick={() => void markRead(notif.id)}
                        className="px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-50 cursor-pointer"
                      >
                        Mark read
                      </button>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>

        {totalPages > 1 && (
          <div className="flex items-center justify-between text-xs text-slate-600">
            <span className="font-mono tabular-nums">
              Page {page} of {totalPages}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
                className="px-3 py-1.5 border border-slate-200 rounded-md bg-white disabled:opacity-50 cursor-pointer"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="px-3 py-1.5 border border-slate-200 rounded-md bg-white disabled:opacity-50 cursor-pointer"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </AppLayout>
  );
}
