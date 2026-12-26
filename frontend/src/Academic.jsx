import React,{useState} from 'react';
import './academic.css';
import {references} from './citations';

async function request(path,payload){
 const r=await fetch('/api/academic/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
 if(!r.ok){let detail;try{detail=(await r.json()).detail}catch{}throw new Error(typeof detail==='string'?detail:'Request failed. Please try again.');}
 return r.json();
}
function encode(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve({name:file.name,content:String(reader.result).split(',')[1]});reader.onerror=()=>reject(new Error('Unable to read file'));reader.readAsDataURL(file);});}
function download(data,name){const url=URL.createObjectURL(new Blob([typeof data==='string'?data:JSON.stringify(data,null,2)],{type:typeof data==='string'?'text/plain;charset=utf-8':'application/json'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
export default function Academic(){
 const [tab,setTab]=useState('analyse'),[files,setFiles]=useState([]),[objective,setObjective]=useState(''),[topic,setTopic]=useState(''),[consent,setConsent]=useState(false),[semantic,setSemantic]=useState(false),[limit,setLimit]=useState(10),[busy,setBusy]=useState(false),[analysis,setAnalysis]=useState(null),[discovery,setDiscovery]=useState(null),[error,setError]=useState(''),[ocr,setOcr]=useState(false),[draft,setDraft]=useState(false),[modelConsent,setModelConsent]=useState(false);
 const [yearFrom,setYearFrom]=useState(''),[yearTo,setYearTo]=useState('');
 async function handle(e){
  e.preventDefault();setError('');setBusy(true);
  try{
   if(tab==='analyse'){
    setAnalysis(null);
    if(!files.length||files.length>5||files.some(f=>f.size>5000000||!f.size))throw new Error('Select 1–5 documents, each no larger than 5 MB.');
    setAnalysis(await request('analyze',{files:await Promise.all(files.map(encode)),objective,ocr,generate_synthesis:draft,allow_model_evidence:modelConsent}));
   }else{
    setDiscovery(null);
    setDiscovery(await request('discover',{topic,limit,semantic,allow_external:consent,year_from:yearFrom?Number(yearFrom):null,year_to:yearTo?Number(yearTo):null}));
   }
  }catch(e){setError(e.message)}finally{setBusy(false);}
 }
 const result=tab==='analyse'?analysis:discovery;
 return <section className="academic">
  <div className="academic-banner"><div><span className="academic-eyebrow">RESEARCH WORKSPACE</span><h2>Academic Pro</h2><p>Explore literature and extract evidence from scholarly documents.</p></div><span className="academic-label">Experimental · Human verification required</span></div>
  <div className="academic-tabs" role="tablist" aria-label="Academic modules">
   <button role="tab" aria-selected={tab==='analyse'} disabled={busy} onClick={()=>{setTab('analyse');setError('')}}>Literature Analyser</button>
   <button role="tab" aria-selected={tab==='discover'} disabled={busy} onClick={()=>{setTab('discover');setError('')}}>Literature Explorer</button>
  </div>
  <div className="academic-grid">
   <form className="academic-panel academic-input" onSubmit={handle}>
    {tab==='analyse'?<>
      <h3>Analyse your papers</h3>
      <label className="academic-upload">Upload papers<input aria-label="Upload papers" type="file" accept=".pdf,.docx,.txt" multiple disabled={busy} onChange={e=>{setFiles(Array.from(e.target.files));setAnalysis(null);setModelConsent(false)}}/><small>PDF, DOCX or TXT · Up to 5 files, 5 MB each</small></label>
      {files.length>0&&<ul className="academic-files">{files.map((f,i)=><li key={i}>{f.name} <small>{Math.ceil(f.size/1024)} KB</small></li>)}</ul>}
      <label>Analysis focus (optional)<textarea value={objective} maxLength={1000} disabled={busy} onChange={e=>{setObjective(e.target.value);setModelConsent(false)}} placeholder="What would you like to focus on?"/></label>
      <label className="academic-check"><input type="checkbox" checked={ocr} disabled={busy} onChange={e=>setOcr(e.target.checked)}/> Attempt local English OCR on up to five empty PDF pages per file</label>
      <label className="academic-check"><input type="checkbox" checked={draft} disabled={busy} onChange={e=>{setDraft(e.target.checked);setModelConsent(false)}}/> Generate a model-audited research summary or answer to the analysis focus</label>
      {draft&&<label className="academic-check"><input type="checkbox" checked={modelConsent} disabled={busy} onChange={e=>setModelConsent(e.target.checked)}/> I authorize sending selected excerpts and my focus to the configured model provider (which may be external).</label>}
      <p className="academic-small">Extraction is local by default. Optional synthesis sends only selected excerpts and the focus to the configured provider. OCR may contain recognition errors; OCR excerpts are not used for model synthesis.</p>
      <button type="submit" disabled={busy||!files.length||(draft&&!modelConsent)}>{busy?'Analysing…':'Analyse documents'}</button>
    </>:<>
      <h3>Find relevant literature</h3>
      <label>Research topic<textarea value={topic} maxLength={500} disabled={busy} onChange={e=>{setTopic(e.target.value);setConsent(false)}} placeholder="Describe your research topic or question"/></label>
      <label>Maximum results<select value={limit} disabled={busy} onChange={e=>setLimit(Number(e.target.value))}>{[5,10,15,25].map(v=><option key={v}>{v}</option>)}</select></label>
      <div className="academic-years"><label>From year (optional)<input type="number" min="1800" max="2100" value={yearFrom} disabled={busy} onChange={e=>{setYearFrom(e.target.value);setConsent(false)}}/></label><label>To year (optional)<input type="number" min="1800" max="2100" value={yearTo} disabled={busy} onChange={e=>{setYearTo(e.target.value);setConsent(false)}}/></label></div>
      <label className="academic-check"><input type="checkbox" checked={semantic} disabled={busy} onChange={e=>setSemantic(e.target.checked)}/> Use local Hugging Face semantic ranking if configured</label>
      <label className="academic-check"><input type="checkbox" checked={consent} disabled={busy} onChange={e=>setConsent(e.target.checked)}/> I authorize sending this topic to the configured scholarly databases.</label>
      <p className="academic-small">Crossref, Europe PMC and OpenAlex when configured. No undisclosed subscription access.</p>
      <button type="submit" disabled={busy||!consent||topic.trim().length<3}>{busy?'Searching and verifying…':'Search literature'}</button>
    </>}
    {error&&<p className="academic-error" role="alert">{error}</p>}
   </form>
   <div className="academic-results" aria-live="polite">
    {!result&&<div className="academic-empty"><h3>{busy?'Working on your request…':tab==='analyse'?'Your evidence report':'Your literature results'}</h3><p>{busy?'Please wait while documents or metadata are processed.':tab==='analyse'?'Upload a paper to inspect objectives, methods, findings and limitations.':'Enter a research topic to search and rank verified DOI records.'}</p></div>}
    {tab==='analyse'&&analysis&&<>
     <div className="academic-result-heading"><h3>{analysis.unique_documents} unique document{analysis.unique_documents===1?'':'s'}</h3><button onClick={()=>download(analysis,'AgentStudio_evidence.json')}>Export evidence JSON</button></div>
     <p className="academic-notice">{analysis.notice}</p>
     {analysis.synthesis&&<div className="academic-panel"><h3>Evidence-grounded draft</h3><p className="academic-small">{analysis.synthesis.status.replaceAll('_',' ')} · {analysis.synthesis.notice}</p>
       {(analysis.synthesis.claims||[]).map((claim,i)=><article className="academic-claim" key={i}><strong>{claim.theme}</strong><p>{claim.claim}</p>{claim.citations.map(id=>{const src=analysis.synthesis.sources[id];return src&&<details key={id}><summary>{id} · {analysis.documents.find(d=>d.sha256===src.sha256)?.name||src.name} · {src.locator}</summary><blockquote><p>{src.passage}</p><small>Source hash {src.sha256.slice(0,12)}… · passage hash {src.passage_sha256.slice(0,12)}…</small></blockquote></details>})}</article>)}
       {(analysis.synthesis.rejected||[]).length>0&&<p className="academic-small">{analysis.synthesis.rejected.length} draft claims were rejected by the audit.</p>}
     </div>}
     {analysis.documents.map(d=><div className="academic-panel" key={d.sha256}><h3>{d.name}</h3><p className="academic-small">{d.status.replaceAll('_',' ')} · {d.units??0} extraction units · {d.empty_units??0} empty · {d.quarantined_passages??0} suspicious excerpts withheld</p>
      {d.notice&&<p>{d.notice}</p>}{d.ocr_status&&d.ocr_status!=='not_requested'&&<p className="academic-small">OCR: {d.ocr_status.replaceAll('_',' ')} · {d.ocr_pages} pages recovered; verify against the original PDF.</p>}
      {Object.entries(d.categories).map(([category,items])=><div className="academic-category" key={category}><h4>{category}</h4>{!items.length?<p className="academic-small">No candidate excerpt identified.</p>:items.map((item,i)=><blockquote key={i}><p>{item.excerpt}</p><small>{item.locator} · {item.section} · excerpt hash {item.passage_sha256.slice(0,12)}…</small></blockquote>)}</div>)}
      <details><summary>Document SHA-256</summary><code>{d.sha256}</code></details></div>)}
     {analysis.unique_documents>1&&<div className="academic-panel"><h3>Evidence coverage matrix</h3><p className="academic-small">Counts are extracted candidate passages, not measurements of study quality or agreement.</p><div className="academic-table"><table><thead><tr><th>Category</th>{analysis.documents.map(d=><th key={d.sha256}>{d.name}</th>)}</tr></thead><tbody>{Object.entries(analysis.matrix).map(([k,v])=><tr key={k}><th>{k}</th>{v.map(x=><td key={x.sha256}>{x.evidence_count}</td>)}</tr>)}</tbody></table></div></div>}
    </>}
    {tab==='discover'&&discovery&&<>
     <div className="academic-result-heading"><h3>{discovery.papers.length} verified DOI results</h3><div className="academic-exports"><button onClick={()=>download(discovery,'AgentStudio_discovery.json')}>Export search JSON</button><button disabled={!discovery.papers.length} onClick={()=>download(references(discovery.papers,'ris'),'AgentStudio_references.ris')}>Export RIS</button><button disabled={!discovery.papers.length} onClick={()=>download(references(discovery.papers,'bib'),'AgentStudio_references.bib')}>Export BibTeX</button></div></div>
     <p className="academic-notice">{discovery.notice}</p>
     <div className="academic-stats"><span>{discovery.candidate_count} candidates</span><span>{discovery.ranking_mode.replaceAll('_',' ')}</span><span>{discovery.execution_complete?'Recorded calls complete':'Partial execution'}</span></div>
     {discovery.ranking_mode==='lexical_fallback'&&<p className="academic-error">Semantic model unavailable; lexical ranking used instead.</p>}
     {discovery.papers.map((p,i)=><article className="academic-paper" key={p.doi}><span className="academic-number">{i+1}</span><div><h3><a href={p.url} target="_blank" rel="noopener noreferrer">{p.title}</a></h3><p>{(p.authors||[]).filter(Boolean).slice(0,5).join(', ')||'Authors unavailable'} · {p.year??'Year unavailable'} · {p.publication_type||'Type unavailable'}</p><p className="academic-small">DOI: {p.doi} · Exact registry: {p.source} · Lexical overlap: {Math.round(p.lexical_overlap*100)}%{p.semantic_similarity!==null?' · Semantic similarity: '+p.semantic_similarity:''}</p>{p.abstract&&<details><summary>Provider abstract (not verified full text)</summary><p>{p.abstract}</p></details>}<p className="academic-small">Discovered via {Array.from(new Set(p.origins.map(x=>x.provider))).join(', ')}</p></div></article>)}
     <div className="academic-panel"><h3>Search audit</h3>{discovery.searches.map((s,i)=><p key={i}>{s.provider} · {s.status} · {s.returned??0} returned{s.http_status?' · HTTP '+s.http_status:''}</p>)}<p>{discovery.verification_failures.length} registry verification failures. Failed identities are excluded. {discovery.filter_exclusions?.length||0} excluded by verified year filter.</p><details><summary>Details and exclusions</summary><pre>{JSON.stringify({searches:discovery.searches,verification_failures:discovery.verification_failures,filter_exclusions:discovery.filter_exclusions},null,2)}</pre></details></div>
    </>}
   </div>
  </div>
 </section>
}
