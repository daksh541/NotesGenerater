import React, { useEffect, useState } from 'react';
import {
    BookOpen,
    CheckCircle2,
    ExternalLink,
    FileText,
    FolderOpen,
    Layers,
    Plus,
    Trash2,
    UploadCloud,
    X,
} from 'lucide-react';
import { lectraApi } from '../../services/lectraApi';
import {
    EnrichedEnrollment,
    MasterNoteContent,
    SectionId,
    SubjectModel,
    UploadedSourceItem,
    UserProfile,
} from '../../types/lectra';

interface MyCoursesViewProps {
    userProfile: UserProfile;
    subjects: SubjectModel[];
    masterNotes: MasterNoteContent[];
    onOpenStudioForSubject: (subjectId: string) => void;
    onOpenNote: (note: MasterNoteContent) => void;
    onOpenVaultForSubject: (subjectCode: string) => void;
    onNotify: (msg: string) => void;
}

export const MyCoursesView: React.FC<MyCoursesViewProps> = ({
    userProfile,
    subjects,
    masterNotes,
    onOpenStudioForSubject,
    onOpenNote,
    onOpenVaultForSubject,
    onNotify,
}) => {
    const [activeSubTab, setActiveSubTab] = useState<'courses' | 'uploads'>('courses');
    const [enrollments, setEnrollments] = useState<EnrichedEnrollment[]>([]);
    const [availableSubjects, setAvailableSubjects] = useState<SubjectModel[]>(subjects);
    const [selectedSubjectId, setSelectedSubjectId] = useState<string | null>(null);
    const [sources, setSources] = useState<UploadedSourceItem[]>([]);
    const [loading, setLoading] = useState(true);
    const [enrollSection, setEnrollSection] = useState<SectionId>(userProfile.section || 'A');
    const [uploadingFile, setUploadingFile] = useState(false);

    const loadData = async () => {
        setLoading(true);
        try {
            const [enrRes, srcRes] = await Promise.all([
                lectraApi.listEnrollments().catch(() => ({ enrollments: [], available_subjects: subjects })),
                lectraApi.listUploadedSources().catch(() => [] as UploadedSourceItem[]),
            ]);
            setEnrollments(enrRes.enrollments || []);
            if (enrRes.available_subjects?.length) setAvailableSubjects(enrRes.available_subjects);
            setSources(Array.isArray(srcRes) ? srcRes : []);
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        loadData();
    }, []);

    const enrolledIds = new Set(enrollments.map((e) => e.enrollment.subject_id));
    const selectedEnrollment = enrollments.find((e) => e.enrollment.subject_id === selectedSubjectId) || null;

    const handleEnroll = async (subject: SubjectModel) => {
        try {
            await lectraApi.enrollInSubject({
                subject_id: subject.id,
                course_id: userProfile.course_id,
                university_id: userProfile.university_id,
                semester: userProfile.semester,
                section: enrollSection,
            });
            onNotify(`Enrolled in ${subject.code} — ${subject.name} (Section ${enrollSection})`);
            await loadData();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Could not enroll in subject.');
        }
    };

    const handleDrop = async (subjectId: string) => {
        try {
            await lectraApi.dropEnrollment(subjectId);
            if (selectedSubjectId === subjectId) setSelectedSubjectId(null);
            onNotify('Dropped course enrollment.');
            await loadData();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Could not drop enrollment.');
        }
    };

    const handleDirectSourceUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        if (!file) return;
        setUploadingFile(true);
        try {
            await lectraApi.uploadToStorageBucket({
                file,
                workspace_id: `ws_${selectedSubjectId || userProfile.subject_id || 'general'}`,
                bucket: 'private-student-uploads',
                source_type: file.name.toLowerCase().endsWith('.pdf') ? 'reference_pdf' : 'whiteboard',
                visibility: 'private',
            });
            onNotify(`Uploaded '${file.name}' securely to your private storage bucket.`);
            await loadData();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Upload failed. Verify file format and size.');
        } finally {
            setUploadingFile(false);
            e.target.value = '';
        }
    };

    const handleOpenSignedSource = async (src: UploadedSourceItem) => {
        try {
            const bucket = (src.bucket_id || 'private-student-uploads') as any;
            const res = await lectraApi.createSignedUrl(bucket, src.storage_path || src.file_path || '', 900);
            window.open(res.signed_url, '_blank', 'noopener,noreferrer');
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Could not generate signed download link.');
        }
    };

    const handleDeleteSource = async (sourceId: string) => {
        try {
            await lectraApi.deleteUploadedSource(sourceId);
            onNotify('Deleted uploaded source file.');
            await loadData();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Could not delete source file.');
        }
    };

    return (
        <div className="space-y-6">
            {/* Header */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div>
                    <h1 className="text-2xl font-extrabold tracking-tight text-[#0D1C15] dark:text-white">
                        My Courses &amp; Upload Center
                    </h1>
                    <p className="text-sm text-[#0D1C15]/65 dark:text-slate-400">
                        Manage enrolled subjects, browse chapter notes, and organize your private uploaded source library.
                    </p>
                </div>
                <div className="inline-flex rounded-xl bg-white dark:bg-slate-900 border border-[#0D1C15]/10 dark:border-slate-700 p-1">
                    <button
                        type="button"
                        onClick={() => setActiveSubTab('courses')}
                        className={`px-4 py-2 rounded-lg text-xs font-bold transition-colors ${
                            activeSubTab === 'courses'
                                ? 'bg-[#0D1C15] text-white'
                                : 'text-[#0D1C15]/70 dark:text-slate-300'
                        }`}
                    >
                        Enrolled Courses ({enrollments.length})
                    </button>
                    <button
                        type="button"
                        onClick={() => setActiveSubTab('uploads')}
                        className={`px-4 py-2 rounded-lg text-xs font-bold transition-colors ${
                            activeSubTab === 'uploads'
                                ? 'bg-[#0D1C15] text-white'
                                : 'text-[#0D1C15]/70 dark:text-slate-300'
                        }`}
                    >
                        Upload Center ({sources.length})
                    </button>
                </div>
            </div>

            {activeSubTab === 'courses' ? (
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                    {/* Left: Enrolled Courses */}
                    <div className="lg:col-span-7 space-y-4">
                        <h2 className="text-sm font-bold uppercase tracking-wider text-[#0D9467]">Active Enrollments</h2>
                        {loading ? (
                            <div className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 p-8 text-center text-sm text-slate-500">
                                Loading enrollments...
                            </div>
                        ) : enrollments.length === 0 ? (
                            <div className="bg-white dark:bg-slate-900 rounded-2xl border border-dashed border-[#0D1C15]/20 p-8 text-center space-y-2">
                                <BookOpen className="w-8 h-8 text-[#0D9467] mx-auto" aria-hidden="true" />
                                <p className="text-sm font-bold text-[#0D1C15] dark:text-white">No courses enrolled yet</p>
                                <p className="text-xs text-[#0D1C15]/65 dark:text-slate-400">
                                    Enroll in subjects from the University Course Catalog on the right to organize your semester.
                                </p>
                            </div>
                        ) : (
                            <div className="space-y-3">
                                {enrollments.map((item) => {
                                    const subj = item.subject;
                                    const notesForSubj = masterNotes.filter(
                                        (n) => n.subject_id === item.enrollment.subject_id || (subj && n.subject_code === subj.code)
                                    );
                                    const isSelected = selectedSubjectId === item.enrollment.subject_id;
                                    return (
                                        <div
                                            key={item.enrollment.id}
                                            className={`bg-white dark:bg-slate-900 rounded-2xl border p-5 space-y-3 transition-all ${
                                                isSelected
                                                    ? 'border-[#0D9467] ring-2 ring-[#0D9467]/15'
                                                    : 'border-[#0D1C15]/10 dark:border-slate-800'
                                            }`}
                                        >
                                            <div className="flex items-start justify-between gap-3">
                                                <div>
                                                    <div className="flex items-center gap-2">
                                                        <span className="px-2.5 py-0.5 rounded-md bg-[#EDF2EC] text-[#0D9467] text-xs font-bold">
                                                            {subj?.code || item.enrollment.subject_id}
                                                        </span>
                                                        <span className="text-xs font-semibold text-[#0D1C15]/60 dark:text-slate-400">
                                                            Section {item.enrollment.section} · {item.enrollment.semester}
                                                        </span>
                                                    </div>
                                                    <h3 className="mt-1.5 text-base font-extrabold text-[#0D1C15] dark:text-white">
                                                        {subj?.name || item.enrollment.subject_id}
                                                    </h3>
                                                    {subj?.teacher && (
                                                        <p className="text-xs text-[#0D1C15]/65 dark:text-slate-400">Instructor: {subj.teacher}</p>
                                                    )}
                                                </div>
                                                <button
                                                    type="button"
                                                    onClick={() => handleDrop(item.enrollment.subject_id)}
                                                    className="p-2 rounded-lg text-slate-400 hover:text-red-600 hover:bg-red-50 transition-colors"
                                                    aria-label={`Drop ${subj?.name || item.enrollment.subject_id}`}
                                                >
                                                    <X className="w-4 h-4" />
                                                </button>
                                            </div>

                                            <div className="flex flex-wrap gap-2 pt-1">
                                                <button
                                                    type="button"
                                                    onClick={() => setSelectedSubjectId(isSelected ? null : item.enrollment.subject_id)}
                                                    className="px-3 py-1.5 rounded-lg bg-[#F7F5F0] dark:bg-slate-800 text-xs font-bold text-[#0D1C15] dark:text-white hover:bg-[#EDF2EC]"
                                                >
                                                    {isSelected ? 'Hide Chapters' : `View Chapters (${item.chapters.length}) & Notes (${notesForSubj.length})`}
                                                </button>
                                                <button
                                                    type="button"
                                                    onClick={() => onOpenStudioForSubject(item.enrollment.subject_id)}
                                                    className="px-3 py-1.5 rounded-lg bg-[#0D1C15] hover:bg-[#0D9467] text-white text-xs font-bold transition-colors"
                                                >
                                                    Upload &amp; Synthesize
                                                </button>
                                                {subj && (
                                                    <button
                                                        type="button"
                                                        onClick={() => onOpenVaultForSubject(subj.code)}
                                                        className="px-3 py-1.5 rounded-lg border border-[#0D1C15]/15 text-xs font-bold text-[#0D1C15] dark:text-slate-200 hover:bg-[#EDF2EC]"
                                                    >
                                                        Section Vault
                                                    </button>
                                                )}
                                            </div>

                                            {isSelected && (
                                                <div className="pt-3 border-t border-[#0D1C15]/10 space-y-3">
                                                    {item.chapters.length > 0 && (
                                                        <div>
                                                            <div className="text-[11px] font-bold uppercase text-[#0D9467] mb-1.5">Syllabus Chapters</div>
                                                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                                                                {item.chapters.map((ch) => (
                                                                    <div key={ch.id} className="px-3 py-2 rounded-lg bg-[#F7F5F0] dark:bg-slate-800 text-xs font-medium">
                                                                        Ch {ch.chapter_number}: {ch.chapter_name}
                                                                    </div>
                                                                ))}
                                                            </div>
                                                        </div>
                                                    )}
                                                    <div>
                                                        <div className="text-[11px] font-bold uppercase text-[#0D9467] mb-1.5">Course Master Notes</div>
                                                        {notesForSubj.length === 0 ? (
                                                            <p className="text-xs text-slate-500">No notes generated for this subject yet.</p>
                                                        ) : (
                                                            <div className="space-y-1.5">
                                                                {notesForSubj.map((n) => (
                                                                    <button
                                                                        key={n.id}
                                                                        type="button"
                                                                        onClick={() => onOpenNote(n)}
                                                                        className="w-full text-left px-3 py-2 rounded-lg bg-[#EDF2EC]/70 hover:bg-[#EDF2EC] flex items-center justify-between gap-2 text-xs font-semibold text-[#0D1C15]"
                                                                    >
                                                                        <span className="flex items-center gap-2 truncate">
                                                                            <FileText className="w-3.5 h-3.5 text-[#0D9467] shrink-0" />
                                                                            <span className="truncate">{n.title}</span>
                                                                        </span>
                                                                        <span className="text-[11px] text-[#0D9467] shrink-0">Open →</span>
                                                                    </button>
                                                                ))}
                                                            </div>
                                                        )}
                                                    </div>
                                                </div>
                                            )}
                                        </div>
                                    );
                                })}
                            </div>
                        )}
                    </div>

                    {/* Right: University Course Catalog */}
                    <div className="lg:col-span-5 space-y-4">
                        <div className="flex items-center justify-between">
                            <h2 className="text-sm font-bold uppercase tracking-wider text-[#0D9467]">Course Catalog</h2>
                            <div className="flex items-center gap-1.5">
                                <label htmlFor="enroll-section-select" className="text-xs font-semibold text-[#0D1C15]/70 dark:text-slate-300">
                                    Section:
                                </label>
                                <select
                                    id="enroll-section-select"
                                    value={enrollSection}
                                    onChange={(e) => setEnrollSection(e.target.value as SectionId)}
                                    className="px-2 py-1 rounded-lg border border-[#0D1C15]/15 bg-white dark:bg-slate-900 text-xs font-bold"
                                >
                                    {(['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'] as SectionId[]).map((s) => (
                                        <option key={s} value={s}>Section {s}</option>
                                    ))}
                                </select>
                            </div>
                        </div>

                        <div className="space-y-2.5">
                            {availableSubjects.map((s) => {
                                const isEnrolled = enrolledIds.has(s.id);
                                return (
                                    <div key={s.id} className="bg-white dark:bg-slate-900 rounded-xl border border-[#0D1C15]/10 dark:border-slate-800 p-4 flex items-center justify-between gap-3">
                                        <div className="min-w-0">
                                            <div className="text-xs font-bold text-[#0D9467]">{s.code}</div>
                                            <div className="text-sm font-bold text-[#0D1C15] dark:text-white truncate">{s.name}</div>
                                            <div className="text-xs text-[#0D1C15]/60 dark:text-slate-400 truncate">{s.teacher}</div>
                                        </div>
                                        {isEnrolled ? (
                                            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#EDF2EC] text-[#0D9467] text-xs font-bold shrink-0">
                                                <CheckCircle2 className="w-3.5 h-3.5" />
                                                Enrolled
                                            </span>
                                        ) : (
                                            <button
                                                type="button"
                                                onClick={() => handleEnroll(s)}
                                                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#0D1C15] hover:bg-[#0D9467] text-white text-xs font-bold shrink-0 transition-colors"
                                            >
                                                <Plus className="w-3.5 h-3.5" />
                                                Enroll
                                            </button>
                                        )}
                                    </div>
                                );
                            })}
                        </div>
                    </div>
                </div>
            ) : (
                /* Upload Center & Private Source Library */
                <div className="space-y-5">
                    <div className="bg-white dark:bg-slate-900 rounded-2xl border-2 border-dashed border-[#0D9467]/30 p-6 flex flex-col sm:flex-row items-center justify-between gap-4">
                        <div className="flex items-start gap-3">
                            <div className="w-11 h-11 rounded-xl bg-[#EDF2EC] text-[#0D9467] flex items-center justify-center shrink-0">
                                <UploadCloud className="w-5 h-5" />
                            </div>
                            <div>
                                <h2 className="text-base font-extrabold text-[#0D1C15] dark:text-white">
                                    Direct Private Storage Upload
                                </h2>
                                <p className="text-xs text-[#0D1C15]/65 dark:text-slate-400">
                                    Upload JPG, PNG, WEBP, PDF, or PPTX files directly to your private RLS-protected bucket (max 50 MB).
                                </p>
                            </div>
                        </div>
                        <label className="cursor-pointer inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#0D1C15] hover:bg-[#0D9467] text-white text-xs font-bold transition-colors shrink-0">
                            <UploadCloud className="w-4 h-4" />
                            {uploadingFile ? 'Uploading...' : 'Select File to Upload'}
                            <input
                                type="file"
                                accept=".jpg,.jpeg,.png,.webp,.pdf,.ppt,.pptx"
                                onChange={handleDirectSourceUpload}
                                disabled={uploadingFile}
                                className="sr-only"
                            />
                        </label>
                    </div>

                    {sources.length === 0 ? (
                        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 p-10 text-center space-y-2">
                            <FolderOpen className="w-8 h-8 text-[#0D9467] mx-auto" />
                            <p className="text-sm font-bold text-[#0D1C15] dark:text-white">No uploaded sources yet</p>
                            <p className="text-xs text-slate-500">Files uploaded here or in AI Notes Studio appear with signed download access.</p>
                        </div>
                    ) : (
                        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 overflow-hidden">
                            <table className="w-full text-left text-xs">
                                <thead className="bg-[#F7F5F0] dark:bg-slate-800 border-b border-[#0D1C15]/10 text-[#0D1C15]/70 dark:text-slate-300">
                                    <tr>
                                        <th scope="col" className="px-4 py-3 font-bold">File Name</th>
                                        <th scope="col" className="px-4 py-3 font-bold">Type</th>
                                        <th scope="col" className="px-4 py-3 font-bold">Visibility</th>
                                        <th scope="col" className="px-4 py-3 font-bold">Size</th>
                                        <th scope="col" className="px-4 py-3 font-bold text-right">Actions</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-[#0D1C15]/10 dark:divide-slate-800">
                                    {sources.map((src) => (
                                        <tr key={src.id} className="hover:bg-[#F7F5F0]/50 dark:hover:bg-slate-800/40">
                                            <td className="px-4 py-3 font-semibold text-[#0D1C15] dark:text-white">
                                                {src.file_name || src.original_filename}
                                            </td>
                                            <td className="px-4 py-3 capitalize">{src.source_type.replace('_', ' ')}</td>
                                            <td className="px-4 py-3">
                                                <span className="px-2 py-0.5 rounded bg-[#EDF2EC] text-[#0D9467] font-bold">
                                                    {src.visibility || 'private'}
                                                </span>
                                            </td>
                                            <td className="px-4 py-3">{Math.max(1, Math.round((src.file_size_bytes || 0) / 1024))} KB</td>
                                            <td className="px-4 py-3 text-right space-x-2">
                                                <button
                                                    type="button"
                                                    onClick={() => handleOpenSignedSource(src)}
                                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#EDF2EC] text-[#0D9467] font-bold hover:bg-[#0D9467] hover:text-white"
                                                >
                                                    <ExternalLink className="w-3 h-3" />
                                                    Signed Link
                                                </button>
                                                <button
                                                    type="button"
                                                    onClick={() => handleDeleteSource(src.id)}
                                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-red-600 hover:bg-red-50 font-bold"
                                                    aria-label={`Delete ${src.file_name || src.original_filename}`}
                                                >
                                                    <Trash2 className="w-3 h-3" />
                                                </button>
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
                </div>
            )}
        </div>
    );
};
