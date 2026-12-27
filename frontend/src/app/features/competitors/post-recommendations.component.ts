import { watchEdits } from '../../core/unsaved';
import { AccountStorage } from '../../core/account-storage';
import { injectConfirmation } from '../../shared/confirmation.component';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { ChangeDetectorRef, Component, DestroyRef, Input, OnInit, inject, viewChild } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { DatePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ApiService } from '../../core/api.service';

import {BrandStudioComponent} from './brand-studio.component';

interface Source {
  group:string; label:string; text:string; own:boolean; private:boolean; url:string;
}
interface Review {
  field:string; status:'VERIFIED'|'PARTIAL'|'UNSUPPORTED'|'OPINION'; reason:string;
  text?:string; replacement?:string; source_id?:string; quote?:string;
}
interface Idea {
  claims?:Review[];
  corrections?:Review[];
  approved_at?:number;
  quality?:{score:number; review:string[]};
  feedback?:string;
  matches?:{field:string; text:string; source_id:string}[];
  warning?:string; title:string; format:string; audience:string; hook:string; caption:string;
  visual:string; cta:string; rationale:string; metric:string; source_ids:string[];
}
interface Run {
  id:string; platform:string; goal:string; model:string; prompt:string; at:number;
  items:Idea[]; source_count:number;
}

@Component({
  selector: 'app-post-recommendations',
  standalone: true,
  imports: [RequestStateComponent, FormsModule, DatePipe, BrandStudioComponent],
  templateUrl: './post-recommendations.component.html',
  styleUrls: ['./explorer.component.scss','./post-recommendations.component.scss']
})
export class PostRecommendationsComponent implements OnInit {
  readonly edits = watchEdits('the recommendation brief', () => [this.goal, this.platform, this.selected]);
  private readonly requestConfirmation = injectConfirmation();
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private readonly studio = viewChild(BrandStudioComponent);

  confirmCompanySwitch(selection: () => readonly unknown[]) {
    if (!this.studio()?.dirty) return this.edits.subtree(selection);
    return this.requestConfirmation('Discard unsaved company style guide edits and switch companies?', () => [
      this.contextId, this.studio(), ...(this.studio()?.guideContext() ?? []), ...selection(),
    ]);
  }

  @Input() standalonePage = false;
  @Input({required:true}) contextId!:string;
  @Input({required:true}) company!:string;
  private storage = inject(AccountStorage);
  private api = inject(ApiService);
  private destroy = inject(DestroyRef);
  private cdr = inject(ChangeDetectorRef);
  private get path() { return '/company-contexts/'+this.contextId+'/website-intelligence/posts'; }
  verdicts = {VERIFIED:'Verified', PARTIAL:'Partially supported', UNSUPPORTED:'Unsupported', OPINION:'Opinion or suggestion'};
  brandMode = true;
  studioMounted = false;
  platform = 'LinkedIn';
  goal = 'Teach potential customers how to solve a recurring problem and invite a conversation.';
  suggestedTopic = '';
  @Input('goal') set brief(value: string) { this.goal = this.suggestedTopic = value; }
  sources:Record<string,Source> = {};
  groups:{name:string; ids:string[]}[] = [];
  selected = new Set<string>();
  notes:string[] = [];
  runs:Run[] = [];
  active?:Run;
  loading = true;
  busy = false;
  error = '';
  copied = '';
  checking?:Idea;
  saving?:Idea;
  recovering = false;
  private poll?:ReturnType<typeof setTimeout>;
  private get pendingKey() { return 'misa-post-request/'+this.contextId; }
  private pending(value?:string) {
    if (value !== undefined) this.storage.write(this.pendingKey, value || null);
    return this.storage.read(this.pendingKey);
  }
  private initialized = false;
  suggestions?:{id:string; terms:string[]}[];
  suggest() {
    const words = (value:string) => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
    const ignore = new Set('this that from have with into your their about through post teach how and the for our potential customers invite conversation'.split(' '));
    const goal = [...new Set(words(this.goal).filter(w=>w.length>=3 && !ignore.has(w)))];
    const seen = new Set<string>();
    const ranked = Object.entries(this.sources).map(([id,source])=>{
      const tokens = new Set(words(source.label+' '+source.text));
      const terms = goal.filter(w=>tokens.has(w));
      return {id,terms,source};
    }).filter(item=>item.terms.length)
      .sort((a,b)=>b.terms.length-a.terms.length || Number(b.source.own)-Number(a.source.own));
    this.suggestions = ranked.filter(({source})=>{
      const text = words(source.text).join(' ');
      if (seen.has(text)) return false;
      seen.add(text);
      return true;
    }).slice(0,8);
  }
  get available() { return Object.keys(this.sources).length; }
  issue(idea:Idea) {
    return idea.source_ids.some(id=>!this.sources[id])
      ? 'A source changed or is unavailable. Generate a new draft with current evidence.'
      : idea.warning || '';
  }

  ngOnInit() { this.destroy.onDestroy(()=>clearTimeout(this.poll)); this.load(); }

  load() {
    clearTimeout(this.poll);
    this.suggestions = undefined;
    this.loading = true;
    this.error = '';
    this.api.request('GET',this.path).pipe(takeUntilDestroyed(this.destroy)).subscribe({
      next: data => {
        this.loading = false;
        this.sources = data.sources;
        this.runs = data.runs;
        const pending = this.storage.recoverPending(this.pendingKey,
          id => data.pending?.includes(id) || this.runs.some(run => run.id === id));
        const recovered = this.runs.find(r=>r.id===pending);
        this.active = recovered ?? this.runs.find(r=>r.id===this.active?.id) ?? this.runs[0];
        this.recovering = !!pending && data.pending?.includes(pending) === true;
        if (this.recovering) {
          this.poll = setTimeout(()=>this.load(),5000);
        } else if (pending) {
          this.pending('');
          if (!recovered) this.error = 'No saved draft was found for the last request. Review your brief before generating again.';
        }
        this.copied = '';
        const previous = new Set(this.selected);
        this.notes = data.notes;
        const grouped = new Map<string,string[]>();
        this.selected.clear();
        for (const [id,source] of Object.entries(this.sources)) {
          if (!grouped.has(source.group)) grouped.set(source.group,[]);
          grouped.get(source.group)!.push(id);
          const include = this.initialized ? previous.has(id) : !source.private;
          if (include && this.selected.size < 80) this.selected.add(id);
        }
        this.initialized = true;
        this.groups = Array.from(grouped,([name,ids])=>({name,ids}));
        this.cdr.markForCheck();
      },error:e=>this.fail(e)
    });
  }

  toggle(ids:string[], checked:boolean) {
    for (const id of ids) {
      if (!checked) this.selected.delete(id);
      else if (this.selected.size < 80) this.selected.add(id);
    }
  }
  count(ids:string[]) { return ids.filter(id=>this.selected.has(id)).length; }
  get hasOwn() { return [...this.selected].some(id=>this.sources[id]?.own); }
  generate() {
    if (this.recovering || this.loading || !this.hasOwn || this.busy || !this.goal.trim()) return;
    this.busy = true;
    this.error = this.copied = '';
    if (!this.storage.ready) {
      this.busy = false;
      this.error = 'Reload your account before generating recommendations.';
      return;
    }
    const request_id = crypto.randomUUID();
    this.pending(request_id);
    this.api.request('POST',this.path,{request_id,platform:this.platform,goal:this.goal.trim(),source_ids:[...this.selected]})
      .pipe(takeUntilDestroyed(this.destroy)).subscribe({
        next: run => {
          this.pending('');
          this.runs = [run,...this.runs.filter(r=>r.id!==run.id)].slice(0,20);
          this.edits.saved();
          this.active = run;
          this.busy = false;
          this.cdr.markForCheck();
        }, error:e=>{
          if (e.status >= 400 && e.status < 500 && ![401, 408, 409].includes(e.status)) this.pending('');
          else {
            this.recovering = true;
            this.poll = setTimeout(()=>this.load(),2500);
          }
          this.fail(e);
        }
      });
  }
  private fail(e:any) {
    this.busy = this.loading = false;
    this.error = requestMessage(e, 'Recommendations unavailable. Reload sources.');
    this.cdr.markForCheck();
  }
  feedback(idea:Idea, verdict:string) {
    const run = this.active;
    const index = run?.items.indexOf(idea) ?? -1;
    if (!run || index < 0 || this.saving) return;
    this.saving = idea;
    this.api.request('POST',this.path+'/'+run.id+'/items/'+index+'/feedback',{verdict})
      .pipe(takeUntilDestroyed(this.destroy)).subscribe({
        next: data=>{
          idea.feedback = data.verdict;
          this.saving = undefined;
          this.cdr.markForCheck();
        }, error:()=>{
          this.saving = undefined;
          this.error = 'Feedback was not saved. Please retry.';
          this.cdr.markForCheck();
        }
      });
  }
  async copy(idea:Idea) {
    const run = this.active;
    const index = run?.items.indexOf(idea) ?? -1;
    if (!run || index < 0 || this.checking || this.loading || this.busy || this.issue(idea)) return;
    this.checking = idea;
    this.error = this.copied = '';
    try {
      const result = await firstValueFrom(this.api.request('POST',this.path+'/'+run.id+'/items/'+index+'/copy',
        idea.claims?.length && !idea.approved_at ? {approve:true} : {})
        .pipe(takeUntilDestroyed(this.destroy)));
      if (this.destroy.destroyed || this.active !== run || this.loading || this.busy) return;
      if (result?.text !== [idea.hook,idea.caption,idea.cta].join('\n\n')) {
        idea.warning = 'Draft changed. Reload sources before copying.';
        return;
      }
      idea.approved_at = result.approved_at;
      try {
        await navigator.clipboard.writeText(result.text);
        this.copied = idea.caption;
      } catch { this.error = 'Clipboard unavailable. Check browser permissions and retry.'; }
    } catch (e:any) {
      if (e.status === 404 || e.status === 409) {
        idea.warning = requestMessage(e, 'Evidence changed. Reload sources.');
      } else {
        this.error = 'Could not verify current evidence. Nothing copied. Check your connection and retry.';
      }
    } finally {
      this.checking = undefined;
      if (!this.destroy.destroyed) this.cdr.markForCheck();
    }
  }
}
