// Export only registry-verified returned metadata. No guessed author fields or venues.
const line = v => String(v??'').replace(/[\r\n\t\x00-\x1f\x7f]/g,' ').trim();
const bib = v => line(v).replace(/[\\{}%&#_$^~]/g,c=>({
 '\\':'\\textbackslash{}','{':'\\{','}':'\\}','%':'\\%','&':'\\&','#':'\\#','_':'\\_','$':'\\$','^':'\\textasciicircum{}','~':'\\textasciitilde{}'
}[c]));
export function references(papers,format){
 return papers.map((p,i)=>{
  const doi=line(p.doi), title=line(p.title), authors=(p.authors||[]).map(line).filter(Boolean);
  const year=Number.isInteger(p.year)?String(p.year):'';
  const url='https://doi.org/'+doi;
  if(format==='ris'){
   const kind={'journal-article':'JOUR','proceedings-article':'CPAPER','book':'BOOK','book-chapter':'CHAP'}[p.publication_type]||'GEN';
   return ['TY  - '+kind,'TI  - '+title,...authors.map(a=>'AU  - '+a),...(year?['PY  - '+year]:[]),'DO  - '+doi,'UR  - '+url,'ER  - '].join('\r\n');
  }
  const kind={'journal-article':'article','proceedings-article':'inproceedings','book':'book','book-chapter':'incollection'}[p.publication_type]||'misc';
  const fields=[['title','{'+bib(title)+'}'],...(authors.length?[['author',authors.map(a=>'{'+bib(a)+'}').join(' and ')]]:[]),...(year?[['year',year]]:[]),['doi',bib(doi)],['url',bib(url)]];
  return '@'+kind+'{agentstudio'+(i+1)+',\n'+fields.map(([k,v])=>'  '+k+' = {'+v+'}').join(',\n')+'\n}';
 }).join(format==='ris'?'\r\n\r\n':'\n\n')+'\n';
}
