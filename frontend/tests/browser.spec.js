import {test, expect} from '@playwright/test';

test('execute, save and reload a demo workflow', async ({page}) => {
  await page.goto('http://127.0.0.1:8000');
  await expect(page.getByRole('heading', {name:'AgentStudio'})).toBeVisible();
  await page.getByPlaceholder('Enter a task').fill('Browser smoke test');
  await page.getByRole('button', {name:'Run workflow'}).click();
  await expect(page.getByText('2 / 2 agents completed')).toBeVisible();
  await expect(page.getByText('[Demo: Reviewer] [Demo: Planner] Browser smoke test', {exact:true})).toBeVisible();
  await page.getByLabel('Workflow name').fill('browser-smoke');
  await page.getByRole('button', {name:'Save workflow'}).click();
  await expect(page.getByText('Workflow saved', {exact:true})).toBeVisible();
  await page.getByPlaceholder('Enter a task').fill('Changed');
  await page.getByRole('button', {name:'Load workflow'}).click();
  await expect(page.getByPlaceholder('Enter a task')).toHaveValue('Browser smoke test');
  await page.getByRole('button', {name:'+ Add agent',exact:true}).click();
  await expect(page.getByLabel('Agent name')).toHaveValue('New agent');
});

test('research workspace displays streamed evidence and review', async ({page}) => {
 await page.route('**/api/research/autonomous', route => route.fulfill({status:200,contentType:'application/x-ndjson',body:[
 {stage:'search',message:'Searching fixture',query:'RF jamming'},
 {stage:'review',message:'Audit completed',review:{claims:[{claim:'Fixture claim',citations:['E1']}],rejected:[],sources:{E1:{name:'Fixture paper',page:2,passage:'Fixture evidence',sha256:'a'.repeat(64)}},notice:'Test fixture'}},
 {stage:'complete',message:'Research execution finished'}
 ].map(e=>JSON.stringify(e)).join('\n')+'\n'}));
 await page.goto('http://127.0.0.1:8000');
 await page.getByRole('button',{name:'Literature Review Expert'}).click();
 await page.getByLabel('Research objective').fill('RF jamming');
 const review = page.getByRole('button',{name:'Run autonomous review'});
 const consent = page.getByRole('checkbox',{name:/I authorize sending search queries/});
 await expect(consent).not.toBeChecked();
 await expect(review).toBeDisabled();
 await consent.check();
 await expect(review).toBeEnabled();
 await consent.uncheck();
 await expect(review).toBeDisabled();
 await consent.check();
 await expect(review).toBeEnabled();
 await review.click();
 await expect(page.getByText('Fixture claim',{exact:true})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Research integrity dashboard'})).toBeVisible();
 await page.getByText('E1 · Fixture paper · page 2',{exact:true}).click();
 await expect(page.getByText('Fixture evidence',{exact:true})).toBeVisible();
});

test('systematic review guides consent, displays partial search and exports report', async ({page}) => {
 const doi='10.48550/arxiv.1706.03762';
 const evidence={name:'Fixture paper',doi,locator:'PDF page 8',page:8,source_url:'https://arxiv.org/pdf/1706.03762',sha256:'a'.repeat(64),passage_sha256:'b'.repeat(64),passage:'Fixture exact evidence.',candidate_quarantine:[]};
 const protocol={protocol:'agentstudio-slr-protocol-v1',research_question:'Evaluate transformer evidence.',queries:[{query:'Transformer',rows:15}],seed_dois:[],year_range:[2015,2026],eligible_types:['journal-article','proceedings-article','posted-content','preprint'],include_title_any:[],exclude_title_any:[],max_retrieval:8,max_passages_per_paper:5,max_evidence_passages:24};
 const report={protocol,protocol_sha256:'c'.repeat(64),execution_complete:true,draft_status:'model_audited_draft',notice:'Preliminary fixture; not independently verified.',searches:[{params:{'query.bibliographic':'Transformer'},status:'completed',returned:15,reported_total:1000,truncated:true}],records:[{doi,metadata:{title:'Fixture paper',year:2017},status:'fulltext_review_required',reason:'independent_eligibility_and_quality_pending',retrieval:{format:'arXiv PDF',candidate_passages:1,source_url:evidence.source_url,source_sha256:evidence.sha256}}],prisma:{unique_records:1,records_excluded_by_declared_metadata_title_rules:0,reports_retrieved:1,independently_included_studies:0,by_terminal_state:{fulltext_review_required:1}},draft_review:{claims:[{claim:'Fixture numerical finding.',citations:['E1'],theme:'Findings'}],rejected:[{claim:'Fabrication fixture',reason:'unsupported'}],sources:{E1:evidence}}};
 const bundle={workspace:'agentstudio-review-workspace-v1',report,report_sha256:'d'.repeat(64),mode:'live_model',provider:'ollama',citation_audit:{execution_complete:true,claims:[{claim_index:0,recommended_citations:['E1'],status:'all_standalone_sufficient'}]}};
 await page.route('**/api/research/protocol/config',r=>r.fulfill({json:{provider:'ollama',live_draft_available:true}}));
 await page.route('**/api/research/protocol/run',r=>{
   const data=r.request().postDataJSON();expect(data.allow_external).toBe(true);expect(data.metadata_only).toBe(false);
   expect(data.protocol.research_question).toBe(protocol.research_question);expect(data.protocol.queries[0].query).toBe('Transformer');
   return r.fulfill({contentType:'application/x-ndjson',body:[{stage:'discovery',message:'Discovery fixture'},{stage:'result',bundle}].map(x=>JSON.stringify(x)).join('\n')+'\n'});});
 await page.route('**/api/research/protocol/export',r=>{expect(r.request().postDataJSON().bundle.report_sha256).toBe(bundle.report_sha256);return r.fulfill({contentType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',body:'download fixture'});});
 await page.goto('http://127.0.0.1:8000');
 await page.getByRole('button',{name:'Systematic review',exact:true}).click();
 await page.getByLabel('Research question').fill(protocol.research_question);
 await page.getByLabel('Database queries (one per line)').fill('Transformer');
 await expect(page.getByLabel('Review mode')).toHaveValue('live');
 const run=page.getByRole('button',{name:'Run systematic review'});
 await expect(run).toBeDisabled();
 await page.getByRole('checkbox',{name:/I authorize sending this protocol/}).check();
 await expect(run).toBeEnabled();await run.click();
 await expect(page.getByText('Fixture numerical finding.',{exact:true})).toBeVisible();
 await expect(page.getByText('Search capped; not exhaustive.',{exact:true})).toBeVisible();
 await expect(page.getByText('Independent full-text decisions: 0.',{exact:false})).toBeVisible();
 await page.getByText('E1 · Fixture paper · PDF page 8',{exact:true}).click();
 await expect(page.getByText('Fixture exact evidence.',{exact:true})).toBeVisible();
 await page.getByText('Rejected claims (1)',{exact:true}).click();
 await expect(page.getByText('Fabrication fixture — unsupported')).toBeVisible();
 const download=page.waitForEvent('download');
 await page.getByRole('button',{name:'Export Word report'}).click();
 expect((await download).suggestedFilename()).toBe('Systematic_Review_Draft.docx');
});

test('durable systematic review reconnects after refresh and deletes session', async ({page}) => {
 const token='a'.repeat(64);
 let started=0,deleted=false,checks=0;
 await page.route('**/api/research/protocol/config',r=>r.fulfill({json:{provider:'demo',live_draft_available:false,durable_sessions:true,openalex_available:false}}));
 await page.route('**/api/research/protocol/plan',r=>r.fulfill({json:{queries:['transformer architecture','sequence transduction'],strategy:'lexical'}}));
 await page.route('**/api/research/protocol/sessions',r=>{
   started++;
   const p=r.request().postDataJSON();
   expect(p.protocol.protocol).toBe('agentstudio-slr-protocol-v2');
   expect(p.protocol.queries.map(q=>q.database)).toEqual(['Crossref','Europe PMC','Crossref','Europe PMC']);
   return r.fulfill({status:202,json:{token}});
 });
 await page.route('**/api/research/protocol/sessions/status',r=>{
   expect(r.request().postDataJSON().token).toBe(token);
   checks++;
   return r.fulfill({json:checks===1?{state:'running',events:[{stage:'discovery',message:'Search in progress'}],bundle:null,error:null}:
      {state:'failed',events:[],bundle:null,error:'Fixture failure; no report generated'}});
 });
 await page.route('**/api/research/protocol/sessions/delete',r=>{
   expect(r.request().postDataJSON().token).toBe(token);deleted=true;return r.fulfill({json:{deleted:true}});
 });
 await page.goto('http://127.0.0.1:8000');
 await page.getByRole('button',{name:'Systematic review',exact:true}).click();
 await page.getByLabel('Research question').fill('Evaluate transformer evidence.');
 await page.getByRole('checkbox',{name:/I authorize sending this protocol/}).check();
 await page.getByRole('button',{name:'Suggest editable queries'}).click();
 await expect(page.getByLabel('Database queries (one per line)')).toHaveValue('transformer architecture\nsequence transduction');
 await page.getByRole('checkbox',{name:'Europe PMC'}).check();
 await expect(page.getByRole('checkbox',{name:/OpenAlex/})).toBeDisabled();
 await page.getByRole('button',{name:'Run systematic review'}).click();
 await expect(page.getByText('Search in progress',{exact:true}).first()).toBeVisible();
 await page.reload();
 await page.getByRole('button',{name:'Systematic review',exact:true}).click();
 await expect(page.getByRole('alert')).toContainText('Fixture failure; no report generated');
 expect(started).toBe(1);
 await page.getByRole('button',{name:'Delete saved session and start another'}).click();
 await expect(page.getByText(/Saved review session/)).toHaveCount(0);
 expect(deleted).toBe(true);
});

test('Academic Pro analyses two real uploaded text files with evidence locators', async ({page}) => {
 await page.goto('http://127.0.0.1:8000');
 await page.getByRole('button',{name:'Academic Pro',exact:true}).click();
 await page.getByLabel('Upload papers').setInputFiles([
   {name:'report1.txt',mimeType:'text/plain',buffer:Buffer.from('Results\nThe results achieved 97.5 percent accuracy on a held-out dataset.')},
   {name:'report2.txt',mimeType:'text/plain',buffer:Buffer.from('Limitations\nA limitation is the absence of independent external validation.')}
 ]);
 await page.getByRole('button',{name:'Analyse documents'}).click();
 await expect(page.getByText('2 unique documents')).toBeVisible();
 await expect(page.getByText('The results achieved 97.5 percent accuracy on a held-out dataset.',{exact:true}).first()).toBeVisible();
 await expect(page.getByRole('heading',{name:'Evidence coverage matrix'})).toBeVisible();
 const download=page.waitForEvent('download');
 await page.getByRole('button',{name:'Export evidence JSON'}).click();
 expect((await download).suggestedFilename()).toBe('AgentStudio_evidence.json');
});

test('Academic Pro search requires consent and reports model fallback and failures', async ({page}) => {
 await page.route('**/api/academic/discover', async route=>{
   expect(route.request().postDataJSON()).toMatchObject({topic:'RF detection',allow_external:true,semantic:true});
   await route.fulfill({json:{papers:[{doi:'10.1234/example',title:'Fixture RF detection',authors:['A. Researcher'],year:2024,source:'Crossref',url:'https://doi.org/10.1234/example',lexical_overlap:.5,semantic_similarity:null,origins:[{provider:'Crossref'}]}],searches:[{provider:'Europe PMC',status:'failed',http_status:429}],verification_failures:[],candidate_count:1,ranking_mode:'lexical_fallback',execution_complete:false,notice:'Bounded fixture search'}});
 });
 await page.goto('http://127.0.0.1:8000');
 await page.getByRole('button',{name:'Academic Pro',exact:true}).click();
 await page.getByRole('tab',{name:'Literature Explorer'}).click();
 await page.getByLabel('Research topic',{exact:true}).fill('RF detection');
 const search=page.getByRole('button',{name:'Search literature'});
 await expect(search).toBeDisabled();
 await page.getByLabel(/Use local Hugging Face/).check();
 await page.getByLabel(/I authorize sending this topic/).check();
 await search.click();
 await expect(page.getByRole('link',{name:'Fixture RF detection'})).toBeVisible();
 await expect(page.getByText('Semantic model unavailable; lexical ranking used instead.')).toBeVisible();
 await expect(page.getByText('Partial execution',{exact:true})).toBeVisible();
 await expect(page.getByText('Europe PMC · failed · 0 returned · HTTP 429')).toBeVisible();
 const risDownload=page.waitForEvent('download');
 await page.getByRole('button',{name:'Export RIS'}).click();
 expect((await risDownload).suggestedFilename()).toBe('AgentStudio_references.ris');
 const bibDownload=page.waitForEvent('download');
 await page.getByRole('button',{name:'Export BibTeX'}).click();
 expect((await bibDownload).suggestedFilename()).toBe('AgentStudio_references.bib');
});

test('Academic Pro audited draft requires explicit consent and retains original evidence if model unavailable', async ({page}) => {
 await page.goto('http://127.0.0.1:8000');
 await page.getByRole('button',{name:'Academic Pro',exact:true}).click();
 await page.getByLabel('Upload papers').setInputFiles({name:'study.txt',mimeType:'text/plain',buffer:Buffer.from('Results\nThe results achieved 97.5 percent accuracy on a held-out dataset.')});
 await page.getByLabel(/Generate a model-audited/).check();
 const analyse=page.getByRole('button',{name:'Analyse documents'});
 await expect(analyse).toBeDisabled();
 await page.getByLabel(/I authorize sending selected excerpts/).check();
 await analyse.click();
 await expect(page.getByRole('heading',{name:'Evidence-grounded draft'})).toBeVisible();
 await expect(page.getByText(/provider unavailable/)).toBeVisible();
 await expect(page.getByText('The results achieved 97.5 percent accuracy on a held-out dataset.',{exact:true}).first()).toBeVisible();
});
