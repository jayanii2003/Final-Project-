/**
 * API client for the Adaptive Exam Generator backend.
 *
 * Two things the previous implementation did that are deliberately gone:
 *
 *  1. **No fabricated sessions.** It caught a failed login and wrote a
 *     `demo_token_<timestamp>` cookie, which the route guards accepted because
 *     they only checked that *a* cookie existed — so any failed login logged you
 *     in. Authentication failures now surface as `ApiError`s.
 *  2. **No silent `null` on error.** `fetchAPI` returned `null` for every
 *     failure, so callers could not distinguish "empty result" from "server
 *     down" from "forbidden", and every page fell back to hardcoded demo data.
 *     Errors now throw with their status and server-provided detail.
 *
 * The session cookie is `httpOnly`, so it cannot be read from JavaScript. Every
 * request therefore sends `credentials: "include"` and lets the browser attach
 * it. The access token returned by `/login` is additionally held in memory (not
 * `localStorage`) as an `Authorization` fallback for browsers that block
 * third-party cookies in development.
 */

// Same-origin by default: Next forwards /api to the backend (see next.config.ts).
// A cross-origin default would bind the session cookie to the wrong host.
const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "/api";

/** Error carrying the HTTP status and the backend's `detail` message. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly payload: unknown;

  constructor(status: number, detail: string, payload?: unknown) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.payload = payload;
  }

  get isAuthError(): boolean {
    return this.status === 401;
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }
}

// ── In-memory token (never persisted) ────────────────────────────────────────

let accessToken: string | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

// ── Core request helper ──────────────────────────────────────────────────────

export interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  /** Abort the request after this many ms. Defaults to 15s. */
  timeoutMs?: number;
}

async function request<T>(
  endpoint: string,
  options: RequestOptions = {},
): Promise<T> {
  const { body, timeoutMs = 15_000, headers, ...rest } = options;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  const requestHeaders: Record<string, string> = {
    Accept: "application/json",
    ...(headers as Record<string, string> | undefined),
  };
  if (body !== undefined && !(body instanceof FormData)) {
    requestHeaders["Content-Type"] = "application/json";
  }
  if (accessToken) {
    requestHeaders.Authorization = `Bearer ${accessToken}`;
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${endpoint}`, {
      ...rest,
      headers: requestHeaders,
      credentials: "include",
      cache: "no-store",
      signal: controller.signal,
      body:
        body === undefined
          ? undefined
          : body instanceof FormData
            ? body
            : JSON.stringify(body),
    });
  } catch (error) {
    clearTimeout(timer);
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError(
        408,
        "The server took too long to respond. Please try again.",
      );
    }
    throw new ApiError(
      0,
      "Could not reach the server. Check that the backend is running.",
      error,
    );
  }
  clearTimeout(timer);

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const payload = isJson
    ? await response.json().catch(() => null)
    : await response.text();

  if (!response.ok) {
    const detail =
      (isJson && payload && typeof payload === "object" && "detail" in payload
        ? String((payload as { detail: unknown }).detail)
        : null) ||
      (typeof payload === "string" && payload.slice(0, 300)) ||
      `Request failed with status ${response.status}`;
    throw new ApiError(response.status, detail, payload);
  }

  return payload as T;
}

export const api = {
  get: <T>(endpoint: string, options?: RequestOptions) =>
    request<T>(endpoint, { ...options, method: "GET" }),
  post: <T>(endpoint: string, body?: unknown, options?: RequestOptions) =>
    request<T>(endpoint, { ...options, method: "POST", body }),
  put: <T>(endpoint: string, body?: unknown, options?: RequestOptions) =>
    request<T>(endpoint, { ...options, method: "PUT", body }),
  patch: <T>(endpoint: string, body?: unknown, options?: RequestOptions) =>
    request<T>(endpoint, { ...options, method: "PATCH", body }),
  delete: <T>(endpoint: string, options?: RequestOptions) =>
    request<T>(endpoint, { ...options, method: "DELETE" }),
};

// ── Shared types ─────────────────────────────────────────────────────────────

export type Role = "Student" | "Lecturer" | "Admin";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  status: "Approved" | "Pending" | "Rejected";
  department?: string | null;
  university_id?: string | null;
  created_at?: string;
  mfa_enabled: boolean;
  typing_enrolment_count: number;
  auth_provider: string;
}

export interface KeystrokeEvent {
  key: string;
  down_ms: number;
  up_ms: number;
  dwell_ms?: number;
  flight_ms?: number;
}

export interface LoginResult {
  mfaRequired: boolean;
  access_token?: string;
  token_type?: string;
  factors?: string[];
  user?: User;
  mfaToken?: string;
  mfaType?: string;
  expiresInSeconds?: number;
  provider?: string;
  message?: string;
  enrolment?: {
    enrolled: boolean;
    samplesCollected: number;
    samplesRequired: number;
    message: string;
  };
  biometric?: Record<string, unknown>;
}

export interface AdaptiveQuestion {
  id: string;
  text: string;
  type: string;
  topic: string | null;
  difficulty: "Beginner" | "Intermediate" | "Advanced" | string;
  marks: number;
  options: string[];
  sequenceIndex: number;
}

export interface AdaptiveProgress {
  answered: number;
  minQuestions: number;
  maxQuestions: number;
  percent: number;
}

export interface AdaptiveDecision {
  action: "easier" | "same" | "harder";
  actionSource: string;
  theta: number;
  thetaStandardError: number;
  effectiveTheta: number;
  targetDifficulty: number;
  successProbability: number;
  information: number;
  stateKey: string;
  actionDistribution: Record<string, number>;
  latencyMs: number;
  explanation: string;
  exhausted: boolean;
}

export interface StartExamResponse {
  sessionId: string;
  attemptId: string;
  resumed: boolean;
  exam: {
    id: string;
    name: string;
    moduleCode: string;
    moduleName: string;
    duration: string;
    totalMarks: number;
    passingMarks: number;
    isAdaptive: boolean;
  };
  question: AdaptiveQuestion;
  progress: AdaptiveProgress;
  theta: number;
  adaptive?: AdaptiveDecision;
  latencyMs: number;
}

export interface AnswerResponse {
  sessionId: string;
  feedback: {
    isCorrect: boolean;
    marksAwarded: number;
    maxMarks: number;
    correctAnswer: string | null;
    explanation: string | null;
    message: string;
    needsReview: boolean;
    gradingStrategy: string;
  };
  behaviour: {
    confidence: number;
    confidenceBand: string;
    hesitation: number;
    stress: number;
    wpm: number;
    sampleQuality: string;
  };
  ability: {
    theta: number;
    thetaStandardError: number;
    predictedSuccess: number;
    delta: number;
  };
  reward: { value: number; components: Record<string, number> };
  adaptive: AdaptiveDecision | null;
  progress: AdaptiveProgress;
  nextQuestion: AdaptiveQuestion | null;
  isComplete: boolean;
  stopReason: string | null;
  latencyMs: number;
  latencyBudgetMs: number;
  withinBudget: boolean;
}

export interface SkillGap {
  topic: string;
  moduleCode: string | null;
  mastery: number;
  accuracy: number;
  confidence: number;
  severity: "critical" | "moderate" | "minor";
  gapType: "knowledge" | "fluency" | "confidence";
  questionsSeen: number;
  questionsCorrect: number;
  evidenceStrength: number;
  rationale: string;
}

export interface ExamReport {
  attemptId: string;
  sessionId: string;
  examId: string;
  examName: string;
  moduleName: string;
  moduleCode: string;
  score: number;
  grade: string;
  isPassed: boolean;
  totalMarksEarned: number;
  totalMarksPossible: number;
  questionsAnswered: number;
  correctCount: number;
  incorrectCount: number;
  timeTakenSeconds: number;
  submittedAt: string;
  typingMetrics: {
    wpm: number;
    confidenceScore: number;
    confidenceBand: string;
    backspaceCount: number;
    avgDwellMs: number;
    avgFlightMs: number;
    rhythmConsistency: number;
    hesitationIndex: number;
    stressIndex: number;
    correctionRate: number;
  };
  ability: { theta: number; thetaStandardError: number; percentile: number };
  responses: Array<{
    questionId: string;
    questionText: string;
    topic: string;
    difficulty: string;
    marks: number;
    isCorrect: boolean;
    marksAwarded: number;
    studentAnswer: string | null;
    correctAnswer: string | null;
    explanation: string | null;
    timeTakenSeconds: number;
    confidence: number | null;
    sequenceIndex: number;
    thetaAfter: number | null;
  }>;
  skillGaps?: SkillGap[];
  skillGapIds?: string[];
  skillGapSummary?: Record<string, unknown>;
  reinforcementLearning?: {
    episodeReward: number;
    steps: number;
    epsilon: number;
    algorithm: string;
    ppo: Record<string, number>;
  };
  latencyMs: number;
}

export interface MicroLesson {
  id: string;
  topic: string;
  moduleCode: string | null;
  skillGapId: string | null;
  title: string;
  summary: string;
  content: string;
  keyPoints: string[];
  workedExample: string;
  commonMistakes: string[];
  citations: Array<{
    chunkId: string;
    title: string | null;
    topic: string | null;
    sourceType: string;
    excerpt: string;
    score: number;
  }>;
  generator: string;
  grounded: boolean;
  retrievalScore: number;
  generationMs: number;
  difficulty: string;
  estimatedMinutes: number;
  viewed: boolean;
  viewedAt: string | null;
  helpfulRating: number | null;
  createdAt: string;
  practiceQuestions?: Array<{
    id: string;
    text: string;
    type: string;
    options: string[];
    difficulty: string;
    attempted: boolean;
    answeredCorrectly: boolean | null;
  }>;
}

// ── Authentication ───────────────────────────────────────────────────────────

export async function login(payload: {
  email: string;
  password: string;
  role?: Role;
  keystrokes?: KeystrokeEvent[];
  typing_pattern?: string | null;
}): Promise<LoginResult> {
  const result = await api.post<LoginResult>("/auth/login", payload);
  if (result.access_token) setAccessToken(result.access_token);
  return result;
}

export async function completeTypingMfa(payload: {
  mfa_token: string;
  keystrokes?: KeystrokeEvent[];
  typing_pattern?: string | null;
}): Promise<LoginResult> {
  const result = await api.post<LoginResult>("/auth/mfa/typing", payload);
  if (result.access_token) setAccessToken(result.access_token);
  return result;
}

/**
 * Contribute one enrolment sample to the caller's typing profile.
 *
 * Enrolment deliberately uses the same verification phrase that sign-in will
 * later ask for. Timing statistics gathered while typing an email address and a
 * password do not compare cleanly against a much longer sentence, so enrolling
 * on the credentials and verifying on the phrase left genuine users scoring far
 * below the acceptance threshold and locked out of their own accounts.
 */
export async function enrolTypingSample(payload: {
  keystrokes?: KeystrokeEvent[];
  typing_pattern?: string | null;
}): Promise<{
  enrolled: boolean;
  samplesCollected: number;
  samplesRequired: number;
  message: string;
}> {
  return api.post("/auth/biometric/enrol", payload);
}

export async function loginWithFirebase(payload: {
  id_token: string;
  role?: Role;
  full_name?: string;
  department?: string;
  university_id?: string;
}): Promise<LoginResult> {
  const result = await api.post<LoginResult>("/auth/firebase", payload);
  if (result.access_token) setAccessToken(result.access_token);
  return result;
}

export function firebaseStatus() {
  return api.get<{
    configured: boolean;
    healthy: boolean;
    projectId: string | null;
    detail: string;
  }>("/auth/firebase/status");
}

export function register(payload: {
  email: string;
  full_name: string;
  password: string;
  role: Role;
  department?: string;
  university_id?: string;
}) {
  return api.post<{
    message: string;
    requiresApproval: boolean;
    user: User;
  }>("/auth/register", payload);
}

export function getCurrentUser() {
  return api.get<User>("/auth/me");
}

export async function logout(): Promise<void> {
  try {
    await api.post("/auth/logout");
  } finally {
    setAccessToken(null);
  }
}

export function enrolBiometric(payload: {
  keystrokes?: KeystrokeEvent[];
  typing_pattern?: string | null;
}) {
  return api.post<{
    accepted: boolean;
    samplesCollected: number;
    samplesRequired: number;
    enrolled: boolean;
    provider: string;
    message: string;
  }>("/auth/biometric/enrol", payload);
}

export function biometricStatus() {
  return api.get<{
    enrolled: boolean;
    samplesCollected: number;
    samplesRequired: number;
    lastMatchScore: number | null;
    lastVerifiedAt: string | null;
    provider: { typingDnaConfigured: boolean; activeProvider: string };
  }>("/auth/biometric/status");
}

export function resetBiometric() {
  return api.delete<{ message: string }>("/auth/biometric");
}

// ── Adaptive exam ────────────────────────────────────────────────────────────

export function startAdaptiveExam(examId: string, resume = true) {
  return api.post<StartExamResponse>(`/adaptive/${examId}/start`, { resume });
}

export function submitAdaptiveAnswer(
  sessionId: string,
  payload: {
    question_id: string;
    student_answer: string | null;
    time_taken_seconds: number;
    first_keystroke_delay_ms: number;
    revision_count: number;
    keystrokes: KeystrokeEvent[];
    typing_pattern?: string | null;
  },
) {
  return api.post<AnswerResponse>(
    `/adaptive/session/${sessionId}/answer`,
    payload,
  );
}

export function finishAdaptiveExam(sessionId: string) {
  return api.post<ExamReport>(`/adaptive/session/${sessionId}/finish`);
}

export function getSessionState(sessionId: string) {
  return api.get<{
    sessionId: string;
    status: string;
    theta: number;
    questionsAnswered: number;
    progress: AdaptiveProgress;
    question: AdaptiveQuestion | null;
  }>(`/adaptive/session/${sessionId}/state`);
}

export function getPolicyStats() {
  return api.get<{
    algorithm: string;
    actions: string[];
    policies: Array<{
      scope: string;
      algorithm: string;
      episodes: number;
      updates: number;
      epsilon: number;
      meanReward: number;
      statesVisited: number;
      updatedAt: string;
    }>;
    transitions: number;
    latency: {
      meanMs: number | null;
      maxMs: number | null;
      budgetMs: number;
      breaches: number;
    };
  }>("/adaptive/policy/stats");
}

// ── Micro-lessons ────────────────────────────────────────────────────────────

export function getLessonForGap(gapId: string, regenerate = false) {
  return api.get<{ cached: boolean; lesson: MicroLesson }>(
    `/micro-lesson/gap/${gapId}${regenerate ? "?regenerate=true" : ""}`,
  );
}

export function getStudentLessons(studentId: string) {
  return api.get<{
    studentId: string;
    lessons: MicroLesson[];
    pendingGaps: Array<{
      id: string;
      topic: string;
      moduleCode: string | null;
      severity: string;
      gapType: string;
      mastery: number;
      accuracy: number;
      confidence: number;
      detectedAt: string;
      hasLesson: boolean;
    }>;
    counts: { total: number; unread: number; openGaps: number };
    generator: Record<string, unknown>;
  }>(`/micro-lesson/student/${studentId}`);
}

export function getLesson(lessonId: string) {
  return api.get<MicroLesson>(`/micro-lesson/lesson/${lessonId}`);
}

export function markLessonViewed(lessonId: string) {
  return api.post<{ id: string; viewed: boolean }>(
    `/micro-lesson/lesson/${lessonId}/viewed`,
  );
}

export function rateLesson(lessonId: string, rating: number) {
  return api.post<{ id: string; helpfulRating: number }>(
    `/micro-lesson/lesson/${lessonId}/rate`,
    { rating },
  );
}

export function answerPractice(questionId: string, answer: string) {
  return api.post<{
    questionId: string;
    isCorrect: boolean;
    correctAnswer: string | null;
    explanation: string | null;
    feedback: string;
    gapClosed: boolean;
  }>(`/micro-lesson/practice/${questionId}/answer`, { answer });
}

export function getLessonForTopic(topic: string, moduleCode?: string) {
  const query = moduleCode ? `?module_code=${encodeURIComponent(moduleCode)}` : "";
  return api.get<{ cached: boolean; lesson: MicroLesson }>(
    `/micro-lesson/topic/${encodeURIComponent(topic)}${query}`,
  );
}

// ── Analytics ────────────────────────────────────────────────────────────────

export function getStudentAnalytics(studentId: string) {
  return api.get<Record<string, any>>(`/analytics/student/${studentId}`);
}

export function getLecturerOverview() {
  return api.get<Record<string, any>>("/analytics/lecturer/overview");
}

export function getModuleAnalytics(moduleCode: string) {
  return api.get<Record<string, any>>(`/analytics/lecturer/module/${moduleCode}`);
}

export function getLecturerStudents(moduleCode?: string) {
  const query = moduleCode ? `?module_code=${encodeURIComponent(moduleCode)}` : "";
  return api.get<Array<Record<string, any>>>(`/analytics/lecturer/students${query}`);
}

export function getAdminOverview() {
  return api.get<Record<string, any>>("/analytics/admin/overview");
}

export function getAuditLog(params: { limit?: number; offset?: number } = {}) {
  const query = new URLSearchParams();
  if (params.limit) query.set("limit", String(params.limit));
  if (params.offset) query.set("offset", String(params.offset));
  const suffix = query.toString() ? `?${query}` : "";
  return api.get<Record<string, any>>(`/analytics/admin/audit${suffix}`);
}

// ── Curriculum ───────────────────────────────────────────────────────────────

export function getModules() {
  return api.get<Array<Record<string, any>>>("/modules/");
}

export function getModule(moduleId: string) {
  return api.get<Record<string, any>>(`/modules/${moduleId}`);
}

export function createModule(data: Record<string, unknown>) {
  return api.post<{ message: string; module_id: string }>("/modules/", data);
}

export function updateModule(moduleId: string, data: Record<string, unknown>) {
  return api.put<{ message: string }>(`/modules/${moduleId}`, data);
}

export function deleteModule(moduleId: string) {
  return api.delete<{ message: string }>(`/modules/${moduleId}`);
}

export function addMaterial(moduleId: string, data: Record<string, unknown>) {
  return api.post<{
    message: string;
    materialId: string;
    corpusChunks: number;
    hint: string | null;
  }>(`/modules/${moduleId}/materials`, data);
}

export function getQuestions(params: {
  moduleCode?: string;
  topic?: string;
  difficulty?: string;
  search?: string;
  limit?: number;
  offset?: number;
} = {}) {
  const query = new URLSearchParams();
  if (params.moduleCode) query.set("module_code", params.moduleCode);
  if (params.topic) query.set("topic", params.topic);
  if (params.difficulty) query.set("difficulty", params.difficulty);
  if (params.search) query.set("search", params.search);
  if (params.limit) query.set("limit", String(params.limit));
  if (params.offset) query.set("offset", String(params.offset));
  const suffix = query.toString() ? `?${query}` : "";
  return api.get<{
    total: number;
    includesAnswers: boolean;
    questions: Array<Record<string, any>>;
  }>(`/questions/${suffix}`);
}

export function getTopics(moduleCode?: string) {
  const query = moduleCode ? `?module_code=${encodeURIComponent(moduleCode)}` : "";
  return api.get<Array<{ topic: string; moduleCode: string; questionCount: number }>>(
    `/questions/topics${query}`,
  );
}

export function createQuestion(data: Record<string, unknown>) {
  return api.post<{
    message: string;
    question_id: string;
    corpusChunks: number;
  }>("/questions/", data);
}

export function updateQuestion(id: string, data: Record<string, unknown>) {
  return api.put<{ message: string }>(`/questions/${id}`, data);
}

export function deleteQuestion(id: string) {
  return api.delete<{ message: string }>(`/questions/${id}`);
}

export function getExams(moduleCode?: string) {
  const query = moduleCode ? `?module_code=${encodeURIComponent(moduleCode)}` : "";
  return api.get<Array<Record<string, any>>>(`/exams/${query}`);
}

export function createExam(data: Record<string, unknown>) {
  return api.post<{
    message: string;
    exam_id: string;
    studentsAssigned: number;
    questionsAvailable: number;
  }>("/exams/", data);
}

export function updateExam(examId: string, data: Record<string, unknown>) {
  return api.patch<{ message: string }>(`/exams/${examId}`, data);
}

export function deleteExam(examId: string) {
  return api.delete<{ message: string; archived: boolean }>(`/exams/${examId}`);
}

// ── Exam history ─────────────────────────────────────────────────────────────

/** Every recorded attempt across the cohort, for lecturer reporting. */
export function getAllAttempts() {
  return api.get<Array<Record<string, any>>>("/exam-session/attempts/all");
}

/** Upload a file. Goes through the same origin so the session cookie travels. */
export function uploadFile(form: FormData) {
  return api.post<Record<string, any>>("/uploads/file", form);
}

export function getStudentAttempts(studentId: string) {
  return api.get<Array<Record<string, any>>>(`/exam-session/attempts/${studentId}`);
}

export function getAttemptDetail(attemptId: string) {
  return api.get<Record<string, any>>(`/exam-session/attempt/${attemptId}`);
}

export function getTranscript(studentId: string) {
  return api.get<Record<string, any>>(`/reports/student/${studentId}/transcript`);
}

/** Absolute URL for a CSV export, for use as an anchor `href`. */
export function reportUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

// ── Corpus (staff) ───────────────────────────────────────────────────────────

export function getCorpusStats() {
  return api.get<Record<string, any>>("/corpus/stats");
}

export function ingestCorpus(payload: { module_code?: string; rebuild?: boolean } = {}) {
  return api.post<Record<string, any>>("/corpus/ingest", payload);
}

export function searchCorpus(payload: {
  query: string;
  module_code?: string;
  topic?: string;
  top_k?: number;
}) {
  return api.post<Record<string, any>>("/corpus/search", payload);
}

export function addCorpusNote(payload: {
  content: string;
  topic?: string;
  module_code?: string;
  title?: string;
}) {
  return api.post<{ chunksCreated: number }>("/corpus/note", payload);
}

export function setMaterialText(
  materialId: string,
  payload: { content_text: string; topic?: string },
) {
  return api.post<Record<string, any>>(
    `/corpus/material/${materialId}/text`,
    payload,
  );
}

// ── Administration ───────────────────────────────────────────────────────────

export function getAdminStats() {
  return api.get<Record<string, any>>("/admin/stats");
}

export function getPendingApprovals() {
  return api.get<Array<Record<string, any>>>("/admin/approvals");
}

export function approveUser(userId: string) {
  return api.post<{ message: string }>(`/admin/approvals/${userId}/approve`);
}

export function rejectUser(userId: string) {
  return api.post<{ message: string }>(`/admin/approvals/${userId}/reject`);
}

export function getUsers(params: { role?: string; status?: string; search?: string } = {}) {
  const query = new URLSearchParams();
  if (params.role) query.set("role", params.role);
  if (params.status) query.set("status", params.status);
  if (params.search) query.set("search", params.search);
  const suffix = query.toString() ? `?${query}` : "";
  return api.get<{ total: number; users: Array<Record<string, any>> }>(
    `/admin/users${suffix}`,
  );
}

export function changeUserRole(userId: string, role: Role) {
  return api.patch<Record<string, any>>(`/admin/users/${userId}/role`, { role });
}

export function changeUserStatus(
  userId: string,
  status: "Approved" | "Pending" | "Rejected",
  reason?: string,
) {
  return api.patch<Record<string, any>>(`/admin/users/${userId}/status`, {
    status,
    reason,
  });
}

export function resetUserPassword(userId: string) {
  return api.post<{ temporaryPassword: string; message: string }>(
    `/admin/users/${userId}/reset-password`,
  );
}

export function deleteUser(userId: string) {
  return api.delete<{ message: string }>(`/admin/users/${userId}`);
}

export function purgeBiometrics(dryRun = true) {
  return api.get<Record<string, any>>(
    `/admin/system/purge-biometrics?dry_run=${dryRun}`,
  );
}

// ── Health ───────────────────────────────────────────────────────────────────

export function getHealth() {
  const root = API_BASE_URL.replace(/\/api\/?$/, "");
  return fetch(`${root}/health`, { cache: "no-store" }).then((r) => r.json());
}
