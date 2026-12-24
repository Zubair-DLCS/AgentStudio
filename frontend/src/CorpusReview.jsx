import React,{useEffect,useState} from 'react';
const prefix='/api/research/corpus';
const key='agentstudio.corpus.session';
const headers={'Content-Type':'application/json'};
async function api(path,options={}){
 const r=await fetch(prefix+path,{...options,cache:'no-store'});
 const d=await r.json();if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Corpus operation failed');
 return d;
}
function getToken(){try{return sessionStorage.getItem(key)||'';}catch{return '';}}
function saveToken(t){try{if(t)sessionStorage.setItem(key,t);else sessionStorage.removeItem(key);}catch{}}
function download(value){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='agentstudio-corpus-audit.json';a.click();URL.revokeObjectURL(url);}
async function encode(file){const a=new Uint8Array(await file.arrayBuffer());let s='';for(let i=0;i<a.length;i+=8192)s+=String.fromCharCode(...a.subarray(i,i+8192));return btoa(s);}
const defaultSources=[{provider:'Crossref',query:'',pages:5},{provider:'Crossref title',query:'',pages:5}];
export default function CorpusReview({onEvidence}){
 const [token,T]=useState(getToken),[question,Q]=useState(''),[method,M]=useState('import'),[files,F]=useState([]),[source,S]=useState('');
 const [sources,SS]=useState(defaultSources),[providers,P]=useState(['Crossref','Crossref title','Europe PMC','DBLP','Semantic Scholar','OpenAlex','OpenAIRE']);
 const [lo,L]=useState(2000),[hi,H]=useState(new Date().getFullYear()),[consent,C]=useState(false),[busy,B]=useState(false),[error,E]=useState('');
 const [audit,A]=useState(null),[batch,R]=useState(null),[reasons,RS]=useState({}),[selected,SE]=useState([]);
 const [staged,ST]=useState({});
 const path=t=>'/'+t;
 useEffect(()=>{api('/config').then(x=>P(x.providers)).catch(()=>{});},[]);
 async function refresh(t){const [a,r]=await Promise.all([api(path(t)+'/audit'),api(path(t)+'/next?limit=20')]);A(a);R(r);Q(a.question||question);RS({});ST({});}
 useEffect(()=>{if(!token)return;B(true);refresh(token).catch(e=>E(e.message)).finally(()=>B(false));},[token]);
 async function create(){
  B(true);E('');
  try{
   let x;
   if(method==='import'){
    if(!files.length||files.length>10||files.reduce((n,f)=>n+f.size,0)>30000000)throw Error('Choose 1–10 CSV/RIS files totaling at most 30 MB.');
    const exports=await Promise.all(files.map(async f=>({fmt:f.name.toLowerCase().endsWith('.ris')?'ris':'csv',source:(source.trim()?source.trim()+' · ':'')+f.name,data_base64:await encode(f)})));
    x=await api('/import-many',{method:'POST',headers,body:JSON.stringify({question:question.trim(),exports})});
   }else{
    if(!consent)throw Error('Authorize external searches first.');
    x=await api('/collect',{method:'POST',headers,body:JSON.stringify({question:question.trim(),allow_external:true,sources:sources.map(s=>({...s,query:s.query.trim(),years:[Number(lo),Number(hi)],pages:Number(s.pages)}))})});
   }
   saveToken(x.token);T(x.token);
  }catch(e){E(e.message);}finally{B(false);}
 }
 function route(domain){
  const q=question.trim();
  const native=domain==='computing'?'DBLP':domain==='medicine'?'Europe PMC':'OpenAIRE';
  SS([{provider:'Crossref',query:q,pages:5},{provider:native,query:q,pages:5},{provider:'OpenAlex',query:q,pages:5},...(native==='OpenAIRE'?[]:[{provider:'OpenAIRE',query:q,pages:5}])]);
 }
 async function commit(){
  B(true);E('');
  try{
   for(const [id,label] of Object.entries(staged)){
    await api(path(token)+'/decision',{method:'POST',headers,body:JSON.stringify({record_id:id,label,reason:reasons[id].trim()})}); 
   }
   await refresh(token);
  }catch(e){E(e.message);try{await refresh(token);}catch{}}
  finally{B(false);}
 }
 async function remove(){if(!window.confirm('Delete this local corpus and its decisions?'))return;B(true);try{await api(path(token),{method:'DELETE'});saveToken('');T('');A(null);R(null);SE([]);E('');}catch(e){E(e.message);}finally{B(false);}}
 async function evidence(){B(true);E('');try{
   const protocol={protocol:'agentstudio-slr-protocol-v1',research_question:audit.question,queries:[],seed_dois:[],year_range:[1900,2100],eligible_types:['journal-article','proceedings-article','posted-content','preprint','book-chapter'],include_title_any:[],exclude_title_any:[],max_retrieval:selected.length,max_passages_per_paper:5,max_evidence_passages:24};
   const x=await api(path(token)+'/followup',{method:'POST',headers,body:JSON.stringify({record_ids:selected,protocol})});onEvidence({protocol:x.protocol,corpus:{token,record_ids:selected}});
  }catch(e){E(e.message);}finally{B(false);}}
 const manifest=audit?.manifest;
 return <section className="corpus-workspace">
  <div className="corpus-heading"><div><h2>Literature review · Corpus workspace</h2><p>Acquire the candidate corpus, screen with reviewer feedback, then verify licensed evidence. No automatic inclusion or exclusion.</p></div><span className="corpus-pill">Research prototype</span></div>
  {error&&<p role="alert" className="slr-warning">{error}</p>}
  {!token?<div className="corpus-card">
    <h3>1. Create a candidate corpus</h3>
    <fieldset disabled={busy}>
      <label>Corpus question<textarea value={question} onChange={e=>Q(e.target.value)} maxLength={1500}/></label>
      <label>Acquisition method<select value={method} onChange={e=>M(e.target.value)}><option value="import">Import complete database exports (recommended)</option><option value="live">Run bounded live database searches</option></select></label>
      {method==='import'?<><label>Database exports (CSV or RIS)<input type="file" accept=".csv,.ris" multiple onChange={e=>F(Array.from(e.target.files||[]))}/></label><label>Source description (optional)<input value={source} onChange={e=>S(e.target.value)} placeholder="e.g. Scopus search 24 Dec 2026"/></label><p>For CSV include Title and/or Abstract, and DOI if available. Use authorized exports only. DOI-less records are retained.</p></>:<>
        <div className="corpus-inline"><label>From year<input type="number" min="1900" max="2100" value={lo} onChange={e=>L(e.target.value)}/></label><label>To year<input type="number" min="1900" max="2100" value={hi} onChange={e=>H(e.target.value)}/></label></div>
        <div className="corpus-inline"><button type="button" onClick={()=>route('computing')}>Computing sources</button><button type="button" onClick={()=>route('medicine')}>Biomedical sources</button><button type="button" onClick={()=>route('general')}>General sources</button></div>
        <p>Review and edit the database-specific queries. Use broad topic synonyms in separate lanes; do not assume a bounded search is exhaustive.</p>
        {sources.map((s,i)=><div key={i} className="corpus-source"><label>Database {i+1}<select value={s.provider} onChange={e=>SS(a=>a.map((x,j)=>j===i?{...x,provider:e.target.value}:x))}>{providers.map(p=><option key={p}>{p}</option>)}</select></label><label>Query {i+1}<input value={s.query} maxLength={500} onChange={e=>SS(a=>a.map((x,j)=>j===i?{...x,query:e.target.value}:x))}/></label><label>Pages {i+1}<input type="number" min="1" max={s.provider==='Semantic Scholar'?10:20} value={s.pages} onChange={e=>SS(a=>a.map((x,j)=>j===i?{...x,pages:e.target.value}:x))}/></label><button type="button" disabled={sources.length===1} onClick={()=>SS(a=>a.filter((_,j)=>i!==j))}>Remove</button></div>)}
        <button type="button" disabled={sources.length>=8} onClick={()=>SS(a=>[...a,{provider:'Crossref',query:'',pages:5}])}>Add search lane</button>
        <label className="slr-consent"><input type="checkbox" checked={consent} onChange={e=>C(e.target.checked)}/>I authorize sending these queries to the selected academic services. No manuscript or reviewer labels will be sent.</label>
      </>}
      <button type="button" disabled={busy||question.trim().length<5||(method==='import'?!files.length:!consent||sources.some(s=>s.query.trim().length<3))} onClick={create}>{busy?'Acquiring corpus…':'Create corpus'}</button>
    </fieldset>
  </div>:!manifest?<div className="corpus-card"><p role="status">Loading saved corpus…</p>{!busy&&<button onClick={()=>{saveToken('');T('');E('');}}>Disconnect saved corpus</button>}</div>:<>
    <div className="corpus-card"><h3>2. Screen the candidate corpus</h3><p>{audit.question}</p>
      <div className="corpus-metrics"><div><strong>{manifest.unique_records}</strong><span>Unique candidates</span></div><div><strong>{batch?.reviewed??0}</strong><span>Reviewed</span></div><div><strong>{manifest.missing_abstract??'—'}</strong><span>Missing abstracts</span></div><div><strong>{manifest.missing_doi??'—'}</strong><span>Missing DOI</span></div></div>
      <p role="status">{batch?.remaining??0} remaining. Ranking is advisory; every unreviewed record remains in the corpus.</p>
      {manifest.acquisition&&<p className="slr-warning">{manifest.acquisition.execution_complete?'Provider requests completed':'Partial provider failure'} · {manifest.acquisition.all_sources_exhausted?'Declared queries exhausted':'Coverage limited by errors or budget'}. Global coverage is not verified.</p>}
      <details><summary>Corpus provenance and acquisition log</summary><pre>{JSON.stringify(manifest,null,2)}</pre></details>
      <div className="corpus-inline"><button disabled={busy} onClick={()=>download(audit)}>Export audit JSON</button><button disabled={busy} onClick={remove}>Delete corpus</button></div>
    </div>
    <div className="corpus-card"><h3>Ranked screening queue</h3><p>Read each record, select a decision and write a reason. Submit the batch to update the adaptive ranking.</p>
      {batch?.records?.map(r=><article key={r.id} className="corpus-record"><h4>{r.title||'Untitled record'}</h4><p>{r.doi||'No DOI recorded'} · Record {r.id}</p><p className="corpus-abstract">{r.abstract||'Abstract unavailable. Inspect the original record before deciding.'}</p><label>Decision for record {r.id}<select value={staged[r.id]??''} disabled={busy} onChange={e=>ST(old=>{const next={...old};if(e.target.value==='')delete next[r.id];else next[r.id]=Number(e.target.value);return next;})}><option value="">Defer / unreviewed</option><option value="1">Potentially relevant</option><option value="0">Exclude at title/abstract stage</option></select></label><label>Reason for record {r.id}<input maxLength={1000} value={reasons[r.id]||''} disabled={busy} onChange={e=>RS(x=>({...x,[r.id]:e.target.value}))}/></label></article>)}
      <button disabled={busy||!Object.keys(staged).length||Object.keys(staged).some(id=>!(reasons[id]||'').trim())} onClick={commit}>{busy?'Updating…':'Submit screening decisions'}</button>
    </div>
    <div className="corpus-card"><h3>3. Verify full text and evidence</h3><p>Choose up to 20 positively screened DOI records. The evidence workflow independently checks identity, licensing, eligibility and provenance; selection is not final inclusion.</p>
      {audit.positive_records?.map(r=><label className="slr-consent" key={r.id}><input type="checkbox" disabled={!r.doi||busy||(!selected.includes(r.id)&&selected.length>=20)} checked={selected.includes(r.id)} onChange={e=>SE(a=>e.target.checked?[...a,r.id]:a.filter(x=>x!==r.id))}/>{r.title||r.id} {r.doi?'':'(DOI required; manual follow-up)'}</label>)}
      <button disabled={busy||!selected.length} onClick={evidence}>Continue to evidence verification ({selected.length})</button>
    </div>
  </>}
 </section>;
}
