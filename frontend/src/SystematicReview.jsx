import React,{useEffect,useState} from 'react';

const version='agentstudio-slr-protocol-v1';
const pairedVersion='agentstudio-slr-protocol-v2';
const publicationTypes=['journal-article','proceedings-article','posted-content','preprint','book-chapter'];
const stateNames={
 metadata_unavailable:'Metadata unavailable',metadata_review_required:'Metadata review required',
 security_review_required:'Security hold',screen_excluded:'Excluded by protocol rule',
 retrieval_deferred:'Retrieval deferred',not_retrieved:'Full text unavailable',
 retrieved_without_passages:'Retrieved, no usable passages',fulltext_review_required:'Independent full-text review pending'
};
const stateText=s=>stateNames[s]||String(s||'Unknown').replaceAll('_',' ');
const lines=s=>s.split('\n').map(x=>x.trim()).filter(Boolean);
const download=(blob,name)=>{const u=URL.createObjectURL(blob),a=document.createElement('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),500);};
const headers={'Content-Type':'application/json'};
const stageNames={protocol:'Protocol',discovery:'Discovery',screening:'Screening',retrieval:'Retrieval',synthesis:'Synthesis',citation_audit:'Citation audit',result:'Results',error:'Error'};

export default function SystematicReview(){
 const [strategy,STR]=useState('bibliographic');
 const [question,Q]=useState(''),[queries,QS]=useState(''),[seeds,S]=useState('');
 const [rows,R]=useState(15),[start,Y0]=useState(2015),[end,Y1]=useState(new Date().getFullYear());
 const [include,I]=useState(''),[exclude,X]=useState(''),[types,T]=useState(publicationTypes.slice(0,4));
 const [retrieval,RT]=useState(8),[passages,P]=useState(5),[selected,SE]=useState(24);
 const [config,CFG]=useState(null),[metadataOnly,MO]=useState(true),[consent,C]=useState(false);
 const [busy,B]=useState(false),[events,E]=useState([]),[bundle,V]=useState(null),[error,ERR]=useState(''),[exporting,EX]=useState(false);
 const [filter,F]=useState('all');
 useEffect(()=>{let active=true;fetch('/api/research/protocol/config').then(r=>{if(!r.ok)throw Error('Could not load model configuration');return r.json();}).then(c=>{if(active){CFG(c);MO(!c.live_draft_available);}}).catch(e=>{if(active)ERR(e.message);});return()=>{active=false;};},[]);
 function protocol(){
   const search=lines(queries);if(!search.length&&!lines(seeds).length)search.push(question.trim().slice(0,250));
   const paired=strategy==='paired',budget=Number(rows);
   const planned=paired?search.flatMap(query=>[{query,rows:Math.ceil(budget/2),field:'bibliographic'},
     {query,rows:Math.floor(budget/2),field:'title'}]):search.map(query=>({query,rows:budget}));
   return {protocol:paired?pairedVersion:version,research_question:question.trim(),queries:planned,seed_dois:lines(seeds).map(d=>d.replace(/^https:\/\/doi\.org\//i,'').toLowerCase()),
     year_range:[Number(start),Number(end)],eligible_types:types,include_title_any:lines(include),exclude_title_any:lines(exclude),
     max_retrieval:Number(retrieval),max_passages_per_paper:Number(passages),max_evidence_passages:Number(selected)};
 }
 async function run(){
   B(true);V(null);ERR('');E([]);F('all');
   try{
     if(!consent)throw Error('Authorize external processing first.');
     const p=protocol();
     if(p.queries.length>10||p.queries.reduce((sum,q)=>sum+q.rows,0)>150||p.queries.some(q=>!Number.isInteger(q.rows)||q.rows<1||q.rows>100))throw Error('At most 10 search requests and 150 returned rows in total; each request must have 1–100 rows.');
     const r=await fetch('/api/research/protocol/run',{method:'POST',headers,body:JSON.stringify({protocol:p,metadata_only:metadataOnly,allow_external:consent})});
     if(!r.ok){const d=await r.json();throw Error(typeof d.detail==='string'?d.detail:'Invalid review protocol or unavailable service.');}
     if(!r.body)throw Error('No response stream.');
     const reader=r.body.getReader(),decoder=new TextDecoder();let buffer='',gotResult=false,gotError=false;
     function consume(line){if(!line.trim())return;const e=JSON.parse(line);
       if(e.stage==='result'){V(e.bundle);gotResult=true;E(old=>[...old,{stage:'result',message:'Review bundle received'}]);}
       else if(e.stage==='error'){gotError=true;ERR(e.message||'Protocol execution failed');}
       else E(old=>[...old,e]);
     }
     try{while(true){const {done,value}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});const ls=buffer.split('\n');buffer=ls.pop();ls.forEach(consume);}consume(buffer+decoder.decode());if(!gotResult&&!gotError)throw Error('Review ended without a report; no completed result was saved.');}
     finally{reader.releaseLock();}
   }catch(e){ERR(e.message);}finally{B(false);}
 }
 async function exportFile(kind,name){
   EX(true);ERR('');
   try{const r=await fetch('/api/research/protocol/'+kind,{method:'POST',headers,body:JSON.stringify({bundle})});
     if(!r.ok){const d=await r.json();throw Error(typeof d.detail==='string'?d.detail:'Export failed');}download(await r.blob(),name);}
   catch(e){ERR(e.message);}finally{EX(false);}
 }
 const report=bundle?.report,draft=report?.draft_review,audit=bundle?.citation_audit,counts=report?.prisma;
 const latest=events.at(-1);
 const retrievalCandidates=counts?.reports_retrieved??0;
 const eligibleToRun=config&&question.trim().length>=5&&types.length>0&&consent;
 const actualQueries=protocol().queries;
 return <section className="slr-workspace">
   <aside className="slr-protocol">
     <h2>Create review protocol</h2>
     <p className="slr-muted">Set the scope once. The review records exact searches, decisions and source evidence.</p>
     <fieldset disabled={busy}>
       <label>Research question<textarea value={question} maxLength={1500} placeholder="What does the published evidence show about…?" onChange={e=>Q(e.target.value)}/></label>
       <label>Database queries (one per line)<textarea value={queries} placeholder="Optional: defaults to the research question (first 250 characters)" onChange={e=>QS(e.target.value)}/></label>
       <div className="slr-pair"><label>From year<input type="number" min="1900" max="2100" value={start} onChange={e=>Y0(e.target.value)}/></label><label>To year<input type="number" min="1900" max="2100" value={end} onChange={e=>Y1(e.target.value)}/></label></div>
       <label>Discovery strategy<select value={strategy} onChange={e=>STR(e.target.value)}>
         <option value="bibliographic">Bibliographic search (original)</option>
         <option value="paired" disabled={!config?.supported_protocol_versions?.includes(pairedVersion)}>Bibliographic + title search (experimental)</option>
       </select></label>
       <label>Results per entered query<input type="number" min={strategy==='paired'?2:1} max="100" value={rows} onChange={e=>R(e.target.value)}/></label>
       <p className="slr-muted">{actualQueries.length} requests · at most {actualQueries.reduce((sum,q)=>sum+q.rows,0)} database rows (limit 150). {strategy==='paired'&&'Each query budget is split across both fields.'}</p>
       <details><summary>Eligibility and retrieval settings</summary>
         <label>Seed DOIs (one per line)<textarea value={seeds} onChange={e=>S(e.target.value)} placeholder="10.48550/arxiv.1706.03762"/></label>
         <label>Include any title term (one per line)<textarea value={include} onChange={e=>I(e.target.value)} placeholder="Leave blank to avoid mandatory title matching"/></label>
         <label>Exclude any title term (one per line)<textarea value={exclude} onChange={e=>X(e.target.value)}/></label>
         <div className="slr-checks"><span>Eligible publication types</span>{publicationTypes.map(type=><label key={type}><input type="checkbox" checked={types.includes(type)} onChange={e=>T(old=>e.target.checked?[...old,type]:old.filter(x=>x!==type))}/>{type}</label>)}</div>
         <label>Full-text retrieval attempts (max 20)<input type="number" min="1" max="20" value={retrieval} onChange={e=>RT(e.target.value)}/></label>
         <label>Candidate passages per paper (max 15)<input type="number" min="1" max="15" value={passages} onChange={e=>P(e.target.value)}/></label>
         <label>Evidence passages sent to synthesis (max 40)<input type="number" min="1" max="40" value={selected} onChange={e=>SE(e.target.value)}/></label>
       </details>
       <label>Review mode<select value={metadataOnly?'metadata':'live'} onChange={e=>MO(e.target.value==='metadata')}>
         <option value="metadata">Metadata search and screening only</option><option value="live" disabled={!config?.live_draft_available}>Live model — retrieve, synthesize and audit</option>
       </select></label>
       {config&&!config.live_draft_available&&<p className="slr-muted">Live synthesis is unavailable in demo mode. Configure a supported provider to generate actual claims.</p>}
       <label className="slr-consent"><input type="checkbox" checked={consent} onChange={e=>C(e.target.checked)}/> I authorize sending this protocol and queries to scholarly services, and selected evidence to the configured model in live mode.</label>
       <button disabled={!eligibleToRun} onClick={run}>{busy?'Review running…':'Run systematic review'}</button>
     </fieldset>
     <p className="slr-muted">Only bounded Crossref discovery and supported open full-text routes are used. No final eligibility or research-readiness certification.</p>
   </aside>
   <section className="slr-main">
     <div className="slr-heading"><div><h2>Systematic review workspace</h2><p className="slr-muted">Protocol-driven discovery, auditable screening and evidence-backed draft.</p></div><span className="slr-tag">{config?.provider||'Loading provider'}</span></div>
     {error&&<p className="slr-error" role="alert">{error}</p>}
     {busy&&<div className="slr-panel" role="status" aria-live="polite"><strong>{stageNames[latest?.stage]||'Starting review'}</strong><p>{latest?.message||'Connecting to the review service…'}</p><progress/></div>}
     {!report&&!busy&&<div className="slr-panel"><h3>From protocol to traceable draft</h3><p>Enter a research question, select the search scope and start a run. Search caps, retrieval failures, excluded records and missing evidence are kept visible.</p></div>}
     {report&&<>
       <div className="slr-panel"><h3>{report.protocol.research_question}</h3><p role="status">{report.execution_complete?'Bounded execution completed':'Execution incomplete — inspect failures'} · {stateText(report.draft_status)}.</p><p>{report.notice}</p>
       <div className="slr-metrics">
       {[['Unique records',counts.unique_records],['Rule exclusions',counts.records_excluded_by_declared_metadata_title_rules],['Retrieved full texts',counts.reports_retrieved],['Supported draft claims',draft?.claims.length??0]].map(([name,value])=><div key={name}><strong>{value}</strong><small>{name}</small></div>)}</div>
       <div className="slr-actions">
         <button disabled={exporting} onClick={()=>download(new Blob([JSON.stringify(bundle,null,2)],{type:'application/json'}),'Systematic_Review_Run.json')}>Download JSON run</button>
         <button disabled={exporting} onClick={()=>exportFile('export','Systematic_Review_Draft.docx')}>Export Word report</button>
         <button disabled={exporting} onClick={()=>exportFile('ledger','Canonical_Review_Ledger.json')}>Download canonical ledger</button>
         <button disabled={exporting||!retrievalCandidates} onClick={()=>exportFile('packets','Independent_Review_Packets.zip')}>Blank reviewer packets</button>
       </div><details><summary>Protocol and report fingerprints</summary><pre>{JSON.stringify(report.protocol,null,2)}</pre><p>Protocol SHA-256: {report.protocol_sha256}</p><p>Report SHA-256: {bundle.report_sha256}</p></details></div>
       <div className="slr-panel"><h3>Search coverage</h3>{report.searches.length===0&&<p>Explicit seed DOIs only; no database search.</p>}{report.searches.map((s,i)=><article key={i}><strong>{s.params['query.title']!==undefined?'Title: ':'Bibliographic: '}{s.params['query.title']??s.params['query.bibliographic']}</strong><p>{s.status} · {s.returned} returned / {s.reported_total??'unknown'} reported matches</p>{s.truncated&&<p className="slr-warning">Search capped; not exhaustive.</p>}</article>)}</div>
       <div className="slr-panel"><h3>Screening and retrieval ledger</h3><p>Independent full-text decisions: {counts.independently_included_studies}. Metadata rules are preliminary, not expert screening.</p>
       <label>Filter records<select value={filter} onChange={e=>F(e.target.value)}><option value="all">All records ({counts.unique_records})</option>{Object.entries(counts.by_terminal_state).filter(([,v])=>v).map(([s,v])=><option key={s} value={s}>{stateText(s)} ({v})</option>)}</select></label>
       {report.records.filter(r=>filter==='all'||r.status===filter).map(r=><article key={r.doi}><strong>{r.metadata?.title??r.doi}</strong><p><a href={'https://doi.org/'+encodeURI(r.doi)} target="_blank" rel="noreferrer">{r.doi}</a> · {r.metadata?.year??'Unknown year'}</p><span className="slr-tag">{stateText(r.status)}</span><p>{stateText(r.reason)}</p>{r.retrieval&&<details><summary>Retrieved source and fingerprint</summary><p>{r.retrieval.format} · {r.retrieval.candidate_passages} passages</p><p>{r.retrieval.source_url}</p><pre>{r.retrieval.source_sha256}</pre></details>}</article>)}</div>
       <div className="slr-panel"><h3>Evidence-grounded draft</h3><p>Model-supported claims are not human-verified findings. Citation recommendations do not change the original draft.</p>
       {!draft?.claims.length&&<p>No supported draft claims were generated. This is not evidence that no relevant information exists.</p>}
       {audit&&!audit.execution_complete&&<p className="slr-warning">Supplementary citation audit incomplete. Original evidence is retained.</p>}
       {draft?.claims.map((c,i)=>{const rec=audit?.claims?.find(x=>x.claim_index===i);return <article key={i}><small>{c.theme||'Findings'}</small><p className="slr-claim">{c.claim}</p>{rec&&<p>Supplementary citation recommendation: {rec.recommended_citations.join(', ')} · {stateText(rec.status)}</p>}
         {c.citations.map(id=>{const e=draft.sources[id];return <details key={id}><summary>{id} · {e.name} · {e.locator}</summary><p>{e.passage}</p><p>{e.doi} · {e.source_url}</p><pre>{e.passage_sha256}</pre>{e.candidate_quarantine?.length>0&&<p className="slr-warning">Instruction-like text flagged for inspection.</p>}</details>})}</article>})}
       {draft&&<details><summary>Rejected claims ({draft.rejected.length})</summary>{draft.rejected.map((c,i)=><p key={i}>{c.claim} — {c.reason}</p>)}</details>}
       </div>
     </>}
     {!!events.length&&<details className="slr-panel slr-log"><summary>Run activity ({events.length})</summary>{events.map((e,i)=><p key={i}><strong>{stageNames[e.stage]||e.stage}</strong> · {e.message}</p>)}</details>}
   </section>
 </section>;
}
