import { FormEvent, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { FileAudio, Link2, Mic, MonitorUp, ShieldCheck } from "lucide-react";
import {
  ApiError,
  createSession,
  getConfig,
  health,
  listClassrooms,
  type Classroom,
  type SessionCreateInput,
  importDriveFile,
  inspectDrive,
  inspectYoutube,
  startAnalyze,
  uploadRecording,
} from "../api";
import { getMaterials } from "../learningApi";
import { classCapture } from "../lib/classCapture";
import { driveClientId, pickDriveFile, requestDriveAccessToken } from "../lib/googleDrive";
import { browserSupportsCapture } from "../lib/recordingMachine";

type InputMode = "room" | "live" | "url" | "local";
type UrlKind = "youtube" | "drive";
type ShareSurface = "browser" | "window" | "monitor";

const PLATFORMS = [
  { id: "google_meet", label: "Google Meet" },
  { id: "microsoft_teams", label: "Microsoft Teams" },
  { id: "zoom", label: "Zoom" },
  { id: "webex", label: "Cisco Webex" },
  { id: "other", label: "Other browser meeting" },
];

const LOCAL_ACCEPT = ".wav,.mp3,.m4a,.mp4,.m4v,.webm,.ogg,.flac,.mkv,.mov,audio/*,video/*";

export function StartClassPage() {
  const navigate = useNavigate();
  const [mode, setMode] = useState<InputMode>("room");
  const [teacherDeviceId, setTeacherDeviceId] = useState("");
  const [videoOffered, setVideoOffered] = useState(false);
  const [analyseVideo, setAnalyseVideo] = useState(false);
  const [headings, setHeadings] = useState<string[]>([]);
  const [urlKind, setUrlKind] = useState<UrlKind>("youtube");
  const [title, setTitle] = useState("");
  const [platform, setPlatform] = useState("google_meet");
  const [surface, setSurface] = useState<ShareSurface>("browser");
  const [deviceId, setDeviceId] = useState("");
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [sourceUrl, setSourceUrl] = useState("");
  const [localFile, setLocalFile] = useState<File | null>(null);
  const [backend, setBackend] = useState<"checking" | "ok" | "down">("checking");
  const [driveConfigured, setDriveConfigured] = useState(false);
  const [clientId, setClientId] = useState(driveClientId());
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [consent, setConsent] = useState(false);
  const [classroomId, setClassroomId] = useState("");
  const [classrooms, setClassrooms] = useState<Classroom[]>([]);
  const [subject, setSubject] = useState("");
  const [lessonTitle, setLessonTitle] = useState("");
  const [topic, setTopic] = useState("");
  const [objectives, setObjectives] = useState("");
  const [concepts, setConcepts] = useState("");
  const [syllabus, setSyllabus] = useState("");
  const support = browserSupportsCapture();
  const platformLabel = useMemo(
    () => PLATFORMS.find((item) => item.id === platform)?.label ?? "meeting",
    [platform],
  );

  useEffect(() => {
    health()
      .then(() => setBackend("ok"))
      .catch(() => setBackend("down"));
    getConfig()
      .then((config) => {
        setVideoOffered(Boolean(config.video_analysis));
        setDriveConfigured(config.google_drive_configured || Boolean(driveClientId()));
        if (config.google_client_id) setClientId(config.google_client_id);
      })
      .catch(() => undefined);
    listClassrooms()
      .then(setClassrooms)
      .catch(() => undefined);
  }, []);

  // Headings of the uploaded materials are good candidates for planned concepts.
  useEffect(() => {
    setHeadings([]);
    if (!classroomId) return;
    getMaterials(classroomId)
      .then((rows) => setHeadings([...new Set(rows.flatMap((row) => row.outline))].filter((text) => text.length <= 60).slice(0, 24)))
      .catch(() => undefined);
  }, [classroomId]);

  const lessonPayload = (): SessionCreateInput => ({
    consent_recording: consent,
    analyse_video: videoOffered && analyseVideo && mode !== "room",
    classroom_id: classroomId || null,
    subject: subject.trim() || null,
    lesson_title: lessonTitle.trim() || null,
    topic: topic.trim() || null,
    learning_objectives: objectives.split("\n").map((item) => item.trim()).filter(Boolean),
    key_concepts: concepts.split(",").map((item) => item.trim()).filter(Boolean),
    syllabus_text: syllabus.trim() || null,
  });

  const ensureConsent = () => {
    if (!consent) {
      setError("Confirm recording consent before starting a class session.");
      return false;
    }
    return true;
  };

  const ensureBackend = () => {
    if (backend !== "ok") {
      setError("InteractIQ backend is unavailable. Start the API before continuing.");
      return false;
    }
    return true;
  };

  const startLiveCapture = async (sessionTitle: string, sourceType: string, sourcePlatform: string, url?: string) => {
    if (!support.ok) {
      setError(support.reason ?? "This browser cannot capture a meeting.");
      return;
    }
    const session = await createSession(sessionTitle, {
      source_type: sourceType,
      source_platform: sourcePlatform,
      source_url: url ?? null,
      ...lessonPayload(),
    });
    await classCapture.startMonitoring(session.session_id, deviceId || undefined, {
      surface,
      label: platformLabel,
    });
    const snap = classCapture.snapshot();
    if (snap.lifecycle === "READY") {
      setError(snap.error ?? "Monitoring did not start.");
      return;
    }
    setDevices(await classCapture.listMicrophones());
    navigate(`/monitor/${session.session_id}`, { state: { title: session.title } });
  };

  const findMicrophones = async () => {
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((track) => track.stop());
      setDevices(await classCapture.listMicrophones());
    } catch {
      setError("The browser did not allow the microphone. Allow it in the address bar and try again.");
    }
  };

  const onRoomSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!ensureBackend() || !ensureConsent()) return;
    setBusy(true);
    try {
      const session = await createSession(title.trim() || "Untitled class", {
        source_type: "live_meeting",
        source_platform: "classroom_microphone",
        ...lessonPayload(),
      });
      await classCapture.startRoom(session.session_id, deviceId || undefined, teacherDeviceId || undefined);
      const snap = classCapture.snapshot();
      if (snap.lifecycle === "READY") {
        setError(snap.error ?? "Recording did not start.");
        return;
      }
      navigate(`/monitor/${session.session_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start recording.");
    } finally {
      setBusy(false);
    }
  };

  const onLiveSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!ensureBackend() || !ensureConsent()) return;
    setBusy(true);
    try {
      await startLiveCapture(title.trim() || "Untitled class", "live_meeting", platform);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start class monitoring.");
    } finally {
      setBusy(false);
    }
  };

  const onYoutubeSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!ensureBackend() || !ensureConsent()) return;
    setBusy(true);
    try {
      const inspected = await inspectYoutube(sourceUrl);
      if (!inspected.accessible) {
        setError(inspected.message);
        return;
      }
      setNotice(inspected.message);
      await startLiveCapture(
        title.trim() || inspected.title || "YouTube class",
        "youtube",
        "youtube",
        inspected.canonical_url,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not inspect that YouTube URL.");
    } finally {
      setBusy(false);
    }
  };

  const onDriveSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!ensureBackend() || !ensureConsent()) return;
    setBusy(true);
    try {
      const inspected = await inspectDrive(sourceUrl);
      if (!inspected.google_drive_configured && !clientId) {
        setError(inspected.message);
        return;
      }
      const token = await requestDriveAccessToken(clientId);
      const pickerReady = Boolean(import.meta.env.VITE_GOOGLE_API_KEY && import.meta.env.VITE_GOOGLE_APP_ID);
      let fileId = inspected.file_id;
      let pickedName = "";
      if (pickerReady) {
        const picked = await pickDriveFile({ clientId, accessToken: token, fileId: inspected.file_id });
        if (!picked) {
          setError("Google Drive file selection was cancelled.");
          return;
        }
        fileId = picked.fileId;
        pickedName = picked.name;
      }
      const session = await createSession(title.trim() || pickedName || "Google Drive class", {
        source_type: "google_drive",
        source_platform: "google_drive",
        source_url: inspected.canonical_url,
        ...lessonPayload(),
      });
      await importDriveFile(session.session_id, {
        file_id: fileId,
        access_token: token,
        url: inspected.canonical_url,
      });
      await startAnalyze(session.session_id);
      navigate(`/processing/${session.session_id}`, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError || err instanceof Error ? err.message : "Google Drive import failed.");
    } finally {
      setBusy(false);
    }
  };

  const onLocalSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!ensureBackend() || !ensureConsent()) return;
    if (!localFile) {
      setError("Choose a WAV, MP3, M4A, or other supported recording.");
      return;
    }
    setBusy(true);
    try {
      const session = await createSession(title.trim() || localFile.name, {
        source_type: "local_file",
        source_platform: "local_file",
        ...lessonPayload(),
      });
      await uploadRecording(session.session_id, localFile, localFile.name);
      await startAnalyze(session.session_id);
      navigate(`/processing/${session.session_id}`, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not upload that recording.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[1.35fr_0.65fr]">
      <section className="rounded-[28px] border border-line bg-white p-6 md:p-8">
        <p className="text-sm font-medium text-accent">Start class</p>
        <h1 className="mt-2 text-4xl font-semibold">Choose a class input</h1>
        <p className="mt-3 max-w-2xl leading-7 text-muted">
          Record a lesson in the room or online, or use a recording you already have. The plan for the lesson is optional. With it, the report also shows which
          planned concepts were heard.
        </p>

        <div className="mt-6 space-y-4">
          <LessonFields
            classrooms={classrooms}
            classroomId={classroomId}
            setClassroomId={setClassroomId}
            subject={subject}
            setSubject={setSubject}
            lessonTitle={lessonTitle}
            setLessonTitle={setLessonTitle}
            topic={topic}
            setTopic={setTopic}
            objectives={objectives}
            setObjectives={setObjectives}
            concepts={concepts}
            setConcepts={setConcepts}
            syllabus={syllabus}
            setSyllabus={setSyllabus}
            consent={consent}
            setConsent={setConsent}
            headings={headings}
          />
          {videoOffered && mode !== "room" ? (
            <label className="flex items-start gap-3 rounded-2xl bg-canvas p-4 text-sm leading-6">
              <input type="checkbox" checked={analyseVideo} onChange={(event) => setAnalyseVideo(event.target.checked)} className="mt-1" />
              <span>
                Also analyse the video. It counts people in view and possible hand raises, without recognising anyone. Tick this only if everyone
                recorded, or their parents, agreed to video analysis.
              </span>
            </label>
          ) : null}
        </div>

        <div className="mt-6 flex flex-wrap gap-2">
          {(
            [
              ["room", "In the Classroom"],
              ["live", "Live Meeting"],
              ["url", "Video URL"],
              ["local", "Local Recording"],
            ] as Array<[InputMode, string]>
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => {
                setMode(id);
                setError(null);
                setNotice(null);
              }}
              className={`rounded-full px-4 py-2 text-sm font-medium ${
                mode === id ? "bg-accent text-white" : "border border-line bg-white"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {mode === "room" ? (
          <form className="mt-8 space-y-5" onSubmit={(event) => void onRoomSubmit(event)}>
            <TitleField title={title} setTitle={setTitle} />
            <div className="grid gap-4 md:grid-cols-2">
              <DeviceField label="Classroom microphone" empty="Default microphone" devices={devices} value={deviceId} setValue={setDeviceId} />
              <DeviceField label="Teacher microphone (optional)" empty="None" devices={devices} value={teacherDeviceId} setValue={setTeacherDeviceId} />
            </div>
            <button type="button" className="rounded-full border border-line bg-white px-4 py-2 text-sm font-medium" onClick={() => void findMicrophones()}>
              Show the names of my microphones
            </button>
            <div className="rounded-2xl bg-canvas p-4 text-sm leading-6 text-muted">
              <p className="flex items-start gap-2 font-medium text-ink">
                <Mic size={18} className="mt-0.5 text-accent" aria-hidden />
                Put the microphone in the middle of the room, close to the students.
              </p>
              <p className="mt-3">
                Quiet or distant students are the most common thing InteractIQ misses. A second microphone worn by the teacher makes it much
                easier to tell the teacher from the students. Keep this device plugged in and this page open until the class ends.
              </p>
            </div>
            <StatusMessages error={error} notice={notice} />
            <button
              type="submit"
              disabled={busy || backend === "checking"}
              className="rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white disabled:opacity-60"
            >
              {busy ? "Asking for the microphone…" : "Start recording"}
            </button>
          </form>
        ) : null}

        {mode === "live" ? (
          <form className="mt-8 space-y-5" onSubmit={(event) => void onLiveSubmit(event)}>
            <TitleField title={title} setTitle={setTitle} />
            <label className="block">
              <span className="mb-2 block text-sm font-medium">Meeting platform</span>
              <select
                value={platform}
                onChange={(event) => setPlatform(event.target.value)}
                className="w-full rounded-2xl border border-line bg-white px-4 py-3"
              >
                {PLATFORMS.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="mb-2 block text-sm font-medium">Share mode</span>
              <select
                value={surface}
                onChange={(event) => setSurface(event.target.value as ShareSurface)}
                className="w-full rounded-2xl border border-line bg-white px-4 py-3"
              >
                <option value="browser">Browser tab</option>
                <option value="window">Application window</option>
                <option value="monitor">Entire screen</option>
              </select>
            </label>
            <MicField deviceId={deviceId} devices={devices} setDeviceId={setDeviceId} />
            <div className="rounded-2xl bg-canvas p-4 text-sm leading-6 text-muted">
              <p className="flex items-start gap-2 font-medium text-ink">
                <MonitorUp size={18} className="mt-0.5 text-accent" aria-hidden />
                Share the {platformLabel} tab, window, or screen. Turn on audio when the browser offers it.
              </p>
              <p className="mt-3 flex items-start gap-2">
                <Mic size={18} className="mt-0.5 text-accent" aria-hidden />
                Allow the teacher microphone. InteractIQ mixes both sources carefully so the teacher is not counted twice at full volume.
              </p>
              <p className="mt-3">
                Browser tab sharing is the most reliable way to capture remote meeting audio. Some desktop apps
                and browsers do not provide system audio. InteractIQ does not use undocumented meeting APIs.
              </p>
            </div>
            <StatusMessages error={error} notice={notice} />
            <button
              type="submit"
              disabled={busy || backend === "checking"}
              className="rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white disabled:opacity-60"
            >
              {busy ? "Requesting permissions…" : "Start universal capture"}
            </button>
          </form>
        ) : null}

        {mode === "url" ? (
          <div className="mt-8 space-y-5">
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => setUrlKind("youtube")}
                className={`rounded-full px-4 py-2 text-sm font-medium ${urlKind === "youtube" ? "bg-ink text-white" : "border border-line"}`}
              >
                Analyze YouTube Video
              </button>
              <button
                type="button"
                onClick={() => setUrlKind("drive")}
                className={`rounded-full px-4 py-2 text-sm font-medium ${urlKind === "drive" ? "bg-ink text-white" : "border border-line"}`}
              >
                Import from Google Drive
              </button>
            </div>
            {urlKind === "youtube" ? (
              <form className="space-y-5" onSubmit={(event) => void onYoutubeSubmit(event)}>
                <TitleField title={title} setTitle={setTitle} />
                <UrlField value={sourceUrl} setValue={setSourceUrl} placeholder="https://www.youtube.com/watch?v=..." />
                <MicField deviceId={deviceId} devices={devices} setDeviceId={setDeviceId} />
                <p className="rounded-2xl bg-canvas p-4 text-sm leading-6 text-muted">
                  InteractIQ checks that the video is publicly reachable, then asks you to share the YouTube
                  browser tab with audio. It does not download YouTube media, bypass restrictions, or open private videos.
                </p>
                <StatusMessages error={error} notice={notice} />
                <button
                  type="submit"
                  disabled={busy || backend === "checking"}
                  className="rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white disabled:opacity-60"
                >
                  {busy ? "Checking video…" : "Capture YouTube tab audio"}
                </button>
              </form>
            ) : (
              <form className="space-y-5" onSubmit={(event) => void onDriveSubmit(event)}>
                <TitleField title={title} setTitle={setTitle} />
                <UrlField value={sourceUrl} setValue={setSourceUrl} placeholder="https://drive.google.com/file/d/.../view" />
                <p className="rounded-2xl bg-canvas p-4 text-sm leading-6 text-muted">
                  Paste a Drive file URL. InteractIQ identifies the file, then asks you to authorize Google Drive.
                  A private file is never assumed to be publicly downloadable. InteractIQ never asks for a Google password.
                  {!driveConfigured ? " Drive import stays unavailable until a Google OAuth client ID is configured." : ""}
                </p>
                <StatusMessages error={error} notice={notice} />
                <button
                  type="submit"
                  disabled={busy || backend === "checking"}
                  className="rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white disabled:opacity-60"
                >
                  {busy ? "Authorizing Drive…" : "Authorize and import"}
                </button>
              </form>
            )}
          </div>
        ) : null}

        {mode === "local" ? (
          <form className="mt-8 space-y-5" onSubmit={(event) => void onLocalSubmit(event)}>
            <TitleField title={title} setTitle={setTitle} />
            <label className="block">
              <span className="mb-2 block text-sm font-medium">Recording file</span>
              <input
                type="file"
                accept={LOCAL_ACCEPT}
                onChange={(event) => setLocalFile(event.target.files?.[0] ?? null)}
                className="w-full rounded-2xl border border-line bg-white px-4 py-3"
              />
            </label>
            <p className="flex items-start gap-2 rounded-2xl bg-canvas p-4 text-sm leading-6 text-muted">
              <FileAudio size={18} className="mt-0.5 text-accent" aria-hidden />
              WAV, MP3, M4A, and other supported audio or video files are converted to mono 16 kHz WAV before analysis.
            </p>
            <StatusMessages error={error} notice={notice} />
            <button
              type="submit"
              disabled={busy || backend === "checking"}
              className="rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white disabled:opacity-60"
            >
              {busy ? "Uploading…" : "Upload and analyze"}
            </button>
          </form>
        ) : null}
      </section>

      <aside className="space-y-4">
        <div className="rounded-[28px] border border-line bg-white p-5">
          <div className="flex items-center gap-2 font-medium">
            <ShieldCheck size={18} className="text-accent" aria-hidden />
            Permission and privacy
          </div>
          <p className="mt-3 text-sm leading-6 text-muted">
            Recording starts only after you grant browser permissions. Video from Drive or local files is used
            to extract audio, then discarded. Recordings stay private to this backend. Delete a session to remove its files.
          </p>
        </div>
        <div className="rounded-[28px] border border-line bg-white p-5 text-sm">
          <div className="flex items-center gap-2 font-medium">
            <Link2 size={18} className="text-accent" aria-hidden />
            Backend
          </div>
          <p className="mt-2 text-muted">
            {backend === "checking" && "Checking…"}
            {backend === "ok" && "Ready for automatic analysis after the class ends."}
            {backend === "down" && "Not reachable."}
          </p>
        </div>
      </aside>
    </div>
  );
}

function LessonFields({
  classrooms,
  classroomId,
  setClassroomId,
  subject,
  setSubject,
  lessonTitle,
  setLessonTitle,
  topic,
  setTopic,
  objectives,
  setObjectives,
  concepts,
  setConcepts,
  syllabus,
  setSyllabus,
  consent,
  setConsent,
  headings,
}: {
  classrooms: Classroom[];
  classroomId: string;
  setClassroomId: (value: string) => void;
  subject: string;
  setSubject: (value: string) => void;
  lessonTitle: string;
  setLessonTitle: (value: string) => void;
  topic: string;
  setTopic: (value: string) => void;
  objectives: string;
  setObjectives: (value: string) => void;
  concepts: string;
  setConcepts: (value: string) => void;
  syllabus: string;
  setSyllabus: (value: string) => void;
  consent: boolean;
  setConsent: (value: boolean) => void;
  headings: string[];
}) {
  const chosen = new Set(concepts.split(",").map((item) => item.trim().toLowerCase()));
  const unused = headings.filter((text) => !chosen.has(text.toLowerCase()) && !text.includes(","));
  return (
    <div className="space-y-4 rounded-2xl bg-canvas p-4">
      <label className="block">
        <span className="mb-2 block text-sm font-medium">Classroom</span>
        <select
          value={classroomId}
          onChange={(event) => setClassroomId(event.target.value)}
          className="w-full rounded-2xl border border-line bg-white px-4 py-3"
        >
          <option value="">No classroom selected</option>
          {classrooms.map((row) => (
            <option key={row.classroom_id} value={row.classroom_id}>
              {row.name}
            </option>
          ))}
        </select>
      </label>
      <div className="grid gap-4 md:grid-cols-3">
        <label className="block">
          <span className="mb-2 block text-sm font-medium">Subject</span>
          <input value={subject} onChange={(event) => setSubject(event.target.value)} className="w-full rounded-2xl border border-line bg-white px-4 py-3" />
        </label>
        <label className="block">
          <span className="mb-2 block text-sm font-medium">Lesson title</span>
          <input value={lessonTitle} onChange={(event) => setLessonTitle(event.target.value)} className="w-full rounded-2xl border border-line bg-white px-4 py-3" />
        </label>
        <label className="block">
          <span className="mb-2 block text-sm font-medium">Topic</span>
          <input value={topic} onChange={(event) => setTopic(event.target.value)} className="w-full rounded-2xl border border-line bg-white px-4 py-3" />
        </label>
      </div>
      <label className="block">
        <span className="mb-2 block text-sm font-medium">Learning objectives, one per line</span>
        <textarea value={objectives} onChange={(event) => setObjectives(event.target.value)} className="min-h-20 w-full rounded-2xl border border-line bg-white px-4 py-3" />
      </label>
      <label className="block">
        <span className="mb-2 block text-sm font-medium">Important concepts, comma separated</span>
        <input value={concepts} onChange={(event) => setConcepts(event.target.value)} className="w-full rounded-2xl border border-line bg-white px-4 py-3" />
      </label>
      {unused.length ? (
        <div className="text-sm">
          <p className="text-muted">Headings from this classroom's materials. Add the ones planned for today:</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {unused.map((text) => (
              <button
                key={text}
                type="button"
                className="rounded-full border border-line bg-white px-3 py-1 text-xs"
                onClick={() => setConcepts([concepts.trim().replace(/,$/, ""), text].filter(Boolean).join(", "))}
              >
                + {text}
              </button>
            ))}
          </div>
        </div>
      ) : null}
      <label className="block">
        <span className="mb-2 block text-sm font-medium">Syllabus or reference notes</span>
        <textarea value={syllabus} onChange={(event) => setSyllabus(event.target.value)} className="min-h-20 w-full rounded-2xl border border-line bg-white px-4 py-3" />
      </label>
      <label className="flex items-start gap-3 text-sm leading-6">
        <input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} className="mt-1" />
        <span>
          I confirm that recording this class is authorized, participants have been informed, and the recording may contain student speech.
        </span>
      </label>
    </div>
  );
}

function TitleField({ title, setTitle }: { title: string; setTitle: (value: string) => void }) {
  return (
    <label className="block">
      <span className="mb-2 block text-sm font-medium">Class name</span>
      <input
        value={title}
        onChange={(event) => setTitle(event.target.value)}
        placeholder="Year 8 science discussion"
        className="w-full rounded-2xl border border-line bg-white px-4 py-3"
        maxLength={160}
      />
    </label>
  );
}

function UrlField({
  value,
  setValue,
  placeholder,
}: {
  value: string;
  setValue: (value: string) => void;
  placeholder: string;
}) {
  return (
    <label className="block">
      <span className="mb-2 block text-sm font-medium">Video URL</span>
      <input
        value={value}
        onChange={(event) => setValue(event.target.value)}
        placeholder={placeholder}
        className="w-full rounded-2xl border border-line bg-white px-4 py-3"
      />
    </label>
  );
}

function DeviceField({
  label,
  empty,
  devices,
  value,
  setValue,
}: {
  label: string;
  empty: string;
  devices: MediaDeviceInfo[];
  value: string;
  setValue: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="mb-2 block text-sm font-medium">{label}</span>
      <select value={value} onChange={(event) => setValue(event.target.value)} className="w-full rounded-2xl border border-line bg-white px-4 py-3">
        <option value="">{empty}</option>
        {devices
          .filter((device) => device.deviceId && device.deviceId !== "default")
          .map((device) => (
            <option key={device.deviceId} value={device.deviceId}>
              {device.label || "Microphone"}
            </option>
          ))}
      </select>
    </label>
  );
}

function MicField({
  deviceId,
  devices,
  setDeviceId,
}: {
  deviceId: string;
  devices: MediaDeviceInfo[];
  setDeviceId: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="mb-2 block text-sm font-medium">Teacher microphone</span>
      <select
        value={deviceId}
        onChange={(event) => setDeviceId(event.target.value)}
        className="w-full rounded-2xl border border-line bg-white px-4 py-3"
      >
        <option value="">Default microphone</option>
        {devices.map((device) => (
          <option key={device.deviceId} value={device.deviceId}>
            {device.label || "Microphone"}
          </option>
        ))}
      </select>
      <span className="mt-2 block text-sm text-muted">
        Microphone names appear after the browser grants microphone permission.
      </span>
    </label>
  );
}

function StatusMessages({ error, notice }: { error: string | null; notice: string | null }) {
  return (
    <>
      {notice ? <p className="rounded-2xl bg-accent-soft px-4 py-3 text-sm">{notice}</p> : null}
      {error ? (
        <p className="rounded-2xl bg-red-50 px-4 py-3 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
    </>
  );
}
