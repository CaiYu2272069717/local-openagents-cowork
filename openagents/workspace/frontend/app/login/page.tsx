'use client';
import { Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useOpenAgentsAuth } from '@/lib/openagents-auth-context';
import { useT } from '@/lib/i18n';
import { Button } from '@/components/ui/reui/button';
import { Input } from '@/components/ui/reui/input';
import {
  fetchLocalAccounts,
  isLocalAuthEnabled,
  localLogin,
  type LocalAccount,
} from '@/lib/workspace-session';
import { sanitizeLocalReturnTo } from '@/lib/auth-redirects';

const DEFAULT_DEMO_ACCOUNTS: LocalAccount[] = [
  { email: 'pmo@local.test', displayName: 'PMO 统筹负责人 (pmo_lead)' },
  { email: 'data@local.test', displayName: '数据治理负责人 (data_governance_lead)' },
  { email: 'finance@local.test', displayName: '财务采购风控 (finance_procurement_lead)' },
];

function Login() {
  const t = useT();
  const { user, idToken, loading, signIn, adoptWorkspaceSession } = useOpenAgentsAuth();
  const params = useSearchParams();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [email, setEmail] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [passcode, setPasscode] = useState('');
  const [existingAccounts, setExistingAccounts] = useState<LocalAccount[]>([]);
  const [passcodeRequired, setPasscodeRequired] = useState(false);

  const localMode = isLocalAuthEnabled();
  const target = params.get('returnTo') || '/';
  const returnTo = sanitizeLocalReturnTo(target);

  useEffect(() => {
    if (!loading && user && idToken) window.location.replace(returnTo);
  }, [loading, user, idToken, returnTo]);

  useEffect(() => {
    if (!localMode) return;
    let active = true;
    fetchLocalAccounts()
      .then((res) => {
        if (!active) return;
        setExistingAccounts(res.accounts);
        setPasscodeRequired(res.passcodeRequired);
      })
      .catch(() => {
        /* ignore offline/startup race */
      });
    return () => {
      active = false;
    };
  }, [localMode]);

  const handleLocalSubmit = async (targetEmail: string, targetName?: string) => {
    const trimmed = targetEmail.trim();
    if (!trimmed) {
      setError('请输入本地演示邮箱，例如 pmo@local.test');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const session = await localLogin(trimmed, targetName?.trim() || undefined, passcode || undefined);
      adoptWorkspaceSession(session);
      window.location.replace(returnTo);
    } catch (e) {
      setError(e instanceof Error ? e.message : t('workspaceGate.loadFailedTitle'));
    } finally {
      setBusy(false);
    }
  };

  if (localMode) {
    const quickList: LocalAccount[] = [...existingAccounts];
    for (const preset of DEFAULT_DEMO_ACCOUNTS) {
      if (!quickList.some((a) => a.email === preset.email)) {
        quickList.push(preset);
      }
    }

    return (
      <main className="flex min-h-screen flex-col items-center justify-center bg-background p-6">
        <div className="w-full max-w-md space-y-6 rounded-xl border border-border bg-card p-6 shadow-sm">
          <div className="space-y-1 text-center">
            <h1 className="text-xl font-semibold">OpenAgents 本地协作登录</h1>
            <p className="text-xs text-muted-foreground">
              离线多账号模式：可在不同浏览器或无痕窗口登录不同角色模拟多人协作
            </p>
          </div>

          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              void handleLocalSubmit(email, displayName);
            }}
          >
            <div className="space-y-1">
              <label htmlFor="local-email" className="text-xs font-medium text-foreground">
                账号邮箱
              </label>
              <Input
                id="local-email"
                type="email"
                required
                placeholder="pmo@local.test"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                disabled={busy}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="local-name" className="text-xs font-medium text-foreground">
                显示名称（可选）
              </label>
              <Input
                id="local-name"
                type="text"
                placeholder="PMO 负责人"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                disabled={busy}
              />
            </div>

            {passcodeRequired && (
              <div className="space-y-1">
                <label htmlFor="local-passcode" className="text-xs font-medium text-foreground">
                  访问口令
                </label>
                <Input
                  id="local-passcode"
                  type="password"
                  required
                  placeholder="请输入本地访问口令"
                  value={passcode}
                  onChange={(e) => setPasscode(e.target.value)}
                  disabled={busy}
                />
              </div>
            )}

            <Button type="submit" className="w-full" disabled={loading || busy}>
              {busy ? '登录中…' : '进入工作区'}
            </Button>
          </form>

          {error && (
            <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {error}
            </p>
          )}

          <div className="space-y-2 border-t border-border pt-4">
            <p className="text-xs font-medium text-muted-foreground">快捷切换 / 演示角色（一键登录）</p>
            <div className="flex flex-col gap-1.5">
              {quickList.slice(0, 6).map((acct) => (
                <button
                  key={acct.email}
                  type="button"
                  disabled={busy}
                  onClick={() => void handleLocalSubmit(acct.email, acct.displayName)}
                  className="flex items-center justify-between rounded-md border border-border px-3 py-2 text-left text-xs transition hover:bg-muted disabled:opacity-50"
                >
                  <span className="font-medium text-foreground">{acct.displayName}</span>
                  <span className="font-mono text-[11px] text-muted-foreground">{acct.email}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-5 bg-background p-8">
      <h1 className="text-xl font-semibold">{t('workspaceGate.signInTitle')}</h1>
      <p className="max-w-md text-center text-sm text-muted-foreground">{t('workspaceGate.signInBody')}</p>
      <Button
        disabled={loading || busy}
        onClick={async () => {
          setBusy(true);
          setError('');
          try {
            await signIn();
          } catch (e) {
            setError(e instanceof Error ? e.message : t('workspaceGate.loadFailedTitle'));
          } finally {
            setBusy(false);
          }
        }}
      >
        {t('workspaceGate.logIn')}
      </Button>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <Login />
    </Suspense>
  );
}
