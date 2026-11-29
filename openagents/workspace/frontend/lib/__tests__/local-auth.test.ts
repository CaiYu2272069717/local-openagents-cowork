import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

function createMemoryStorage(): Storage {
  const store = new Map<string, string>();
  return {
    get length() {
      return store.size;
    },
    clear() {
      store.clear();
    },
    getItem(key: string) {
      return store.has(key) ? store.get(key)! : null;
    },
    key(index: number) {
      return Array.from(store.keys())[index] ?? null;
    },
    removeItem(key: string) {
      store.delete(key);
    },
    setItem(key: string, value: string) {
      store.set(key, String(value));
    },
  };
}

describe('local offline auth redirects & workspace session storage', () => {
  const originalEnv = { ...process.env };
  let localStorageMock: Storage;
  let sessionStorageMock: Storage;
  let locationState: {
    hostname: string;
    pathname: string;
    search: string;
    hash: string;
    href: string;
    replace: ReturnType<typeof vi.fn>;
  };

  beforeEach(() => {
    vi.resetModules();
    localStorageMock = createMemoryStorage();
    sessionStorageMock = createMemoryStorage();
    locationState = {
      hostname: 'localhost',
      pathname: '/invite/tok-123',
      search: '?foo=1',
      hash: '',
      href: 'http://localhost:3001/invite/tok-123?foo=1',
      replace: vi.fn(),
    };
    vi.stubGlobal('window', {
      location: locationState,
      localStorage: localStorageMock,
      sessionStorage: sessionStorageMock,
    });
    vi.stubGlobal('localStorage', localStorageMock);
    vi.stubGlobal('sessionStorage', sessionStorageMock);
  });

  afterEach(() => {
    process.env = { ...originalEnv };
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('redirects to local /login instead of openagents.org even when forceCentral=true under LOCAL_AUTH', async () => {
    process.env.NEXT_PUBLIC_LOCAL_AUTH = '1';
    const { goToCentralLogin, goToCentralLogout } = await import('@/lib/auth-redirects');

    goToCentralLogin(undefined, { forceCentral: true });
    expect(locationState.href).toBe(
      `/login?returnTo=${encodeURIComponent('/invite/tok-123?foo=1')}`,
    );
    expect(locationState.href).not.toContain('openagents.org');

    const signOut = vi.fn().mockResolvedValue(undefined);
    await goToCentralLogout(signOut);
    expect(signOut).toHaveBeenCalledTimes(1);
    expect(locationState.href).not.toContain('openagents.org');
  });

  it('supports default localStorage and optional sessionStorage tab isolation', async () => {
    process.env.NEXT_PUBLIC_LOCAL_AUTH = '1';
    process.env.NEXT_PUBLIC_TAB_ISOLATED_AUTH = '0';
    const modDefault = await import('@/lib/workspace-session');
    expect(modDefault.isLocalAuthEnabled()).toBe(true);

    const sample = {
      token: 'jwt-1',
      email: 'pmo@local.test',
      displayName: 'PMO',
      expiresAt: Math.floor(Date.now() / 1000) + 3600,
    };
    modDefault.saveWorkspaceSession(sample);
    expect(localStorageMock.getItem('oa_workspace_session')).toContain('pmo@local.test');
    expect(sessionStorageMock.getItem('oa_workspace_session')).toBeNull();
    expect(modDefault.loadWorkspaceSession()?.email).toBe('pmo@local.test');

    vi.resetModules();
    localStorageMock.clear();
    sessionStorageMock.clear();
    process.env.NEXT_PUBLIC_TAB_ISOLATED_AUTH = '1';
    const modTab = await import('@/lib/workspace-session');
    modTab.saveWorkspaceSession(sample);
    expect(sessionStorageMock.getItem('oa_workspace_session')).toContain('pmo@local.test');
    expect(localStorageMock.getItem('oa_workspace_session')).toBeNull();
    expect(modTab.loadWorkspaceSession()?.email).toBe('pmo@local.test');
  });

  it('calls POST /v1/auth/local-login and persists the returned session', async () => {
    process.env.NEXT_PUBLIC_API_URL = 'http://127.0.0.1:8000';
    process.env.NEXT_PUBLIC_LOCAL_AUTH = '1';
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        code: 0,
        data: {
          session_token: 'local-jwt-xyz',
          expires_at: new Date(Date.now() + 86400 * 1000).toISOString(),
          email: 'data@local.test',
          display_name: 'Data Lead',
        },
      }),
    });
    vi.stubGlobal('fetch', fetchMock);

    const { localLogin, loadWorkspaceSession } = await import('@/lib/workspace-session');
    const session = await localLogin('data@local.test', 'Data Lead');
    expect(fetchMock).toHaveBeenCalledWith(
      'http://127.0.0.1:8000/v1/auth/local-login',
      expect.objectContaining({ method: 'POST' }),
    );
    expect(session.token).toBe('local-jwt-xyz');
    expect(loadWorkspaceSession()?.email).toBe('data@local.test');
  });

  it('sanitizes returnTo via URL origin check and rejects control chars or external origins', async () => {
    const { sanitizeLocalReturnTo } = await import('@/lib/auth-redirects');
    const origin = 'http://localhost:3001';
    expect(sanitizeLocalReturnTo('/invite/abc?x=1', origin)).toBe('/invite/abc?x=1');
    expect(sanitizeLocalReturnTo('/\n//evil.com', origin)).toBe('/');
    expect(sanitizeLocalReturnTo('https://evil.com/phish', origin)).toBe('/');
    expect(sanitizeLocalReturnTo('//evil.com/phish', origin)).toBe('/');
    expect(sanitizeLocalReturnTo('/login?returnTo=/a', origin)).toBe('/');
  });

  it('does not overwrite or clear storage if session changed during an in-flight renewal', async () => {
    process.env.NEXT_PUBLIC_API_URL = 'http://127.0.0.1:8000';
    process.env.NEXT_PUBLIC_LOCAL_AUTH = '1';
    let resolveFetch!: (val: unknown) => void;
    const fetchMock = vi.fn().mockImplementation(
      () => new Promise((resolve) => { resolveFetch = resolve; }),
    );
    vi.stubGlobal('fetch', fetchMock);

    const { saveWorkspaceSession, clearWorkspaceSession, loadWorkspaceSession, renewWorkspaceSession } =
      await import('@/lib/workspace-session');

    const oldSession = {
      token: 'old-jwt',
      email: 'alice@local.test',
      displayName: 'Alice',
      expiresAt: Math.floor(Date.now() / 1000) + 3600,
    };
    saveWorkspaceSession(oldSession);

    const inflight = renewWorkspaceSession(oldSession);
    // User logs out while renewal is in flight
    clearWorkspaceSession();

    resolveFetch({
      ok: true,
      status: 200,
      json: async () => ({
        code: 0,
        data: {
          session_token: 'resurrected-jwt',
          expires_at: new Date(Date.now() + 86400 * 1000).toISOString(),
          email: 'alice@local.test',
          display_name: 'Alice',
        },
      }),
    });

    const result = await inflight;
    expect(result).toBeNull();
    expect(loadWorkspaceSession()).toBeNull();
  });
});
