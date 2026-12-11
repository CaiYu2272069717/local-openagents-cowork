'use client';
import { useOnboardingSurface, useDismissOnboarding, useWelcomeSurface, useWelcomeNavigation } from './onboarding-surface';

import {
  Bot, FileText, GitBranch, Inbox, Layers, MessageSquare, Network, ShieldAlert, Sparkles,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { UnreadBadge } from '@/components/ui/unread-badge';
import {
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
} from '@/components/ui/sidebar';
import { useWorkspace } from '@/lib/workspace-context';
import { isRecentAgent } from '@/lib/helpers';
import { useT } from '@/lib/i18n';
import { useLayout, type ViewMode } from './layout-context';

interface NavItem {
  mode: ViewMode;
  label: string;
  icon: React.ReactNode;
  count?: number;
  /** Render the count as a red attention badge (something needs the user). */
  urgent?: boolean;
  /** Attention dot beside the label (unread threads, mentions, DMs). */
  unread?: boolean;
}

/** `onNavigate` lets the mobile drawer close itself once a view is picked. */
export function NavMain({ onNavigate }: { onNavigate?: () => void }) {
  const { viewMode, openView, setThreadFilter } = useLayout();
  const onboarding = useOnboardingSurface();
  const welcome = useWelcomeSurface();
  const welcomeNavigation = useWelcomeNavigation();
  const dismissOnboarding = useDismissOnboarding();
  const { workspace, agents, unreadNotificationCount, unreadThreadsTotal } = useWorkspace();
  const t = useT();

  const hasAgents = agents.filter((a) => isRecentAgent(a) && !a.builtin).length > 0;
  const items: NavItem[] = [
    {
      mode: 'threads',
      label: t('views.threads'),
      icon: <MessageSquare />,
      count: unreadThreadsTotal,
    },
    {
      mode: 'collab',
      label: t('views.collab'),
      icon: <Network />,
    },
    { mode: 'rq-tasks', label: '任务依赖', icon: <GitBranch /> },
    { mode: 'rq-coord', label: '协调事项', icon: <ShieldAlert /> },
    { mode: 'rq-versions', label: '版本与交接', icon: <Layers /> },
    ...(hasAgents
      ? ([
          { mode: 'files', label: t('views.files'), icon: <FileText /> },
          {
            mode: 'inbox',
            label: t('views.inbox'),
            icon: <Inbox />,
            count: unreadNotificationCount > 0 ? unreadNotificationCount : undefined,
          },
          // v1.1 M2: team specialists directory
          { mode: 'agents', label: t('collab.viewAgents'), icon: <Bot /> },
        ] as NavItem[])
      : []),
  ];

  return (
    <SidebarGroup>
      <SidebarGroupLabel>{t('nav.collaboration')}</SidebarGroupLabel>
      <SidebarGroupContent>
        <SidebarMenu className="gap-0.25">
          {welcomeNavigation.available && <SidebarMenuItem>
            <SidebarMenuButton isActive={welcome} aria-current={welcome ? 'page' : undefined} onClick={() => {
              if (welcomeNavigation.open) welcomeNavigation.open(); else openView('connect');
              onNavigate?.();
            }}>
              <Sparkles /><span>{t('nav.welcome')}</span>
            </SidebarMenuButton>
          </SidebarMenuItem>}
          {items.filter((item) => item.mode !== 'agents' || workspace?.settings?.services_enabled === true).map((item) => (
            <SidebarMenuItem key={item.mode}>
              <SidebarMenuButton
                tooltip={item.label}
                isActive={!onboarding && viewMode === item.mode}
                onClick={() => {
                  if (item.mode === 'threads') { if (onboarding) dismissOnboarding?.(); setThreadFilter('all'); }
                  openView(item.mode);
                  onNavigate?.();
                }}
              >
                {item.icon}
                <span>{item.label}</span>

              </SidebarMenuButton>
              {item.count !== undefined && item.count > 0 && (
                <SidebarMenuBadge className="group-data-[collapsible=icon]:hidden">
                  {item.urgent || item.mode === 'inbox' || item.mode === 'threads' ? (
                    <UnreadBadge count={item.count} />
                  ) : (
                    <Badge variant="secondary" className="h-4 min-w-4 justify-center px-1 tabular-nums">
                      {item.count > 99 ? '99+' : item.count}
                    </Badge>
                  )}
                </SidebarMenuBadge>
              )}
            </SidebarMenuItem>
          ))}
        </SidebarMenu>
      </SidebarGroupContent>
    </SidebarGroup>
  );
}
