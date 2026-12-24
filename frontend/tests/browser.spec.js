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
 await page.getByRole('button',{name:'Quick literature search'}).click();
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

test('corpus-first workspace imports, reviews and hands off exact selection', async ({page})=>{
  await page.goto('http://127.0.0.1:8000');
  await page.getByRole('button',{name:'Literature Review Expert'}).click();
  await page.getByLabel('Research question',{exact:true}).fill('Alpha study evidence');
  await page.getByLabel('Database exports (CSV or RIS)').setInputFiles([
    {name:'first.csv',mimeType:'text/csv',buffer:Buffer.from('Title,Abstract,DOI\nAlpha study,,10.1234/a\nBeta study,Unrelated text,10.1234/b')},
    {name:'second.ris',mimeType:'application/x-research-info-systems',buffer:Buffer.from('TY  - JOUR\nTI  - Alpha study\nAB  - Complementary abstract\nDO  - 10.1234/a\nER  -\n')}
  ]);
  await page.getByRole('button',{name:'Create corpus',exact:true}).click();
  await expect(page.getByText('Complementary abstract',{exact:true})).toBeVisible();
  await page.getByLabel('Decision for record 0').selectOption('1');
  await page.getByLabel('Reason for record 0').fill('Relevant intervention');
  await page.getByRole('button',{name:'Submit screening decisions'}).click();
  await expect(page.getByText('1 remaining.',{exact:false})).toBeVisible();
  await page.reload();
  await page.getByRole('button',{name:'Literature Review Expert'}).click();
  await expect(page.getByText('1 remaining.',{exact:false})).toBeVisible();
  await page.getByRole('checkbox',{name:'Alpha study'}).check();
  await page.getByRole('button',{name:'Continue to evidence verification (1)'}).click();
  await expect(page.getByText('Linked corpus selection:',{exact:false})).toBeVisible();
  await expect(page.getByLabel('Review mode')).toHaveValue('evidence');
  await expect(page.getByLabel('Research question',{exact:true})).toHaveValue('Alpha study evidence');
  await page.getByText('Eligibility and retrieval settings',{exact:true}).click();
  await expect(page.getByLabel('Seed DOIs (one per line)')).toHaveValue('10.1234/a');
  await expect(page.getByRole('button',{name:'Run systematic review'})).toBeDisabled();
  await page.getByRole('button',{name:'Literature Review Expert'}).click();
  page.once('dialog',d=>d.accept());
  await page.getByRole('button',{name:'Delete corpus',exact:true}).click();
  await expect(page.getByRole('button',{name:'Create corpus',exact:true})).toBeVisible();
});
