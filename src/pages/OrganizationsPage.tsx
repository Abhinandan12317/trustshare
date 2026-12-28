import React, {useCallback, useEffect, useState} from 'react';
import {Building2, Plus, Trash2, Users} from 'lucide-react';
import {AppLayout} from '../components/AppLayout';
import {useToast} from '../context/ToastContext';
import {apiClient, extractApiError} from '../services/apiClient';
import type {FileItem, PaginatedResponse, PermissionLevel} from '../types/api';
import {formatBytes, formatDateTime} from '../utils/format';

interface Organization {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  member_count: number;
  team_count: number;
  my_role: string;
  created_at: string;
}

interface OrgMember {
  id: string;
  user_id: string;
  full_name: string;
  email: string;
  org_role: string;
  joined_at: string;
}

interface Team {
  id: string;
  organization_id: string;
  name: string;
  description: string | null;
  member_count: number;
  shared_file_count: number;
}

interface TeamMember {
  id: string;
  user_id: string;
  full_name: string;
  email: string;
  team_role: string;
}

interface TeamFileShare {
  id: string;
  file_id: string;
  file_name: string;
  file_size: number;
  permission_level: string;
  created_at: string;
}

interface ActivityEvent {
  event_id?: string;
  action: string;
  actor_email?: string;
  outcome?: string;
  timestamp: string;
}

export function OrganizationsPage() {
  const {showToast} = useToast();
  const [orgs, setOrgs] = useState<Organization[]>([]);
  const [selectedOrg, setSelectedOrg] = useState<Organization | null>(null);
  const [members, setMembers] = useState<OrgMember[]>([]);
  const [teams, setTeams] = useState<Team[]>([]);
  const [selectedTeam, setSelectedTeam] = useState<Team | null>(null);
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([]);
  const [teamFiles, setTeamFiles] = useState<TeamFileShare[]>([]);
  const [activity, setActivity] = useState<ActivityEvent[]>([]);
  const [myFiles, setMyFiles] = useState<FileItem[]>([]);

  const [newOrgName, setNewOrgName] = useState('');
  const [newOrgDesc, setNewOrgDesc] = useState('');
  const [memberEmail, setMemberEmail] = useState('');
  const [memberRole, setMemberRole] = useState<'ADMIN' | 'MEMBER'>('MEMBER');
  const [newTeamName, setNewTeamName] = useState('');
  const [teamMemberEmail, setTeamMemberEmail] = useState('');
  const [shareFileId, setShareFileId] = useState('');
  const [sharePerm, setSharePerm] = useState<PermissionLevel>('VIEWER');

  const loadOrgs = useCallback(async () => {
    const res = await apiClient.get<Organization[]>('/organizations/');
    setOrgs(res.data);
    setSelectedOrg((prev) => prev ? res.data.find((o) => o.id === prev.id) || res.data[0] || null : res.data[0] || null);
  }, []);

  const loadOrgDetails = useCallback(async (orgId: string) => {
    const [memRes, teamRes, actRes] = await Promise.all([
      apiClient.get<OrgMember[]>(`/organizations/${orgId}/members`),
      apiClient.get<Team[]>(`/organizations/${orgId}/teams`),
      apiClient.get<{events: ActivityEvent[]}>(`/organizations/${orgId}/activity`),
    ]);
    setMembers(memRes.data);
    setTeams(teamRes.data);
    setActivity(actRes.data.events || []);
    setSelectedTeam((prev) =>
      prev ? teamRes.data.find((t) => t.id === prev.id) || teamRes.data[0] || null : teamRes.data[0] || null,
    );
  }, []);

  const loadTeamDetails = useCallback(async (orgId: string, teamId: string) => {
    const [tmRes, tfRes] = await Promise.all([
      apiClient.get<TeamMember[]>(`/organizations/${orgId}/teams/${teamId}/members`),
      apiClient.get<TeamFileShare[]>(`/organizations/${orgId}/teams/${teamId}/files`),
    ]);
    setTeamMembers(tmRes.data);
    setTeamFiles(tfRes.data);
  }, []);

  useEffect(() => {
    loadOrgs().catch(() => {});
    apiClient
      .get<PaginatedResponse<FileItem>>('/files/?page=1&page_size=50')
      .then((res) => setMyFiles(res.data.items.filter((f) => f.effective_permission === 'OWNER')))
      .catch(() => {});
  }, [loadOrgs]);

  useEffect(() => {
    if (selectedOrg) {
      loadOrgDetails(selectedOrg.id).catch(() => {});
    } else {
      setMembers([]);
      setTeams([]);
      setActivity([]);
    }
  }, [selectedOrg, loadOrgDetails]);

  useEffect(() => {
    if (selectedOrg && selectedTeam) {
      loadTeamDetails(selectedOrg.id, selectedTeam.id).catch(() => {});
    } else {
      setTeamMembers([]);
      setTeamFiles([]);
    }
  }, [selectedOrg, selectedTeam, loadTeamDetails]);

  const handleCreateOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newOrgName.trim()) return;
    try {
      const res = await apiClient.post<Organization>('/organizations/', {
        name: newOrgName.trim(),
        description: newOrgDesc.trim() || null,
      });
      setNewOrgName('');
      setNewOrgDesc('');
      showToast('Organization created.', 'success');
      await loadOrgs();
      setSelectedOrg(res.data);
    } catch (err) {
      showToast(extractApiError(err, 'Could not create organization.'), 'error');
    }
  };

  const handleAddOrgMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedOrg || !memberEmail.trim()) return;
    try {
      await apiClient.post(`/organizations/${selectedOrg.id}/members`, {
        email: memberEmail.trim(),
        org_role: memberRole,
      });
      setMemberEmail('');
      showToast('Member added to organization.', 'success');
      await loadOrgDetails(selectedOrg.id);
    } catch (err) {
      showToast(extractApiError(err, 'Could not add member.'), 'error');
    }
  };

  const handleCreateTeam = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedOrg || !newTeamName.trim()) return;
    try {
      await apiClient.post(`/organizations/${selectedOrg.id}/teams`, {name: newTeamName.trim()});
      setNewTeamName('');
      showToast('Team created.', 'success');
      await loadOrgDetails(selectedOrg.id);
    } catch (err) {
      showToast(extractApiError(err, 'Could not create team.'), 'error');
    }
  };

  const handleAddTeamMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedOrg || !selectedTeam || !teamMemberEmail.trim()) return;
    try {
      await apiClient.post(`/organizations/${selectedOrg.id}/teams/${selectedTeam.id}/members`, {
        email: teamMemberEmail.trim(),
      });
      setTeamMemberEmail('');
      showToast('Member added to team.', 'success');
      await loadTeamDetails(selectedOrg.id, selectedTeam.id);
    } catch (err) {
      showToast(extractApiError(err, 'Could not add team member.'), 'error');
    }
  };

  const handleShareFileWithTeam = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedOrg || !selectedTeam || !shareFileId) return;
    try {
      await apiClient.post(`/organizations/${selectedOrg.id}/teams/${selectedTeam.id}/files`, {
        file_id: shareFileId,
        permission_level: sharePerm,
      });
      setShareFileId('');
      showToast('File shared with team.', 'success');
      await loadTeamDetails(selectedOrg.id, selectedTeam.id);
    } catch (err) {
      showToast(extractApiError(err, 'Could not share file with team.'), 'error');
    }
  };

  const handleRevokeTeamFile = async (shareId: string) => {
    if (!selectedOrg || !selectedTeam) return;
    try {
      await apiClient.delete(`/organizations/${selectedOrg.id}/teams/${selectedTeam.id}/files/${shareId}`);
      showToast('Team file share revoked.', 'success');
      await loadTeamDetails(selectedOrg.id, selectedTeam.id);
    } catch (err) {
      showToast(extractApiError(err, 'Could not revoke share.'), 'error');
    }
  };

  return (
    <AppLayout title="Organizations & Teams" breadcrumb="Organizations">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="space-y-4">
          <section className="bg-white border border-slate-200 rounded-lg p-5">
            <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <Building2 className="h-4 w-4 text-slate-500" />
              Your Organizations
            </h2>
            <div className="mt-3 space-y-2">
              {orgs.length === 0 ? (
                <p className="text-xs text-slate-500">No organizations yet. Create one below.</p>
              ) : (
                orgs.map((o) => (
                  <button
                    key={o.id}
                    type="button"
                    onClick={() => setSelectedOrg(o)}
                    className={`w-full text-left p-3 rounded-md border text-xs cursor-pointer ${
                      selectedOrg?.id === o.id
                        ? 'bg-slate-900 text-white border-slate-900'
                        : 'bg-white text-slate-800 border-slate-200 hover:bg-slate-50'
                    }`}
                  >
                    <div className="font-semibold">{o.name}</div>
                    <div className={`mt-0.5 ${selectedOrg?.id === o.id ? 'text-slate-300' : 'text-slate-500'}`}>
                      {o.member_count} members · {o.team_count} teams · {o.my_role}
                    </div>
                  </button>
                ))
              )}
            </div>
          </section>

          <section className="bg-white border border-slate-200 rounded-lg p-5">
            <h3 className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
              <Plus className="h-3.5 w-3.5" /> Create Organization
            </h3>
            <form onSubmit={handleCreateOrg} className="mt-3 space-y-2.5">
              <input
                type="text"
                required
                value={newOrgName}
                onChange={(e) => setNewOrgName(e.target.value)}
                placeholder="Organization name"
                className="w-full px-3 py-2 text-xs border border-slate-200 rounded-md"
              />
              <input
                type="text"
                value={newOrgDesc}
                onChange={(e) => setNewOrgDesc(e.target.value)}
                placeholder="Short description (optional)"
                className="w-full px-3 py-2 text-xs border border-slate-200 rounded-md"
              />
              <button
                type="submit"
                className="w-full py-2 text-xs font-medium text-white bg-slate-900 rounded-md hover:bg-slate-800 cursor-pointer"
              >
                Create Organization
              </button>
            </form>
          </section>
        </div>

        <div className="lg:col-span-2 space-y-6">
          {!selectedOrg ? (
            <div className="bg-white border border-slate-200 rounded-lg p-10 text-center text-sm text-slate-500">
              Select or create an organization to manage members, teams, shared files, and activity reports.
            </div>
          ) : (
            <>
              <section className="bg-white border border-slate-200 rounded-lg p-5">
                <h2 className="text-sm font-semibold text-slate-900">{selectedOrg.name} — Members</h2>
                <form onSubmit={handleAddOrgMember} className="mt-3 flex flex-wrap gap-2">
                  <input
                    type="email"
                    required
                    value={memberEmail}
                    onChange={(e) => setMemberEmail(e.target.value)}
                    placeholder="user@company.com"
                    className="flex-1 min-w-[200px] px-3 py-1.5 text-xs border border-slate-200 rounded-md"
                  />
                  <select
                    value={memberRole}
                    onChange={(e) => setMemberRole(e.target.value as 'ADMIN' | 'MEMBER')}
                    className="px-2.5 py-1.5 text-xs border border-slate-200 rounded-md bg-white"
                  >
                    <option value="MEMBER">Member</option>
                    <option value="ADMIN">Admin</option>
                  </select>
                  <button
                    type="submit"
                    className="px-3 py-1.5 text-xs font-medium text-white bg-slate-900 rounded-md cursor-pointer"
                  >
                    Add Member
                  </button>
                </form>
                <div className="mt-3 divide-y divide-slate-100 text-xs">
                  {members.map((m) => (
                    <div key={m.id} className="py-2 flex items-center justify-between">
                      <div>
                        <span className="font-medium text-slate-900">{m.full_name}</span>
                        <span className="ml-2 text-slate-500 font-mono">{m.email}</span>
                      </div>
                      <span className="px-2 py-0.5 text-[11px] bg-slate-100 text-slate-700 rounded-sm">
                        {m.org_role}
                      </span>
                    </div>
                  ))}
                </div>
              </section>

              <section className="bg-white border border-slate-200 rounded-lg p-5">
                <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                  <Users className="h-4 w-4 text-slate-500" />
                  Teams &amp; Shared Files
                </h2>
                <form onSubmit={handleCreateTeam} className="mt-3 flex gap-2">
                  <input
                    type="text"
                    required
                    value={newTeamName}
                    onChange={(e) => setNewTeamName(e.target.value)}
                    placeholder="New team name (e.g., Security Engineering)"
                    className="flex-1 px-3 py-1.5 text-xs border border-slate-200 rounded-md"
                  />
                  <button
                    type="submit"
                    className="px-3 py-1.5 text-xs font-medium text-white bg-slate-900 rounded-md cursor-pointer"
                  >
                    Create Team
                  </button>
                </form>

                {teams.length > 0 && (
                  <div className="mt-4 flex flex-wrap gap-2">
                    {teams.map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => setSelectedTeam(t)}
                        className={`px-3 py-1.5 text-xs font-medium rounded-md border cursor-pointer ${
                          selectedTeam?.id === t.id
                            ? 'bg-blue-600 text-white border-blue-600'
                            : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
                        }`}
                      >
                        {t.name} ({t.member_count})
                      </button>
                    ))}
                  </div>
                )}

                {selectedTeam && (
                  <div className="mt-4 pt-4 border-t border-slate-100 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                    <div>
                      <h3 className="font-semibold text-slate-800 mb-2">Team Members</h3>
                      <form onSubmit={handleAddTeamMember} className="flex gap-1.5 mb-2">
                        <input
                          type="email"
                          required
                          value={teamMemberEmail}
                          onChange={(e) => setTeamMemberEmail(e.target.value)}
                          placeholder="member@company.com"
                          className="flex-1 px-2.5 py-1.5 border border-slate-200 rounded-md"
                        />
                        <button
                          type="submit"
                          className="px-2.5 py-1.5 bg-slate-900 text-white rounded-md cursor-pointer"
                        >
                          Add
                        </button>
                      </form>
                      <ul className="divide-y divide-slate-100">
                        {teamMembers.map((tm) => (
                          <li key={tm.id} className="py-1.5 flex justify-between">
                            <span className="truncate">{tm.email}</span>
                            <span className="text-slate-500">{tm.team_role}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    <div>
                      <h3 className="font-semibold text-slate-800 mb-2">Files Shared With Team</h3>
                      <form onSubmit={handleShareFileWithTeam} className="space-y-1.5 mb-2">
                        <select
                          required
                          value={shareFileId}
                          onChange={(e) => setShareFileId(e.target.value)}
                          className="w-full px-2.5 py-1.5 border border-slate-200 rounded-md bg-white"
                        >
                          <option value="">Select file to share...</option>
                          {myFiles.map((f) => (
                            <option key={f.id} value={f.id}>
                              {f.original_filename}
                            </option>
                          ))}
                        </select>
                        <div className="flex gap-1.5">
                          <select
                            value={sharePerm}
                            onChange={(e) => setSharePerm(e.target.value as PermissionLevel)}
                            className="flex-1 px-2.5 py-1.5 border border-slate-200 rounded-md bg-white"
                          >
                            <option value="VIEWER">Viewer</option>
                            <option value="DOWNLOADER">Downloader</option>
                            <option value="EDITOR">Editor</option>
                          </select>
                          <button
                            type="submit"
                            className="px-3 py-1.5 bg-slate-900 text-white rounded-md cursor-pointer"
                          >
                            Share
                          </button>
                        </div>
                      </form>
                      <ul className="divide-y divide-slate-100">
                        {teamFiles.map((tf) => (
                          <li key={tf.id} className="py-1.5 flex items-center justify-between gap-2">
                            <div className="min-w-0">
                              <div className="font-medium text-slate-800 truncate">{tf.file_name}</div>
                              <div className="text-[11px] text-slate-500">
                                {formatBytes(tf.file_size)} · {tf.permission_level}
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() => handleRevokeTeamFile(tf.id)}
                              className="p-1 text-slate-400 hover:text-red-600 cursor-pointer"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}
              </section>

              <section className="bg-white border border-slate-200 rounded-lg p-5">
                <h2 className="text-sm font-semibold text-slate-900">Organization Activity Report</h2>
                <div className="mt-3 divide-y divide-slate-100 text-xs max-h-72 overflow-y-auto">
                  {activity.length === 0 ? (
                    <p className="text-slate-500 py-3">No organization activity recorded yet.</p>
                  ) : (
                    activity.map((ev, idx) => (
                      <div key={ev.event_id || idx} className="py-2 flex items-center justify-between gap-4">
                        <div className="min-w-0">
                          <span className="font-mono font-semibold text-slate-800">{ev.action}</span>
                          {ev.actor_email && (
                            <span className="ml-2 text-slate-500">{ev.actor_email}</span>
                          )}
                        </div>
                        <span className="font-mono text-[11px] text-slate-400 shrink-0">
                          {formatDateTime(ev.timestamp)}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </section>
            </>
          )}
        </div>
      </div>
    </AppLayout>
  );
}
