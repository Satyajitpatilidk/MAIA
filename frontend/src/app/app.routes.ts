import { Component, inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, map, of } from 'rxjs';
import { ApiService } from './core/api.service';
import { Routes } from '@angular/router';

import { CompetitorDirectoryComponent } from './features/competitors/competitor-directory.component';
import { CompetitorProfileComponent } from './features/competitors/competitor-profile.component';
import { DiscoveryLandingComponent } from './features/discovery/discovery-landing.component';
import { DiscoverySessionComponent } from './features/discovery/discovery-session.component';

@Component({
  selector: 'app-company-contexts-route-host',
  standalone: true,
  template: '',
})
export class CompanyContextsRouteHostComponent {}

export const routes: Routes = [
  { path: 'geo-locator', loadComponent: () => import('./features/geo-locator/geo.component').then(m => m.GeoComponent) },
  {
    path: 'post-recommendations',
    loadComponent: () => import('./features/post-recommendations/posts-page.component')
      .then(module => module.PostsPageComponent)
  },
  {
    path: 'opportunity-intelligence',
    loadComponent: () => import('./features/opportunity-intelligence/opportunities.component')
      .then(module => module.OpportunitiesComponent)
  },
  { path: '', redirectTo: 'company-contexts', pathMatch: 'full' },
  {
    path: 'company-contexts/:id/website-intelligence',
    data: { ownCompany: true },
    loadComponent: () => import('./features/competitors/explorer.component').then(m => m.ExplorerComponent),
  },
  { path: 'company-contexts', component: CompanyContextsRouteHostComponent },
  { path: 'competitors', component: CompetitorDirectoryComponent },
  {
    path: 'competitors/:id/linkedin',
    loadComponent: () => import('./features/competitors/linkedin-analysis.component').then((module) => module.LinkedInAnalysisComponent),
  },
  {
    path: 'competitors/:id/website-intelligence',
    loadComponent: () => import('./features/competitors/explorer.component').then(m => m.ExplorerComponent),
  },
  { path: 'competitors/:id', component: CompetitorProfileComponent },
  { path: 'competitor-discovery', component: DiscoveryLandingComponent },
  { path: 'competitor-discovery/:id', component: DiscoverySessionComponent },
  {
    path: 'chat',
    loadComponent: () => import('./features/chat/chat.component').then((module) => module.ChatComponent),
  },
  {
    path: 'chat/:id',
    loadComponent: () => import('./features/chat/chat.component').then((module) => module.ChatComponent),
  },
  {
    path: 'research',
    loadComponent: () => import('./features/research/research.component').then((module) => module.ResearchComponent),
  },
  {
    path: 'research/:id',
    loadComponent: () => import('./features/research/research.component').then((module) => module.ResearchComponent),
  },
  {
    path: 'agents',
    loadComponent: () => import('./features/agents/agents.component').then((module) => module.AgentsComponent),
  },
  {
    path: 'reports',
    loadComponent: () => import('./features/reports/reports.component').then((module) => module.ReportsComponent),
  },
  {
    path: 'files',
    loadComponent: () => import('./features/reports/reports.component').then((module) => module.ReportsComponent),
  },
  {
    path: 'admin',
    canActivate: [() => {
      const router = inject(Router);
      const personal = router.parseUrl('/profile');
      return inject(ApiService).getMyProfile().pipe(
        map(p => ['SUPER_ADMIN','ADMIN'].includes(p.user_role) || personal),
        catchError(() => of(personal))
      );
    }],
    loadComponent: () => import('./features/admin/admin-center.component').then((module) => module.AdminCenterComponent),
  },
  {
    path: 'notifications',
    loadComponent: () => import('./features/account/notifications.component').then((module) => module.NotificationsComponent),
  },
  {
    path: 'profile',
    loadComponent: () => import('./features/account/profile.component').then((module) => module.ProfileComponent),
  },
  { path: '**', redirectTo: 'company-contexts' },
];
