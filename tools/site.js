/* 网站外壳的脚本（jlaw_daily_report.py 原样放进 <script>）。 */
/* 每个分页最上面的「本页目录」：按 h3 标题自动生成，点了跳到那一段 */
document.querySelectorAll('.panel').forEach(function(p){var hs=p.querySelectorAll('h3');if(hs.length<4)return;
var nav=document.createElement('div');nav.className='toc';
hs.forEach(function(h,i){if(h.closest('details'))return;var t=h.textContent.trim().replace(/^[^\w\u4e00-\u9fff]+/,'').replace(/^\d+ *· */,'').replace(/^[^\w\u4e00-\u9fff]+/,'').split(/[（(：:]/)[0].replace(/ *·.*$/,'').replace(/ 详情.*$/,'').slice(0,18);if(!t)return;
h.id=h.id||(p.id+'-h'+i);var a=document.createElement('a');a.href='#'+h.id;a.textContent=t;
a.addEventListener('click',function(e){e.preventDefault();h.scrollIntoView({behavior:'smooth',block:'start'});});nav.appendChild(a);});
if(nav.children.length>=3){var k=p.querySelector('.kpis');p.insertBefore(nav,k?k.nextSibling:p.firstChild);}});
/* 表格：≥6 栏的算宽表（手机上可以横向滑、第一栏固定）；「行业」那一栏在手机上收起来 */
document.querySelectorAll('.panel table').forEach(function(t){var r=t.rows[0];if(!r)return;if(r.cells.length>=6){t.classList.add('wide');var pp=t.parentNode;if(!(pp.classList.contains('tw')||/overflow-x/.test(pp.getAttribute('style')||''))){var w=document.createElement('div');w.className='tw';pp.insertBefore(w,t);w.appendChild(t);}}
for(var i=0;i<r.cells.length;i++){if(r.cells[i].textContent.trim()==='行业'&&r.cells.length>=6){for(var j=0;j<t.rows.length;j++){var c=t.rows[j].cells[i];if(c&&t.rows[j].cells.length===r.cells.length)c.classList.add('c-ind');}}}});
/* 小分页那一排固定在灯号 + 大分页下面（高度会随画面宽度变，所以用 JS 量） */
(function(){var bar=document.getElementById('nav'),w=document.getElementById('subwrap');
function fit(){w.style.top=bar.offsetHeight+'px';document.querySelectorAll('.panel h3').forEach(function(h){h.style.scrollMarginTop=(bar.offsetHeight+w.offsetHeight+8)+'px';});
document.querySelectorAll('.subs').forEach(function(s){s.classList.toggle('more',s.scrollWidth-s.scrollLeft-s.clientWidth>6);});}
fit();window.addEventListener('resize',fit);document.querySelectorAll('.tab,.stab').forEach(function(x){x.addEventListener('click',function(){setTimeout(fit,0);});});
document.querySelectorAll('.subs').forEach(function(s){s.addEventListener('scroll',fit,{passive:true});});window.__fit=fit;})();
(function(){var b=document.getElementById('totop');window.addEventListener('scroll',function(){b.style.display=window.scrollY>200?'block':'none';},{passive:true});
b.addEventListener('click',function(){window.scrollTo({top:0,behavior:'smooth'});});})();
var tabs=document.querySelectorAll('.tab'),subs=document.querySelectorAll('.stab'),last={};
function show(id){var b=document.getElementById(id);if(!b)return;var g=b.dataset.group||'';
document.querySelectorAll('.panel').forEach(function(p){p.classList.toggle('on',p.id===b.getAttribute('aria-controls'));});
subs.forEach(function(x){if(x.dataset.group===g)x.setAttribute('aria-selected',x.id===id);});
tabs.forEach(function(t){t.setAttribute('aria-selected',t.id==='g-'+g);});
document.querySelectorAll('.subs').forEach(function(x){x.classList.toggle('on',x.id==='s-'+g);});
var r=b.parentNode;r.scrollLeft=b.offsetLeft-r.clientWidth/2+b.offsetWidth/2;if(window.__fit)window.__fit();
last[g]=id;try{localStorage.setItem('jlaw-tab2',id);}catch(e){}window.scrollTo(0,0);}
tabs.forEach(function(t){t.addEventListener('click',function(){show(last[t.id.slice(2)]||'t-'+t.dataset.first);});});
subs.forEach(function(x){x.addEventListener('click',function(){show(x.id);});});
(function(){var u=document.getElementById('upd');if(!u)return;var g=+u.dataset.gen,st=+u.dataset.stale,n=Date.now();
var m=Math.round((n-g)/60000),txt=m<60?m+' 分钟前':m<2880?Math.round(m/60)+' 小时前':Math.round(m/1440)+' 天前';
document.getElementById('ago').textContent='，'+txt;
/* 已过「下次更新」3 小时才提示；20 小时内刚更新过就一定不提示（2026-12-04：早跑的那天曾误报） */
if(st&&n>st&&(n-g)>20*3600000&&location.pathname.indexOf("/archive/")<0){var w=document.createElement('b');w.style.cssText='color:#fff;background:#C62828;padding:1px 6px;border-radius:4px;margin-left:6px;';
w.textContent='⚠ 已过预定更新时间，可能更新失败';u.appendChild(w);}})();
try{var s=localStorage.getItem('jlaw-tab2');if(s&&document.getElementById(s))show(s);}catch(e){}
/* 手机 App（加到主画面）：没有浏览器的刷新键，所以有「↻ 刷新」按钮；离开超过 30 分钟再打开就自动载入最新一份 */
(function(){var r=document.getElementById('reload'),t0=Date.now();if(r)r.addEventListener('click',function(){location.reload();});
document.addEventListener('visibilitychange',function(){if(document.visibilityState==='visible'&&Date.now()-t0>30*60000)location.reload();});})();
