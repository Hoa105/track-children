import React, { useEffect, useRef, useState } from 'react';
import { OPTIONS } from './model.js';
import { ErrorBox, Modal } from './components.jsx';
import ResultPreviewView from './ResultPreviewView.jsx';
import * as api from './assessmentApi.js';

export default function AssessmentPreview({admin,onClose}){
 const [sets,setSets]=useState([]),[setId,setSetId]=useState(''),[questions,setQuestions]=useState([]),[answers,setAnswers]=useState({}),[regression,setRegression]=useState('no'),[concern,setConcern]=useState('no'),[view,setView]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 useEffect(()=>{api.listQuestionSets(admin).then(x=>setSets(x.filter(r=>!r.deletedAt))).catch(e=>setError(e.message));},[]);
 useEffect(()=>{setView(null);setQuestions([]);setAnswers({});if(!setId)return;let cancelled=false;setBusy(true);api.listContent(admin,setId).then(rows=>{if(cancelled)return;const qs=rows.filter(r=>!r.deletedAt);setQuestions(qs);setAnswers(Object.fromEntries(qs.map(r=>[r.stableCode,'achieved'])));}).catch(e=>!cancelled&&setError(e.message)).finally(()=>!cancelled&&setBusy(false));return()=>{cancelled=true;};},[setId]);
 function presetAnswers(key){
  return Object.fromEntries(questions.map((row,index)=>[row.stableCode,
   index===0&&(key==='not_yet'||key==='mixed')?'not_yet':
   (index===0&&key==='observe')||(index===1&&key==='mixed')?'not_observed':'achieved']));
 }
 function skillPresetSelected(key){
  if(!questions.length||(key==='mixed'&&questions.length<2))return false;
  return Object.entries(presetAnswers(key)).every(([code,value])=>answers[code]===value);
 }
 function parentPresetSelected(key){
  return key==='concern'?concern==='yes':regression===(key==='regression'?'yes':'unsure');
 }
 function scenario(key){
  setView(null);
  if(key==='regression'||key==='unsure'){setRegression(key==='regression'?'yes':'unsure');return;}
  if(key==='concern'){setConcern('yes');return;}
  const next=presetAnswers(key);
  if(key==='reset'){setRegression('no');setConcern('no');}
  setAnswers(next);
 }

 const previewVersion=useRef(0);
 useEffect(()=>{previewVersion.current++;setView(null);},[setId,answers,regression,concern]);
 async function runPreview(){
  const version=++previewVersion.current;
  setBusy(true);setError('');setView(null);
  try{
   const result=await api.request(admin,'/preview-result','POST',{question_set_id:setId,answers,regression,caregiver_concern:concern});
   if(version===previewVersion.current)setView(result);
  }catch(problem){if(version===previewVersion.current)setError(problem.message);}
  finally{setBusy(false);}
 }

 return <Modal className="assessment-preview-dialog" title="Thử kết quả đánh giá" wide onClose={onClose}><p className="detail-alert">Thử tình huống giả lập với câu hỏi mới nhất, kể cả câu đang ẩn. Kết quả chỉ dùng để xem trước; không lưu bài đánh giá hoặc hồ sơ trẻ.</p><ErrorBox message={error}/><label>1. Chọn bộ câu hỏi<select aria-label="Chọn bộ câu hỏi để thử" value={setId} onChange={e=>setSetId(e.target.value)}><option value="">Chọn bộ câu hỏi</option>{sets.map(r=><option key={r.id} value={r.id}>{r.ageMonths} tháng · {r.code}</option>)}</select></label>{questions.length>0&&<><h3 className="preview-section-title">2. Chọn đáp án cho các kỹ năng</h3><p className="preview-help">Điền nhanh đáp án kỹ năng, sau đó chỉnh từng câu bên dưới. Các lựa chọn này giữ nguyên thông tin phụ huynh đã nhập.</p><div className="assessment-toolbar preview-scenarios">{[['all','Đã làm được hết'],['not_yet','Một kỹ năng chưa làm'],['observe','Một kỹ năng chưa quan sát'],['mixed','Có kỹ năng chưa làm và chưa quan sát']].map(([k,v])=><button type="button" className={`button ${skillPresetSelected(k)?'primary':'secondary'}`} aria-pressed={skillPresetSelected(k)} disabled={k==='mixed'&&questions.length<2} key={k} onClick={()=>scenario(k)}>{v}</button>)}</div><div className="assessment-scroll">{questions.map(r=><label className="assessment-answer" key={r.id}><span>{r.payload.question_vi||r.payload.prompt}</span><select value={answers[r.stableCode]??'achieved'} onChange={e=>{setAnswers(x=>({...x,[r.stableCode]:e.target.value}));setView(null);}}>{OPTIONS.map(x=><option key={x.value} value={x.value}>{x.label}</option>)}</select></label>)}</div><h3 className="preview-section-title">3. Giả lập thông tin phụ huynh cung cấp</h3>
<p className="preview-help">Thông tin phụ huynh được chọn độc lập với đáp án kỹ năng.</p><div className="assessment-toolbar preview-parent-presets">{[['regression','Có mất kỹ năng từng làm được'],['unsure','Chưa chắc về mất kỹ năng'],['concern','Có lo ngại về phát triển']].map(([key,label])=><button type="button" className={`button ${parentPresetSelected(key)?'primary':'secondary'}`} aria-pressed={parentPresetSelected(key)} key={key} onClick={()=>scenario(key)}>{label}</button>)}</div>
<div className="preview-parent-inputs">
  <div className="preview-parent-field">
    <label htmlFor="preview-regression">Bé có mất kỹ năng từng làm được không?</label>
    <p id="preview-regression-help">Bé từng làm được một kỹ năng nhưng hiện không còn làm được. Có thể thuộc bất kỳ lĩnh vực phát triển nào.</p>
    <select id="preview-regression" aria-describedby="preview-regression-help preview-regression-scope" value={regression} onChange={e=>{setRegression(e.target.value);setView(null);}}><option value="no">Không</option><option value="yes">Có</option><option value="unsure">Chưa chắc</option></select>
    <small id="preview-regression-scope">Bản thử chỉ ghi nhận câu trả lời tổng quát, chưa chọn kỹ năng cụ thể.</small>
  </div>
  <div className="preview-parent-field">
    <label htmlFor="preview-concern">Phụ huynh có lo ngại về sự phát triển của bé không?</label>
    <p id="preview-concern-help">Lo ngại về vận động, ngôn ngữ và giao tiếp, nhận thức, cảm xúc hoặc tương tác xã hội của bé.</p>
    <select id="preview-concern" aria-describedby="preview-concern-help preview-concern-scope" value={concern} onChange={e=>{setConcern(e.target.value);setView(null);}}><option value="no">Không</option><option value="yes">Có</option></select>
    <small id="preview-concern-scope">Bản thử chỉ ghi nhận Có/Không, chưa nhập nội dung lo ngại cụ thể.</small>
  </div>
</div>
<p className="preview-help">Hai câu trả lời này dùng để hiển thị khuyến cáo phù hợp, không thay đổi số kỹ năng Đã làm được / Chưa làm được / Chưa quan sát. Đây là thông tin phụ huynh báo, không phải kết luận của hệ thống.</p>
</>}<div className="preview-submit-actions"><button type="button" className="button secondary" disabled={!questions.length||busy} onClick={()=>scenario('reset')}>Đặt lại toàn bộ</button><button className="button primary" disabled={busy||!questions.length} onClick={runPreview}>{busy?'Đang xử lý…':'Xem kết quả thử'}</button></div>{view&&<ResultPreviewView view={view}/>}</Modal>;
}
