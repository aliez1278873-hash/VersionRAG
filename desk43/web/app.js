"use strict";
const $ = selector => document.querySelector(selector);
const node = (tag, cls="", value="") => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  n.textContent = value;
  return n;
};
const icons = {
  help:"M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M9 9a3 3 0 1 1 4.5 2.6Q12 12.5 12 14 M12 17h.01",
  search:"M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0M16 16l5 5",
  auto:"M10 3l2.3 7L19 12l-6.7 2L10 21l-2-7-6-2 6-2zM19 2v5m-2.5-2.5h5M19 17v4m-2-2h4",
  x:"M6 6l12 12M18 6 6 18", plus:"M5 12h14M12 5v14",
  retry:"M20 10a8 8 0 0 0-14-4L3 9m0-5v5h5M4 14a8 8 0 0 0 14 4l3-3m0 5v-5h-5",
  book:"M3 4h5q4 0 4 3 0-3 4-3h5v15h-5q-4 0-4 2-1-2-4-2H3zM12 7v14",
  file:"M14 2H5v20h14V7zM14 2v6h5M9 12h6m-6 4h4",
  copy:"M9 8h11v13H9zM15 5V3H4v13h2",external:"M14 3h7v7M21 3 10 14m0-10H4v16h16v-6",
  right:"m9 6 6 6-6 6",left:"m15 6-6 6 6 6",arrow:"M5 19 19 5M6 5h13v13",
  shield:"M12 2 4 5v6q0 7 8 11 8-4 8-11V5zM8.5 11.5l2.5 2.5 5-5",
  yes:"M3 10h4v11H3zM7 11q4-3 5-9 4 0 2 7h5q3 0 2 4l-2 7-1 1H7",
  no:"M3 14h4V3H3zM7 13q4 3 5 9 4 0 2-7h5q3 0 2-4l-2-7-1-1H7",
  warn:"M12 3 2 21h20zM12 9v5m0 3h.01",check:"m5 12 4 4 10-10",
  migrate:"m16 3 5 5-5 5M21 8H4m4 4-5 5 5 5M3 17h17",
  code:"m7 7-5 5 5 5M17 7l5 5-5 5M14 4l-4 16",
  compare:"M5 3v18M19 3v18M3 6h6v5H3zM15 13h6v5h-6z",
  list:"M9 6h12M9 12h12M9 18h12M3 6h1M3 12h1M3 18h1",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 24 24");
  svg.setAttribute("aria-hidden","true");
  const path = document.createElementNS(svg.namespaceURI,"path");
  path.setAttribute("d",icons[name]);
  svg.append(path);
  return svg;
}
document.querySelectorAll("[data-icon]").forEach(n=>n.prepend(icon(n.dataset.icon)));
const q=$("#q"), editor=$("#editor"), reader=$("#reader"), narrow=matchMedia("(max-width: 850px)");
const examples = [
  ["版本迁移","migrate","V1 升级到 V2，dict 改成什么？"],
  ["配置对比","compare",'Pydantic V2 中，extra="forbid" 和 extra="allow" 对多余字段的处理有何区别？'],
  ["多条件查证","list","Pydantic V2 中，model_dump() 如何排除 None 但不要把等于默认值 3 的字段排除，并按别名导出？"],
  ["校验器用法","code","Moving from Pydantic V1 to V2, what replaces @validator? Does it still accept each_item for a list?"],
  ["回迁配置","migrate","V2 项目迁回 V1，str_to_upper 的旧配置叫什么？"],
  ["行为差异","compare","Compare V1 and V2 Pydantic dataclasses. At what point relative to validation does __post_init__ run by default?"],
  ["组合选项","list","My Invoice class runs on Pydantic V2. how do I output by alias and exclude None in model_dump, with a guarantee that the options never interact?"],
  ["序列化","code","I am using Pydantic 1.10.15. How does it encode a timedelta in JSON by default? Is there a built-in alternative for ISO 8601?"]
];
let group=0;
function populate(){
  $("#list").replaceChildren();
  for (const [title, symbol,question] of examples.slice(group,group+4)){
    const btn=node("button","sample"), body=node("div"), art=node("span","art");
    art.append(icon(symbol));
    body.append(node("b","",title),node("span","",question));
    btn.append(art,body,icon("arrow"));
    btn.onclick=()=>{q.value=question; edit(); q.focus();};
    $("#list").append(btn);
  }
}
$("#shuffle").onclick=()=>{group=group?0:4; populate();};
populate();
$("#guide").onclick=()=>$("#help").showModal();
document.querySelectorAll("[data-close]").forEach(btn=>btn.onclick=()=>btn.closest("dialog").close());

const names={answer:"完整回答",mapping:"仅名称映射",partial:"部分回答",clarify:"需要澄清",
  unsupported:"版本未收录",out_of_scope:"超出范围",incomplete:"证据不完整",
  no_evidence:"未找到证据",reference:"待查证",error:"服务异常",
  fact:"已核实 · 文档规则",definition:"已核实 · 原文定义",verified:"窗口原文核实"};
function badge(status,ok,label){
  const el=node("span",ok?"badge ok":"badge gap",label||names[status]||status);
  if(ok) el.prepend(icon("check"));
  return el;
}
function routeText(route){
  const {kind,snapshots,source,target,versions}=route;
  if(source && target) return snapshots[source]+" → "+snapshots[target];
  if(kind==="compare") return versions.map(v=>snapshots[v]).join(" 与 ")+" 对比";
  return target?snapshots[target]:"";
}
let current=null, lastChip=null, position=0;
const citations=()=>document.querySelectorAll(".cite");
function showSource(n,chip,open=true){
  const src=current.sources[n-1];
  if(!src) return;
  position=n;
  if(!chip) chip=Array.from(citations()).find(c=>+c.dataset.n===n);
  lastChip=chip;
  citations().forEach(c=>c.setAttribute("aria-pressed",String(c===chip)));
  $("#prev").disabled=n===1;
  $("#next").disabled=n===current.sources.length;
  $("#index").textContent=n+" / "+current.sources.length;
  const pending=chip.closest("article").dataset.status==="reference";
  $("#location").replaceChildren(
    node("b","tag",src.tag),node("code","path",src.path),
    node("span","range",(pending?"待查证材料":"引文")+" ["+n+"] · L"+src.start+"–"+src.end)
  );
  $("#remote").href=src.url;
  const lines=$("#lines");
  lines.replaceChildren();
  src.lines.forEach((text,i)=>{
    const m=src.first+i, line=node("div",m>=src.start&&m<=src.end?"hit":"");
    line.append(node("span","lno",m),node("code","",text));
    lines.append(line);
  });
  $("#copy").replaceChildren(icon("copy"),"复制引文");
  if(open && narrow.matches){
    document.body.classList.add("reading");
    reader.setAttribute("role","dialog");
    reader.setAttribute("aria-modal","true");
    $("header").inert=true;
    for (const n of [editor,$("#result>.bar"),$(".answers")]) n.inert=true;
    $("#close").focus({preventScroll:true});
  }
  const first=lines.querySelector(".hit");
  if(first) lines.scrollTop=Math.max(0,first.offsetTop-52);
  if(open && !narrow.matches && reader.getBoundingClientRect().top>innerHeight*.6)
    reader.scrollIntoView({block:"start"});
}
function hideReader(){
  if(!document.body.classList.contains("reading"))return;
  document.body.classList.remove("reading");
  reader.removeAttribute("role");
  reader.removeAttribute("aria-modal");
  for(const n of [$("header"),editor,$("#result>.bar"),$(".answers")]) n.inert=false;
  lastChip?.focus();
}
$("#close").onclick=hideReader;
document.addEventListener("keydown",e=>{if(e.key==="Escape") hideReader();});
narrow.onchange=hideReader;
$("#prev").onclick=()=>showSource(position-1);
$("#next").onclick=()=>showSource(position+1);
$("#copy").onclick=async()=>{
  const src=current.sources[position-1];
  try {
    await navigator.clipboard.writeText(src.tag+" · "+src.path+" L"+src.start+"–"+src.end+"\n"+src.text+"\n"+src.url);
    if(current?.sources[position-1]===src) $("#copy").replaceChildren(icon("check"),"已复制");
  } catch { $("#copy").textContent="请手动选取原文复制"; }
};
function renderPart(p,i){
  const el=node("article");
  el.dataset.part=i;
  el.dataset.status=p.status;
  const title=node("div","partTitle");
  title.append(badge(p.status,["verified","definition","mapping","fact"].includes(p.status)));
  if(p.scope && current.route.kind==="compare")title.append(node("b","", "V"+p.scope));
  const label=p.kind==="rename" || p.aspect==="逐项核实"?p.subject:p.aspect;
  if(label && label!=="具体要求" && !p.statement.includes(label))title.append(node("strong","",label));
  el.append(title,node("p","statement",p.statement));
  const links=node("div","links");
  for(const n of p.refs){
    const s=current.sources[n-1],btn=node("button","cite");
    btn.dataset.n=n;
    btn.append(icon("file"),"["+n+"] "+s.path.split("/").pop()+" · L"+s.start+"–"+s.end);
    btn.onclick=()=>showSource(n,btn);
    links.append(btn);
  }
  if(p.refs.length)el.append(links);
  return el;
}
function render(d){
  current=d;
  document.body.classList.add("hasResult");
  $("#result").hidden=false;
  $("#vote").hidden=false; $("#saved").hidden=true;
  const top=node("div","route"), desc=routeText(d.route);
  top.append(badge(d.action,d.complete),node("strong","","Pydantic "+desc));
  $("#summary").replaceChildren(top,node("p","notice",d.route.notice));
  if(!d.requests.length){
    const adjust=node("button","adjust","修改问题或版本");
    adjust.onclick=()=>q.focus();
    $("#summary").append(adjust);
  }
  $("#requests").replaceChildren();
  for(const r of d.requests){
    const block=node("section","request");
    block.dataset.request=r.id;
    const head=node("div","clause");
    head.append(node("span","num",r.id),node("h3","",r.clause),node("span",r.complete?"done":"open",r.complete?"已完成":"未完成"));
    if(r.context)block.append(node("p","context",r.context));
    block.append(head);
    for(const i of r.parts)block.append(renderPart(d.parts[i-1],i));
    $("#requests").append(block);
  }
  $("#notes").replaceChildren(...d.notes.map(t=>node("p","",t)));
  $("#original").textContent=d.visible;
  $("details").open=false;
  reader.hidden=!d.sources.length;
  $(".split").classList.toggle("solo",reader.hidden);
  if(d.sources.length)showSource(1,null,false);
  if(d.model_error)error("模型未能完成推理。请检查本机可用内存和模型文件后重试。已保留本次文档核查结果。");
  $("#heading").focus({preventScroll:true});
  window.scrollTo(0,0);
}

let revision=0, inflight=false, reasons=[];
function health(text,ok=false){
  $("#health").textContent=text;
  $("#health").classList.toggle("online",ok);
}
async function api(endpoint, body){
  let res,data;
  try {
    res=await fetch("/api/"+endpoint,body?{
      method:"POST",headers:{"Content-Type":"application/json","X-VersionRAG":"local"},
      body:JSON.stringify(body),signal:AbortSignal.timeout(130000)
    }:{signal:AbortSignal.timeout(10000)});
    data=await res.json();
  } catch (err){
    if(err.name==="TimeoutError")throw new Error("等待超时，请稍后重试。若一直没有响应，请重启本地服务。");
    throw new Error("无法连接本地服务，请检查启动窗口是否仍在运行，然后重试。");
  }
  if(!res.ok)throw Object.assign(new Error(data.message),{code:data.error});
  return data;
}
async function connect(){
  const seq=revision;
  try {
    const data=await api("status");
    reasons=data.reasons;
    if(seq===revision)health(data.busy?"本地服务忙碌":"本地服务就绪",!data.busy);
  } catch(e){
    if(seq===revision){
      health("请检查服务");
      error(e.message);
    }
  }
}
function error(msg){
  $("#problem p").textContent=msg;
  $("#problem").hidden=false;
}
function edit(){
  revision++;
  current=null;
  draft=null;
  $("#send").reset();
  hideReader();
  lastChip=null;
  document.body.classList.remove("hasResult");
  $("#result").hidden=$("#problem").hidden=$("#loading").hidden=true;
  $("#requests").replaceChildren();
  $("#original").textContent="";
  $("#lines").replaceChildren();
  $("#summary").replaceChildren();
  $("#location").replaceChildren();
  $("#notes").replaceChildren();
  $("#remote").removeAttribute("href");
  $("#examples").hidden=false;
  $("#clear").hidden=!q.value;
  $("#hint").classList.toggle("waiting",inflight);
  $("#hint").textContent=inflight?"等待上一条请求结束":q.value.length>500?q.value.length+" / 600":"Ctrl + Enter";
}
q.oninput=edit;
editor.querySelectorAll("input").forEach(input=>input.onchange=edit);
$("#clear").onclick=()=>{q.value="";edit();q.focus();};
$("#reset").onclick=()=>{editor.reset();edit();q.focus();};
$("#retry").onclick=()=>{
  $("#problem").hidden=true;
  if(q.value.trim())editor.requestSubmit();
  else connect();
};
q.onkeydown=e=>{
  if((e.ctrlKey||e.metaKey)&&e.key==="Enter"&&!e.isComposing){
    e.preventDefault();
    editor.requestSubmit();
  }
};
editor.onsubmit=async e=>{
  e.preventDefault();
  if(inflight)return;
  if(!q.value.trim()){
    error("请输入要查证的 Pydantic 问题。");
    q.focus();
    return;
  }
  const payload={q:q.value,target:editor.elements.version.value||null};
  edit();
  const seq=revision, start=performance.now();
  $("#examples").hidden=true;
  $("#loading").hidden=false;
  $("#loading time").textContent="0 s";
  $("#ask").disabled=inflight=true;
  health("正在查证",true);
  const timer=setInterval(()=>$("#loading time").textContent=Math.floor((performance.now()-start)/1000)+" s",1000);
  try {
    const data=await api("ask",payload);
    health("本地服务就绪",true);
    if(seq===revision)render(data);
  } catch(err){
    health(err.code==="busy"?"本地服务忙碌":"请检查服务");
    if(seq===revision)error(err.message);
  } finally {
    clearInterval(timer);
    $("#ask").disabled=inflight=false;
    $("#loading").hidden=true;
    $("#hint").classList.remove("waiting");
    if(seq!==revision)$("#hint").textContent="Ctrl + Enter";
  }
};
// Tie all state changes, including failures and unlocks, to a single open dialog.
let draft=null;
function saving(busy){
  $("#reason").disabled=$("#note").disabled=$("#send .primary").disabled=busy;
  $("#send .primary").textContent=busy?"保存中…":"保存反馈";
}
async function vote(value){
  const d=current;
  if(!reasons.length)await connect();
  if(!d||!reasons.length||current!==d)return;
  draft={rid:d.id,solved:value};
  $("#feedbackTitle").textContent=value?"已解决 · 提交反馈":"未解决 · 提交反馈";
  $("#send").reset();
  saving(false);
  $("#saveError").textContent="";
  $("#reason").replaceChildren(new Option("请选择原因",""),...reasons.map(r=>new Option(r,r)));
  $("#feedback").showModal();
}
$("#yes").onclick=()=>vote(true);
$("#no").onclick=()=>vote(false);

async function feedbackFailure(err){
  if(err.code)return err.message;
  // A failed POST cannot tell us whether the file was committed.
  // Probe connectivity only. Never resubmit feedback or re-run the question.
  try{
    await fetch("/api/status",{signal:AbortSignal.timeout(2500)});
    return "未收到有效的保存回执，结果未知。请保留原内容，再点保存反馈核实。";
  }catch{
    return "无法连接本地服务，保存结果未知。请恢复服务后在此用原内容重试。";
  }
}
$("#send").onsubmit=async e=>{
  e.preventDefault();
  const form=draft;
  const active=()=>draft===form && current?.id===form.rid && $("#feedback").open;
  if(!form||!active()||$("#send .primary").disabled)return;
  const payload={...form,reason:$("#reason").value,note:$("#note").value};
  saving(true);
  $("#saveError").textContent="";
  try{
    const receipt=await api("feedback",payload);
    if(!active())return;
    if(receipt?.saved!==true || receipt.id!==form.rid)throw new Error("Invalid receipt");
    $("#feedback").close();
    $("#send").reset();
    $("#vote").hidden=true;
    $("#saved").textContent=receipt.replayed
      ?"反馈已保存在本机，本次未重复写入。"
      :"反馈已保存在本机，谢谢你的帮助。";
    $("#saved").hidden=false;
  } catch(err){
    if(!active())return;
    const message=await feedbackFailure(err);
    if(active())$("#saveError").textContent=message;
  } finally {
    if(draft===form)saving(false);
  }
};
connect();
