import { desktopHost } from './desktop-host';
import { isLocalAuthEnabled } from './workspace-session';

// Central auth redirects for the workspace app.
//
// Login lives on openagents.org (not inline Firebase on the workspace origin),
// and logout must also end that central session — otherwise the login redirect
// immediately re-authenticates. These helpers keep every "sign in" / "sign out"
// entry point consistent. On localhost there's no central site, so we fall back
// to the app's own Firebase flow / a plain sign-out for local development.
// When NEXT_PUBLIC_LOCAL_AUTH=1 is active, all login/logout flows stay strictly
// local on `/login` with zero openagents.org redirects.

const CENTRAL = 'https://openagents.org';

// NEXT_PUBLIC_INLINE_LOGIN=1 (build-time) makes every host behave like
// localhost: sign in with the app's own Firebase popup instead of bouncing
// through openagents.org. Invitation acceptance explicitly uses central login
// so every account provider is available and its return URL is preserved.
const INLINE_LOGIN = process.env.NEXT_PUBLIC_INLINE_LOGIN === '1';

function isLocalhost(): boolean {
  if (INLINE_LOGIN || isLocalAuthEnabled()) return true;
  return typeof window !== 'undefined' && window.location.hostname === 'localhost';
}

function localLoginUrl(): string {
  const returnTo = window.location.pathname + window.location.search + window.location.hash;
  return `/login?returnTo=${encodeURIComponent(returnTo || '/')}`;
}

/** Validate a same-origin relative returnTo destination (rejects control chars, external hosts, /login loops). */
export function sanitizeLocalReturnTo(raw: string | null | undefined, origin?: string): string {
  if (!raw || /[\u0000-\u001f\u007f\\]/.test(raw)) return '/';
  if (!raw.startsWith('/') || raw.startsWith('//')) return '/';
  const baseOrigin = origin || (typeof window !== 'undefined' ? window.location.origin : 'http://localhost');
  try {
    const parsed = new URL(raw, baseOrigin);
    if (parsed.origin !== baseOrigin) return '/';
    if (parsed.pathname.startsWith('/login')) return '/';
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return '/';
  }
}

/**
 * Send the user to the central login view. After they authenticate, it hands the
 * session back to this workspace and returns to where they started.
 * @param fallbackSignIn used only on localhost (inline Firebase Google popup).
 */
export function goToCentralLogin(fallbackSignIn?: () => void, options?: { forceCentral?: boolean }): void {
  if (typeof window === 'undefined') return;
  const host = desktopHost();
  if (host) { host.signIn(); return; }
  if (isLocalAuthEnabled()) {
    window.location.href = localLoginUrl();
    return;
  }
  if (isLocalhost() && !options?.forceCentral) {
    fallbackSignIn?.();
    return;
  }
  const returnTo = encodeURIComponent(window.location.href);
  window.location.href = `${CENTRAL}/login?returnTo=${returnTo}`;
}

/**
 * Sign out on this origin, then end the central openagents.org session too and
 * land on the stable signed-out page (no auto re-login bounce).
 */
export async function goToCentralLogout(signOut: () => Promise<void>): Promise<void> {
  try {
    await signOut();
  } catch {
    /* already signed out */
  }
  if (typeof window === 'undefined' || isLocalAuthEnabled() || isLocalhost() || desktopHost()) return;
  window.location.href = `${CENTRAL}/logout`;
}

/** Login route for protected pages; popup login must begin with a user click. */
export function redirectToLogin(): void {
  if (typeof window === 'undefined') return;
  if (desktopHost()) { desktopHost()?.signIn(); return; }
  if (isLocalAuthEnabled() || isLocalhost() || window.location.hostname === 'workspace-preview.openagents.org') {
    window.location.replace(localLoginUrl());
  } else {
    goToCentralLogin();
  }
}
