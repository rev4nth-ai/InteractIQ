const DRIVE_FILE_SCOPE = "https://www.googleapis.com/auth/drive.file";

type TokenResponse = { access_token?: string; error?: string };

declare global {
  interface Window {
    google?: {
      accounts?: {
        oauth2?: {
          initTokenClient: (config: {
            client_id: string;
            scope: string;
            callback: (response: TokenResponse) => void;
          }) => { requestAccessToken: (opts?: { prompt?: string }) => void };
        };
      };
    };
    gapi?: {
      load: (name: string, callback: () => void) => void;
    };
  }
}

function loadScript(src: string): Promise<void> {
  const existing = document.querySelector(`script[src="${src}"]`);
  if (existing) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Could not load Google authorization."));
    document.head.appendChild(script);
  });
}

export function driveClientId(): string {
  return (import.meta.env.VITE_GOOGLE_CLIENT_ID || "").trim();
}

export async function requestDriveAccessToken(clientId: string): Promise<string> {
  if (!clientId) {
    throw new Error("Google Drive import is not configured. A Google OAuth client ID is required.");
  }
  await loadScript("https://accounts.google.com/gsi/client");
  const oauth2 = window.google?.accounts?.oauth2;
  if (!oauth2) {
    throw new Error("Google authorization could not start in this browser.");
  }
  return new Promise((resolve, reject) => {
    const client = oauth2.initTokenClient({
      client_id: clientId,
      scope: DRIVE_FILE_SCOPE,
      callback: (response) => {
        if (response.error || !response.access_token) {
          reject(new Error("Google Drive authorization was denied or expired."));
          return;
        }
        resolve(response.access_token);
      },
    });
    client.requestAccessToken({ prompt: "consent" });
  });
}

export async function pickDriveFile(options: {
  clientId: string;
  accessToken: string;
  fileId?: string;
}): Promise<{ fileId: string; name: string } | null> {
  const apiKey = (import.meta.env.VITE_GOOGLE_API_KEY || "").trim();
  const appId = (import.meta.env.VITE_GOOGLE_APP_ID || "").trim();
  if (!apiKey || !appId) return null;
  await loadScript("https://apis.google.com/js/api.js");
  if (!window.gapi) return null;
  await new Promise<void>((resolve) => window.gapi?.load("picker", () => resolve()));
  const pickerApi = (window as unknown as { google?: { picker?: Record<string, unknown> } }).google?.picker as
    | {
        ViewId: { DOCS: unknown };
        DocsView: new (viewId: unknown) => {
          setIncludeFolders: (value: boolean) => unknown;
          setMimeTypes: (value: string) => unknown;
          setFileIds?: (value: string) => unknown;
        };
        PickerBuilder: new () => {
          addView: (view: unknown) => void;
          setOAuthToken: (token: string) => void;
          setDeveloperKey: (key: string) => void;
          setAppId: (id: string) => void;
          setCallback: (cb: (data: { action: string; docs?: Array<{ id: string; name: string }> }) => void) => void;
          build: () => { setVisible: (value: boolean) => void };
        };
        Action: { PICKED: string; CANCEL: string };
      }
    | undefined;
  if (!pickerApi) return null;

  return new Promise((resolve) => {
    const view = new pickerApi.DocsView(pickerApi.ViewId.DOCS);
    view.setIncludeFolders(false);
    view.setMimeTypes("video/mp4,video/webm,video/quicktime,audio/mpeg,audio/mp4,audio/wav,audio/x-wav");
    if (options.fileId && view.setFileIds) view.setFileIds(options.fileId);
    const builder = new pickerApi.PickerBuilder();
    builder.addView(view);
    builder.setOAuthToken(options.accessToken);
    builder.setDeveloperKey(apiKey);
    builder.setAppId(appId);
    builder.setCallback((data: { action: string; docs?: Array<{ id: string; name: string }> }) => {
      if (data.action === pickerApi.Action.PICKED && data.docs?.[0]) {
        resolve({ fileId: data.docs[0].id, name: data.docs[0].name });
        return;
      }
      if (data.action === pickerApi.Action.CANCEL) resolve(null);
    });
    builder.build().setVisible(true);
  });
}
