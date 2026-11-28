(function(){
  const map={
    '⌂':'home','✦':'sparkles','📚':'book','📖':'book','📜':'book','🤝':'users','👥':'users','👤':'user','🛡':'shield','🛡️':'shield','🪪':'idcard','🔐':'lock','🔒':'lock','🗄️':'database','📝':'edit','📋':'clipboard','☰':'menu','↪':'logout','✈️':'plane','🗺':'map','🧭':'compass','📍':'pin','☀':'sun','☀️':'sun','☁️':'cloud','🌤️':'cloud-sun','🌦':'cloud-rain','🌧':'cloud-rain','🌧️':'cloud-rain','⛈️':'cloud-lightning','⚡':'cloud-lightning','⚠':'alert','✓':'check','✕':'x','←':'arrow-left','→':'arrow-right','›':'arrow-right','♥':'heart','❤️':'heart','★':'star','⭐':'star','🎯':'target','💡':'lightbulb','🧠':'brain','🎒':'backpack','🏛':'building','🏛️':'building','🎫':'ticket','∞':'infinity'
  };
  const keys=Object.keys(map).sort((a,b)=>b.length-a.length);
  const re=new RegExp('(' + keys.map(s=>s.replace(/[.*+?^${}()|[\\]\\]/g,'\\$&')).join('|') + ')','g');
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT,{acceptNode(n){
    if(!n.nodeValue || !re.test(n.nodeValue)) return NodeFilter.FILTER_REJECT;
    re.lastIndex=0;
    const p=n.parentElement; if(!p || ['SCRIPT','STYLE','TEXTAREA','INPUT'].includes(p.tagName) || p.closest('.no-icon-replace')) return NodeFilter.FILTER_REJECT;
    return NodeFilter.FILTER_ACCEPT;
  }});
  const nodes=[]; while(walker.nextNode()) nodes.push(walker.currentNode);
  nodes.forEach(n=>{
    const frag=document.createDocumentFragment(); let last=0, m;
    re.lastIndex=0;
    while((m=re.exec(n.nodeValue))){
      if(m.index>last) frag.appendChild(document.createTextNode(n.nodeValue.slice(last,m.index)));
      const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
      svg.classList.add('ui-icon'); svg.setAttribute('aria-hidden','true'); svg.setAttribute('focusable','false');
      const use=document.createElementNS('http://www.w3.org/2000/svg','use'); use.setAttribute('href','/static/assets/icons/hdvia-icons.svg#'+map[m[0]]); svg.appendChild(use);
      frag.appendChild(svg); last=m.index+m[0].length;
    }
    if(last<n.nodeValue.length) frag.appendChild(document.createTextNode(n.nodeValue.slice(last)));
    n.parentNode.replaceChild(frag,n);
  });
})();
