import { leaveEditor } from './core/unsaved';
import { Component, inject } from '@angular/core';
import { Router } from '@angular/router';
import { WorkspaceAccess } from './core/workspace-access';
import { Routes } from '@angular/router';

import { CompetitorDirectoryComponent } from './features/competitors/competitor-directory.component';
import { DiscoveryLandingComponent } from './features/discovery/discovery-landing.component';

@Component({
  selector: 'app-company-contexts-route-host',
  standalone: true,
  template: '',
})
export class CompanyContextsRouteHostComponent {}

const pages: Routes = [
  { path: 'geo-locator', title: 'Geo Locator · MISA', loadComponent: () => import('./features/geo-locator/geo.component').then(m => m.GeoComponent) },
  {
    path: 'post-recommendations', title: 'Post Recommendations · MISA',
    loadComponent: () => import('./features/post-recommendations/posts-page.component')
      .then(module => module.PostsPageComponent)
  },
  {
    path: 'opportunity-intelligence', title: 'Opportunity Intelligence · MISA',
    loadComponent: () => import('./features/opportunity-intelligence/opportunities.component')
      .then(module => module.OpportunitiesComponent)
  },
  { path: '', redirectTo: 'company-contexts', pathMatch: 'full' },
  {
    path: 'company-contexts/:id/website-intelligence', title: 'Website Intelligence · MISA',
    data: { ownCompany: true },
    loadComponent: () => import('./features/competitors/explorer.component').then(m => m.ExplorerComponent),
  },
  { path: 'company-contexts', title: 'Company Contexts · MISA', component: CompanyContextsRouteHostComponent },
  { path: 'competitors', title: 'Competitor Directory · MISA', component: CompetitorDirectoryComponent },
  {
    path: 'competitors/:id/linkedin', title: 'LinkedIn Analysis · MISA',
    loadComponent: () => import('./features/competitors/linkedin-analysis.component').then((module) => module.LinkedInAnalysisComponent),
  },
  {
    path: 'competitors/:id/website-intelligence', title: 'Website Intelligence · MISA',
    loadComponent: () => import('./features/competitors/explorer.component').then(m => m.ExplorerComponent),
  },
  {
    path: 'competitors/:id', title: 'Competitor Profile · MISA',
    loadComponent: () => import('./features/competitors/competitor-profile.component')
      .then(module => module.CompetitorProfileComponent),
  },
  { path: 'competitor-discovery', title: 'Competitor Discovery · MISA', component: DiscoveryLandingComponent },
  {
    path: 'competitor-discovery/:id', title: 'Discovery Session · MISA',
    loadComponent: () => import('./features/discovery/discovery-session.component')
      .then(module => module.DiscoverySessionComponent),
  },
  {
    path: 'chat', title: 'AI Chat · MISA',
    loadComponent: () => import('./features/chat/chat.component').then((module) => module.ChatComponent),
  },
  {
    path: 'chat/:id', title: 'AI Chat · MISA',
    loadComponent: () => import('./features/chat/chat.component').then((module) => module.ChatComponent),
  },
  {
    path: 'research', title: 'Research Center · MISA',
    loadComponent: () => import('./features/research/research.component').then((module) => module.ResearchComponent),
  },
  {
    path: 'research/:id', title: 'Research Center · MISA',
    loadComponent: () => import('./features/research/research.component').then((module) => module.ResearchComponent),
  },
  {
    path: 'agents', title: 'Research Agents · MISA',
    loadComponent: () => import('./features/agents/agents.component').then((module) => module.AgentsComponent),
  },
  {
    path: 'reports', title: 'Reports & Analysis · MISA',
    loadComponent: () => import('./features/reports/reports.component').then((module) => module.ReportsComponent),
  },
  {
    path: 'files', title: 'Files & Downloads · MISA',
    loadComponent: () => import('./features/reports/reports.component').then((module) => module.ReportsComponent),
  },
  {
    path: 'admin', title: 'Administration · MISA',
    loadComponent: () => import('./features/admin/admin-center.component').then((module) => module.AdminCenterComponent),
  },
  {
    path: 'notifications', title: 'Notifications · MISA',
    loadComponent: () => import('./features/account/notifications.component').then((module) => module.NotificationsComponent),
  },
  {
    path: 'profile', title: 'My Profile · MISA',
    loadComponent: () => import('./features/account/profile.component').then((module) => module.ProfileComponent),
  },
  { path: '**', redirectTo: 'company-contexts' },
];

export const routes: Routes = pages.map(page => page.redirectTo !== undefined
  ? page : {
    ...page,
    canDeactivate: [leaveEditor],
    canActivate: [() => {
      const access = inject(WorkspaceAccess);
      // On initial navigation the shell withholds the outlet until the profile resolves.
      if (!access.ready || access.canOpen('/' + page.path!.split('/')[0])) return true;
      const landing = page.path === 'admin' ? '/profile' : access.landing();
      return landing ? inject(Router).parseUrl(landing) : false;
    }],
  });
