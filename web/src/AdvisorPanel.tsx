import { useEffect, useState } from 'react';
import { Copy, Heart, Sparkles } from 'lucide-react';
import { api, post, datetime } from './api';
import { Badge, Button, Empty, ErrorBox, Evidence, Field } from './components';
import { useAction, useApi } from './hooks';
import { t } from './zh-CN';

type Props = {cid:number; hasVersion:boolean; lastTs?:number; initialText?:string; onEvidence:(id:number)=>void; notify:(text:string)=>void};
type Claim = {value:string; source:'messages'|'user_report'|'inference'; evidence:number[]; note:string};
type Option = {strategy:string; text:string; why:string; evidence:number[]; risk:{level:string; detail:string}; positive:string; ambiguous:string; declined:string; no_reply:string};
type Result = {advice_id:number; mode:string; goal:string; emotional_support:string; situation_read:string; primary_action:string; recommended_strategy:string; options:Option[]; facts:Claim[]; interpretations:Claim[]; counter_evidence:Claim[]; unknowns:string[]; observation_window:string; stop_condition:string; confidence_note:string; avoid:string[]; advisor_skill?:{name:string;commit:string;url:string}; knowledge_sources:{id:string; title:string; url:string}[]; context_used:{messages:number; historical_messages:number; skill:boolean; persona?:boolean; profile_version?:number; estimated_tokens:number}};
const goals = {auto:'根据当前情况判断',connect:'自然接话',comfort:'倾听与安慰',invite:'邀约见面',clarify:'澄清期待',repair:'沟通与修复',boundary:'表达边界或退出'};
const tones:Record<string,string> = {safe:'稳妥表达',warm:'轻松温暖',honest:'直接真实'};
const memoryKinds:Record<string,string> = {goal:'当前目标',boundary:'沟通边界',relationship:'关系状态',event:'线下事件',feedback:'实际反馈'};

export default function AdvisorPanel(props:Props) {
  const [mode,setMode] = useState('reply');
  return <div className="counsel-workspace">
    <div className="segmented counsel-modes" aria-label="咨询模式">
      {Object.entries({reply:'帮我回复',analysis:'帮我分析',simulation:'模拟对话'}).map(([key,label])=><button key={key} className={mode===key?'active':''} onClick={()=>setMode(key)}>{label}</button>)}
    </div>
    <div hidden={mode==='simulation'}><CounselPanel key={props.cid} {...props} mode={mode==='analysis'?'analysis':'reply'}/></div>
    {mode==='simulation'&&<SimulationPanel {...props}/>}
  </div>;
}

function CounselPanel({cid,hasVersion,lastTs,initialText,onEvidence,notify,mode}:Props & {mode:string}) {
  const [draft,setDraft]=useState(''),[recent,setRecent]=useState(initialText||''),[goal,setGoal]=useState('auto');
  const [range,setRange]=useState('all'),[start,setStart]=useState(''),[end,setEnd]=useState('');
  const [consent,setConsent]=useState(false),[useMemory,setUseMemory]=useState(true),[result,setResult]=useState<Result|null>(null);
  const [feedbackFor,setFeedbackFor]=useState<{id:number}|undefined>();
  const action=useAction(), history=useApi<any[]>(`/contacts/${cid}/advisor/history`), favorites=useApi<any[]>(`/contacts/${cid}/actions`);
  const labels = mode==='reply'?{title:'一起想一句合适的回复',hint:'说说你想达到什么目的，或粘贴对方刚发来的消息。',button:'生成回复'}:{title:'把这段关系看清楚一点',hint:'描述你在意的变化或具体问题，我们一起核对事实、推测和下一步。',button:'分析关系'};
  async function submit(){
    if(!consent){action.setError(t.consentNeeded);return}
    const scope:Record<string,number>={};
    if(range==='custom'){
      if(start)scope.start=Math.floor(new Date(`${start}T00:00:00`).getTime()/1000);
      if(end)scope.end=Math.floor(new Date(`${end}T23:59:59`).getTime()/1000);
      if(scope.start&&scope.end&&scope.start>scope.end){action.setError('开始日期不能晚于结束日期。');return}
    } else if(range!=='all'&&lastTs){scope.end=lastTs;scope.start=lastTs-Number(range)*86400}
    setResult(null);
    const value=await action.run(()=>post(`/contacts/${cid}/advisor`,{draft,recent_text:recent,goal,mode,consent:true,use_memory:useMemory,...scope}));
    if(value){setResult(value);history.refresh()}
  }
  async function favorite(option:Option){
    const saved=await action.run(()=>post(`/contacts/${cid}/actions`,{action:'favorite',option}));
    if(saved){notify('已收藏这条表达');favorites.refresh()}
  }
  return <div className="counsel-layout">
    <section className="panel counsel-composer">
      <span className="eyebrow">恋爱军师 · EchoTrace</span><h2>{labels.title}</h2><p className="muted">{labels.hint}</p>
      {hasVersion?<p className="notice">将结合这个人物已蒸馏的肖像、人物 Skill 和狗头军师 Skill，回答你当前的问题。无需重新蒸馏。</p>:<p className="notice">尚未蒸馏人物肖像，目前只能结合聊天和军师 Skill 提供基础建议。</p>}
      <Field label="这次想解决什么"><textarea maxLength={8000} rows={4} value={draft} onChange={e=>setDraft(e.target.value)} placeholder={mode==='reply'?'例如：我想邀请对方周末看展，怎么开口自然一点？':'例如：最近两次邀约都取消了，我还要继续主动吗？'} onKeyDown={e=>{if(e.ctrlKey&&e.key==='Enter'&&!action.busy){e.preventDefault();submit()}}}/></Field>
      <Field label="最近对话或线下补充" hint="请标明“我 / 对方”和先后顺序；补充内容按你的转述处理。"><textarea maxLength={20000} rows={4} value={recent} onChange={e=>setRecent(e.target.value)} placeholder="对方：今天有点累，改天吧。"/></Field>
      <div className="form-grid">
        <Field label="本轮目标"><select value={goal} onChange={e=>setGoal(e.target.value)}>{Object.entries(goals).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></Field>
        <Field label="聊天时间范围" hint="最近范围截至该人物最后一条聊天；只选取其中的近期消息及相关片段。"><select value={range} onChange={e=>setRange(e.target.value)}><option value="all">全部记录中检索</option><option value="7">最近 7 天</option><option value="30">最近 30 天</option><option value="90">最近 90 天</option><option value="custom">自定义日期</option></select></Field>
      </div>
      {range==='custom'&&<div className="form-grid"><Field label="开始日期"><input type="date" value={start} onChange={e=>setStart(e.target.value)}/></Field><Field label="结束日期"><input type="date" value={end} onChange={e=>setEnd(e.target.value)}/></Field></div>}
      <label className="checkbox"><input type="checkbox" checked={useMemory} onChange={e=>setUseMemory(e.target.checked)}/>参考我保存的关系记录和实际反馈</label>
      <label className="checkbox"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>{t.consent}</label>
      {action.error&&<ErrorBox error={action.error}/>}
      <div className="composer-actions"><small>Ctrl + Enter</small><Button primary disabled={action.busy||!consent} onClick={submit}><Sparkles size={16}/>{action.busy?'正在结合记录思考…':labels.button}</Button></div>
      <details className="advanced"><summary>历史建议与收藏</summary>
        {history.error&&<ErrorBox error={history.error} retry={history.refresh}/>}
        {history.data?.map(row=><button className="counsel-history" key={row.id} onClick={()=>{if(row.payload.primary_action){setResult(row.payload);setFeedbackFor(undefined)}else{setDraft(row.payload.situation_read||'');notify('这是旧版建议，已放入输入框，可重新分析')}}}>{datetime(row.created_at)} · {row.payload.primary_action||row.payload.situation_read}</button>)}
        {favorites.data?.map(row=><button className="counsel-history" key={`fav-${row.id}`} onClick={()=>setDraft(row.payload.text)}><Heart size={12}/> {row.payload.text}</button>)}
        {!history.data?.length&&!favorites.data?.length&&<p className="muted">暂时没有记录。</p>}
      </details>
      <MemoryPanel cid={cid} feedbackRequest={feedbackFor} notify={notify}/>
    </section>
    <section className="counsel-results" aria-live="polite">
      {!result?<Empty title={action.busy?'正在整理本次依据…':'建议会出现在这里'} subtitle="首选表达、判断依据，以及对方不同反馈下的下一步。"/>:<>
        <div className="option-actions"><Badge tone={result.context_used.persona?'green':'muted'}>{result.context_used.persona?`已使用人物肖像 v${result.context_used.profile_version}`:'未使用人物肖像'}</Badge>{result.advisor_skill&&<Badge tone="purple">已加载狗头军师 Skill</Badge>}</div>
        {result.emotional_support&&<p className="counsel-support">{result.emotional_support}</p>}
        <article className="panel counsel-primary"><Badge tone="purple">{result.mode==='analysis'?'首选行动':'本轮建议'}</Badge><h3>{result.primary_action}</h3><p>{result.situation_read}</p></article>
        {[...result.options].sort((a,b)=>Number(b.strategy===result.recommended_strategy)-Number(a.strategy===result.recommended_strategy)).map(option=><article className="panel advice-card" key={option.strategy}>
          <div className="advice-top"><Badge tone={option.strategy===result.recommended_strategy?'purple':'muted'}>{option.strategy===result.recommended_strategy?'首选 · ':''}{tones[option.strategy]}</Badge><span className={`risk-dot ${option.risk.level}`}/></div>
          <blockquote>{option.text}</blockquote>
          <div className="option-actions"><button onClick={async()=>{try{await navigator.clipboard.writeText(option.text);notify('已复制，尚未发送')}catch{action.setError('复制失败，请手动选择文字。')}}}><Copy size={14}/>复制</button><button onClick={()=>setDraft(option.text)}>继续改写</button><button onClick={()=>favorite(option)}><Heart size={14}/>收藏</button></div>
          <p>{option.why}</p><Evidence ids={option.evidence} onOpen={onEvidence}/>
          <details><summary>不同反馈下怎么接</summary><dl><dt>对方积极回应</dt><dd>{option.positive}</dd><dt>回应含糊</dt><dd>{option.ambiguous}</dd><dt>拒绝或不适</dt><dd>{option.declined}</dd><dt>没有回复</dt><dd>{option.no_reply}</dd><dt>需要考虑的代价</dt><dd>{option.risk.detail}</dd></dl></details>
        </article>)}
        <article className="panel counsel-evidence"><h3>判断依据</h3>
          {([['已知事实',result.facts],['合理推测',result.interpretations],['相反或不一致的证据',result.counter_evidence]] as [string,Claim[]][]).map(([title,claims])=><div key={title}><h4>{title}</h4>{claims.length?claims.map((claim,i)=><div className="claim" key={i}><Badge tone={claim.source==='messages'?'green':'amber'}>{{messages:'聊天记录',user_report:'你的转述',inference:'推测'}[claim.source]}</Badge><p>{claim.value}</p><small>{claim.note}</small><Evidence ids={claim.evidence} onOpen={onEvidence}/></div>):<p className="muted">本次材料没有提供足够依据。</p>}</div>)}
          {!!result.unknowns.length&&<><h4>仍需确认</h4><ul>{result.unknowns.map((item,i)=><li key={i}>{item}</li>)}</ul></>}
        </article>
        <article className="panel"><h3>下一步观察</h3><p>{result.observation_window}</p><h4>何时调整或停止</h4><p>{result.stop_condition}</p><Button onClick={()=>{setFeedbackFor({id:result.advice_id});notify('请在“关系记录与反馈”填写实际情况')}}>记录实际反馈</Button></article>
        <p className="notice">{result.confidence_note}</p>
        <details className="panel advanced"><summary>本次使用的资料与注意事项</summary><p>近期消息 {result.context_used.messages} 条 · 历史片段 {result.context_used.historical_messages} 条 · {result.context_used.skill?'使用了人物 Skill':'未使用人物 Skill'}</p><p>选取的片段不能代表完整时间段；知识资料是通用方法。</p>{result.advisor_skill&&<p><a href={result.advisor_skill.url} target="_blank" rel="noreferrer">本次使用的狗头军师 Skill 原文</a></p>}{result.knowledge_sources.map(source=><p key={source.id}><a href={source.url} target="_blank" rel="noreferrer">{source.title}</a></p>)}{result.avoid.map((item,i)=><p key={i}>{item}</p>)}<p className="footnote">方法与参考资料来自狗头军师，MIT 许可；已适配 EchoTrace。</p></details>
      </>}
    </section>
  </div>;
}

function MemoryPanel({cid,feedbackRequest,notify}:{cid:number;feedbackRequest?:{id:number};notify:(text:string)=>void}){
  const records=useApi<any[]>(`/contacts/${cid}/advisor/memories`), action=useAction();
  const [kind,setKind]=useState('event'),[text,setText]=useState(''),[date,setDate]=useState(''),[editing,setEditing]=useState<number|null>(null),[linked,setLinked]=useState<number|undefined>(),[open,setOpen]=useState(false);
  useEffect(()=>{if(feedbackRequest){setOpen(true);setKind('feedback');setLinked(feedbackRequest.id);setEditing(null);setText('');setDate('');requestAnimationFrame(()=>document.getElementById(`advisor-memory-${cid}`)?.scrollIntoView({block:'start'}))}},[feedbackRequest,cid]);
  function clear(){setEditing(null);setText('');setDate('');setLinked(undefined)}
  async function save(){
    const value=await action.run(()=>api(`/contacts/${cid}/advisor/memories${editing?`/${editing}`:''}`,{method:editing?'PUT':'POST',body:JSON.stringify({kind,text,occurred_on:date||null,advice_id:linked||null})}));
    if(value){clear();records.refresh();notify('已保存你的记录，可随时修改或删除')}
  }
  return <details id={`advisor-memory-${cid}`} className="advanced counsel-memory" open={open} onToggle={e=>setOpen(e.currentTarget.open)}><summary>关系记录与反馈</summary>
    <p className="footnote">仅保存你主动填写的信息；不会将建议或模拟对话自动记为事实。勾选参考记录后，下次求助优先参考边界、目标和关系状态，再补充近期反馈。</p>
    {records.error&&<ErrorBox error={records.error} retry={records.refresh}/>}{action.error&&<ErrorBox error={action.error}/>}
    <Field label="记录类型"><select value={kind} onChange={e=>setKind(e.target.value)}>{Object.entries(memoryKinds).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></Field>
    <Field label="实际情况"><textarea maxLength={600} rows={3} value={text} onChange={e=>setText(e.target.value)} placeholder={kind==='feedback'?'是否发送？实际发了什么？对方如何回复？不要把预期写成已发生。':'例如：我们目前只想保持朋友关系。'}/></Field>
    <Field label="事件日期（可选）"><input type="date" value={date} onChange={e=>setDate(e.target.value)}/></Field>
    {linked&&<p className="footnote">已关联本次建议。</p>}
    <div className="option-actions"><Button disabled={action.busy||!text.trim()} onClick={save}>{editing?'保存修改':'保存记录'}</Button>{editing&&<Button onClick={clear}>取消编辑</Button>}</div>
    {records.data?.map(row=><article className="claim" key={row.id}><Badge>{memoryKinds[row.kind]} · 你的转述</Badge>{row.occurred_on&&<small> {row.occurred_on}</small>}<p>{row.text}</p><div className="option-actions"><button onClick={()=>{setEditing(row.id);setKind(row.kind);setText(row.text);setDate(row.occurred_on||'');setLinked(row.advice_id||undefined)}}>修改</button><button disabled={action.busy} onClick={async()=>{if(!confirm('删除这条关系记录？删除后不会再用于求助。'))return;const value=await action.run(()=>api(`/contacts/${cid}/advisor/memories/${row.id}`,{method:'DELETE'}));if(value){if(editing===row.id)clear();records.refresh();notify('已删除记录')}}}>删除</button></div></article>)}
  </details>;
}

function SimulationPanel({cid,hasVersion}:Props){
  const [draft,setDraft]=useState(''),[consent,setConsent]=useState(false),[turns,setTurns]=useState<any[]>([]);
  const history=useApi<any[]>(hasVersion?`/contacts/${cid}/chat`:null),action=useAction();
  useEffect(()=>{if(history.data)setTurns(history.data)},[history.data]);
  async function send(){
    if(!consent||!draft.trim())return;
    await action.run(async()=>{
      const response=await fetch(`/api/contacts/${cid}/chat`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({draft,consent:true})});
      if(!response.ok){const value=await response.json();throw new Error(value.error.message)}
      const reader=response.body!.getReader(),decoder=new TextDecoder();let buffer='',answer='',completed=false;
      setTurns(old=>[...old,{role:'user',content:draft},{role:'assistant',content:''}]);
      while(true){const chunk=await reader.read();if(chunk.done)break;buffer+=decoder.decode(chunk.value,{stream:true});const parts=buffer.split('\n\n');buffer=parts.pop()||'';for(const part of parts){const data=part.split('\n').find(x=>x.startsWith('data: '));if(!data)continue;const parsed=JSON.parse(data.slice(6));if(part.includes('event: error'))throw new Error(parsed.message);if(part.includes('event: done'))completed=true;if(part.includes('event: delta')){answer+=parsed.text;setTurns(old=>[...old.slice(0,-1),{role:'assistant',content:answer}])}}}
      if(!completed)throw new Error('连接中断，请刷新历史后再试。');setDraft('');return true;
    });
  }
  if(!hasVersion)return <Empty title="模拟对话需要人物 Skill" subtitle="请先完成蒸馏；帮我回复、帮我分析现在就能使用。"/>;
  return <section className="panel composer-panel"><Badge tone="amber">AI 模拟，不代表真人反应</Badge>{history.error&&<ErrorBox error={history.error} retry={history.refresh}/>}
    <div className="simulation-history">{turns.map((turn,i)=><div className={`simulation-turn ${turn.role==='user'?'mine':''}`} key={i}><small>{turn.role==='user'?'我':'AI 模拟'}</small><p>{turn.content}</p></div>)}</div>
    <Field label="模拟消息"><textarea rows={4} value={draft} onChange={e=>setDraft(e.target.value)}/></Field>
    <label className="checkbox"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>{t.consent}</label>
    {action.error&&<ErrorBox error={action.error}/>}<Button primary disabled={action.busy||!consent||!draft.trim()} onClick={send}>{action.busy?'正在模拟…':'发送模拟消息'}</Button>
  </section>;
}
