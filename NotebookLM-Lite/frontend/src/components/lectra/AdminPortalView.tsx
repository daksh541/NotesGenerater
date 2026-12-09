import React, { useEffect, useState } from 'react';
import {
    Building2,
    CheckCircle2,
    Flag,
    History,
    Layers,
    ShieldAlert,
    ShieldCheck,
    Users,
} from 'lucide-react';
import { lectraApi } from '../../services/lectraApi';
import { AuditLogEntry, DepartmentModel, ModerationReport, UserProfile } from '../../types/lectra';

interface AdminPortalViewProps {
    userProfile: UserProfile;
    onNotify: (msg: string) => void;
}

const ADMIN_ALLOWED_ROLES = new Set([
    'platform_admin',
    'university_admin',
    'course_admin',
    'professor',
    'educator',
    'admin',
]);

export const AdminPortalView: React.FC<AdminPortalViewProps> = ({ userProfile, onNotify }) => {
    const [tab, setTab] = useState<'overview' | 'academics' | 'moderation' | 'users' | 'audit'>('overview');
    const [overview, setOverview] = useState<{ stats: Record<string, number>; plan_breakdown: Record<string, number>; role_breakdown: Record<string, number> } | null>(null);
    const [departments, setDepartments] = useState<DepartmentModel[]>([]);
    const [reports, setReports] = useState<ModerationReport[]>([]);
    const [users, setUsers] = useState<UserProfile[]>([]);
    const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
    const [error, setError] = useState<string | null>(null);

    // Creation forms
    const [univName, setUnivName] = useState('');
    const [univDomain, setUnivDomain] = useState('');
    const [deptName, setDeptName] = useState('');
    const [deptCode, setDeptCode] = useState('');

    const hasAccess = ADMIN_ALLOWED_ROLES.has(userProfile.role);

    const loadAdminData = async () => {
        if (!hasAccess) return;
        setError(null);
        try {
            const [ov, depts, mods] = await Promise.all([
                lectraApi.getAdminOverview(),
                lectraApi.adminListDepartments(),
                lectraApi.adminListModeration(),
            ]);
            setOverview(ov);
            setDepartments(depts.departments || []);
            setReports(mods.reports || []);
            if (['platform_admin', 'university_admin', 'course_admin', 'admin'].includes(userProfile.role)) {
                const [usrRes, audRes] = await Promise.all([
                    lectraApi.adminListUsers().catch(() => ({ users: [] })),
                    lectraApi.adminListAuditLogs().catch(() => ({ logs: [] })),
                ]);
                setUsers(usrRes.users || []);
                setAuditLogs(audRes.logs || []);
            }
        } catch (err: any) {
            setError(err?.response?.data?.detail || 'Unable to load administrative records.');
        }
    };

    useEffect(() => {
        loadAdminData();
    }, [userProfile.role]);

    if (!hasAccess) {
        return (
            <div className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 p-10 text-center space-y-3 max-w-xl mx-auto">
                <ShieldAlert className="w-10 h-10 text-amber-600 mx-auto" aria-hidden="true" />
                <h1 className="text-xl font-extrabold text-[#0D1C15] dark:text-white">Institutional Access Restricted</h1>
                <p className="text-sm text-[#0D1C15]/70 dark:text-slate-400">
                    Your current role is <span className="font-bold">{userProfile.role}</span>. Institutional Administration
                    requires a Professor, Course Admin, University Admin, or Platform Admin role.
                </p>
            </div>
        );
    }

    const handleCreateUniversity = async (e: React.FormEvent) => {
        e.preventDefault();
        try {
            await lectraApi.adminCreateUniversity({ name: univName, domain: univDomain || undefined });
            setUnivName('');
            setUnivDomain('');
            onNotify('University added to catalog.');
            loadAdminData();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Could not create university.');
        }
    };

    const handleCreateDepartment = async (e: React.FormEvent) => {
        e.preventDefault();
        try {
            await lectraApi.adminCreateDepartment({
                university_id: userProfile.university_id || 'univ_stanford',
                name: deptName,
                code: deptCode,
            });
            setDeptName('');
            setDeptCode('');
            onNotify('Department created.');
            loadAdminData();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Could not create department.');
        }
    };

    const handleResolveReport = async (reportId: string, status: 'resolved' | 'dismissed' | 'removed') => {
        try {
            await lectraApi.adminResolveModeration(reportId, status, `Moderated by ${userProfile.full_name}`);
            onNotify(`Report marked as ${status}.`);
            loadAdminData();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Could not update moderation report.');
        }
    };

    const handleRoleChange = async (userId: string, newRole: string) => {
        try {
            await lectraApi.adminUpdateUserRole(userId, newRole);
            onNotify(`Updated user role to ${newRole}.`);
            loadAdminData();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Could not update user role.');
        }
    };

    return (
        <div className="space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div>
                    <div className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#0D9467]">
                        <ShieldCheck className="w-4 h-4" />
                        Role: {userProfile.role.replace('_', ' ')}
                    </div>
                    <h1 className="text-2xl font-extrabold tracking-tight text-[#0D1C15] dark:text-white">
                        Institutional Administration Portal
                    </h1>
                </div>

                <div className="flex flex-wrap gap-1.5 bg-white dark:bg-slate-900 p-1 rounded-xl border border-[#0D1C15]/10">
                    {[
                        { id: 'overview' as const, label: 'Overview', icon: Layers },
                        { id: 'academics' as const, label: 'Universities & Depts', icon: Building2 },
                        { id: 'moderation' as const, label: `Moderation (${reports.filter((r) => r.status === 'open').length})`, icon: Flag },
                        { id: 'users' as const, label: 'Users & RBAC', icon: Users },
                        { id: 'audit' as const, label: 'Audit Logs', icon: History },
                    ].map((t) => {
                        const Icon = t.icon;
                        return (
                            <button
                                key={t.id}
                                type="button"
                                onClick={() => setTab(t.id)}
                                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-colors ${
                                    tab === t.id ? 'bg-[#0D1C15] text-white' : 'text-[#0D1C15]/70 dark:text-slate-300'
                                }`}
                            >
                                <Icon className="w-3.5 h-3.5" />
                                {t.label}
                            </button>
                        );
                    })}
                </div>
            </div>

            {error && (
                <div role="alert" className="p-4 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-red-700">
                    {error}
                </div>
            )}

            {tab === 'overview' && overview && (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                    {[
                        { label: 'Registered Users', val: overview.stats.total_users },
                        { label: 'Universities', val: overview.stats.universities_count },
                        { label: 'Departments', val: overview.stats.departments_count },
                        { label: 'Active Subjects', val: overview.stats.subjects_count },
                        { label: 'Faculty Dossiers', val: overview.stats.professors_count },
                        { label: 'Shared Vault Notes', val: overview.stats.shared_vault_notes },
                        { label: 'Open Reports', val: overview.stats.open_moderation_reports },
                        { label: 'Contact Inquiries', val: overview.stats.contact_inquiries },
                    ].map((card) => (
                        <div key={card.label} className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 p-5">
                            <div className="text-2xl font-extrabold text-[#0D1C15] dark:text-white">{card.val ?? 0}</div>
                            <div className="text-xs font-semibold text-[#0D1C15]/60 dark:text-slate-400 mt-1">{card.label}</div>
                        </div>
                    ))}
                </div>
            )}

            {tab === 'academics' && (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                    <form onSubmit={handleCreateUniversity} className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 p-6 space-y-4">
                        <h2 className="text-base font-extrabold text-[#0D1C15] dark:text-white">Add University</h2>
                        <input required value={univName} onChange={(e) => setUnivName(e.target.value)} placeholder="University Name (e.g. IIT Bombay)" className="w-full px-3.5 py-2.5 rounded-xl border border-[#0D1C15]/15 text-sm" />
                        <input value={univDomain} onChange={(e) => setUnivDomain(e.target.value)} placeholder="Academic Domain (e.g. iitb.ac.in)" className="w-full px-3.5 py-2.5 rounded-xl border border-[#0D1C15]/15 text-sm" />
                        <button type="submit" className="px-5 py-2.5 rounded-xl bg-[#0D1C15] hover:bg-[#0D9467] text-white text-xs font-bold">
                            Create University
                        </button>
                    </form>

                    <form onSubmit={handleCreateDepartment} className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 p-6 space-y-4">
                        <h2 className="text-base font-extrabold text-[#0D1C15] dark:text-white">Add Department</h2>
                        <input required value={deptName} onChange={(e) => setDeptName(e.target.value)} placeholder="Department Name (e.g. Electrical Engineering)" className="w-full px-3.5 py-2.5 rounded-xl border border-[#0D1C15]/15 text-sm" />
                        <input required value={deptCode} onChange={(e) => setDeptCode(e.target.value)} placeholder="Code (e.g. EE)" className="w-full px-3.5 py-2.5 rounded-xl border border-[#0D1C15]/15 text-sm" />
                        <button type="submit" className="px-5 py-2.5 rounded-xl bg-[#0D1C15] hover:bg-[#0D9467] text-white text-xs font-bold">
                            Create Department
                        </button>
                        {departments.length > 0 && (
                            <div className="pt-3 border-t border-[#0D1C15]/10 space-y-1.5">
                                <div className="text-xs font-bold text-[#0D9467]">Existing Departments</div>
                                {departments.map((d) => (
                                    <div key={d.id} className="text-xs flex justify-between py-1">
                                        <span className="font-semibold">{d.code} — {d.name}</span>
                                        <span className="text-slate-500">{d.head_name || ''}</span>
                                    </div>
                                ))}
                            </div>
                        )}
                    </form>
                </div>
            )}

            {tab === 'moderation' && (
                <div className="space-y-3">
                    {reports.length === 0 ? (
                        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 p-8 text-center">
                            <CheckCircle2 className="w-8 h-8 text-[#0D9467] mx-auto mb-2" />
                            <p className="text-sm font-bold">Moderation queue is clear.</p>
                        </div>
                    ) : (
                        reports.map((r) => (
                            <div key={r.id} className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                                <div className="space-y-1">
                                    <div className="flex items-center gap-2">
                                        <span className={`px-2 py-0.5 rounded text-[11px] font-bold uppercase ${r.status === 'open' ? 'bg-amber-100 text-amber-800' : 'bg-[#EDF2EC] text-[#0D9467]'}`}>
                                            {r.status}
                                        </span>
                                        <span className="text-sm font-extrabold">{r.target_title || r.vault_note_id}</span>
                                    </div>
                                    <p className="text-xs text-[#0D1C15]/75 dark:text-slate-300">Reason: {r.reason}</p>
                                    <p className="text-[11px] text-slate-500">Reported by {r.reporter_name} · {r.created_at}</p>
                                </div>
                                {r.status === 'open' && (
                                    <div className="flex gap-2 shrink-0">
                                        <button type="button" onClick={() => handleResolveReport(r.id, 'resolved')} className="px-3 py-1.5 rounded-lg bg-[#0D9467] text-white text-xs font-bold">Resolve</button>
                                        <button type="button" onClick={() => handleResolveReport(r.id, 'dismissed')} className="px-3 py-1.5 rounded-lg bg-[#F7F5F0] text-[#0D1C15] text-xs font-bold">Dismiss</button>
                                        <button type="button" onClick={() => handleResolveReport(r.id, 'removed')} className="px-3 py-1.5 rounded-lg bg-red-600 text-white text-xs font-bold">Remove Note</button>
                                    </div>
                                )}
                            </div>
                        ))
                    )}
                </div>
            )}

            {tab === 'users' && (
                <div className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 overflow-x-auto">
                    <table className="w-full text-left text-xs">
                        <thead className="bg-[#F7F5F0] dark:bg-slate-800 border-b border-[#0D1C15]/10">
                            <tr>
                                <th scope="col" className="px-4 py-3 font-bold">Name</th>
                                <th scope="col" className="px-4 py-3 font-bold">Email</th>
                                <th scope="col" className="px-4 py-3 font-bold">Section</th>
                                <th scope="col" className="px-4 py-3 font-bold">Role</th>
                            </tr>
                        </thead>
                        <tbody className="divide-y divide-[#0D1C15]/10">
                            {users.map((u) => (
                                <tr key={u.id}>
                                    <td className="px-4 py-3 font-semibold">{u.full_name}</td>
                                    <td className="px-4 py-3">{u.email}</td>
                                    <td className="px-4 py-3">Section {u.section}</td>
                                    <td className="px-4 py-3">
                                        <select
                                            aria-label={`Role for ${u.full_name}`}
                                            value={u.role}
                                            onChange={(e) => handleRoleChange(u.id, e.target.value)}
                                            className="px-2 py-1 rounded-lg border border-[#0D1C15]/15 bg-white dark:bg-slate-800 text-xs font-bold"
                                        >
                                            <option value="student">student</option>
                                            <option value="professor">professor</option>
                                            <option value="course_admin">course_admin</option>
                                            <option value="university_admin">university_admin</option>
                                            <option value="platform_admin">platform_admin</option>
                                        </select>
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}

            {tab === 'audit' && (
                <div className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 overflow-x-auto">
                    <table className="w-full text-left text-xs">
                        <thead className="bg-[#F7F5F0] dark:bg-slate-800 border-b border-[#0D1C15]/10">
                            <tr>
                                <th scope="col" className="px-4 py-3 font-bold">Time</th>
                                <th scope="col" className="px-4 py-3 font-bold">Actor</th>
                                <th scope="col" className="px-4 py-3 font-bold">Action</th>
                                <th scope="col" className="px-4 py-3 font-bold">Resource</th>
                            </tr>
                        </thead>
                        <tbody className="divide-y divide-[#0D1C15]/10">
                            {auditLogs.map((log) => (
                                <tr key={log.id}>
                                    <td className="px-4 py-3 text-slate-500">{log.created_at}</td>
                                    <td className="px-4 py-3 font-semibold">{log.actor_email || log.actor_id} ({log.actor_role})</td>
                                    <td className="px-4 py-3 font-mono text-[#0D9467]">{log.action}</td>
                                    <td className="px-4 py-3">{log.resource_type} {log.resource_id}</td>
                                </tr>
                            ))}
                            {auditLogs.length === 0 && (
                                <tr><td colSpan={4} className="px-4 py-6 text-center text-slate-500">No administrative audit events recorded yet.</td></tr>
                            )}
                        </tbody>
                    </table>
                </div>
            )}
        </div>
    );
};
