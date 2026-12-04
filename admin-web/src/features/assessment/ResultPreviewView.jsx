import React from 'react';
import { SpeakButton } from './components.jsx';

export default function ResultPreviewView({ view }) {
  const overview = view.sections.overview;
  const skills = view.sections.skills_to_note;
  const commentary = view.sections.overall_comment;
  const recommendation = view.recommendation;
  return <div className="assessment-preview-result">
    <section aria-label="Tổng quan kết quả"><h3>Tổng quan</h3><div className="preview-counts">{[['achieved','Đã làm được'],['not_yet','Chưa làm được'],['not_observed','Chưa quan sát']].map(([key,label]) => <div key={key}><b>{overview[key]}</b><span>{label}</span></div>)}</div></section>
    <section aria-label="Kỹ năng cần chú ý"><h3>Kỹ năng cần chú ý</h3>{skills.total ? <ul className="preview-skill-summary">{(skills.all || skills.preview || []).map(skill => <li key={skill.question_id}><b>{skill.skill_name}</b><span>{skill.status === 'not_yet' ? 'Chưa làm được' : 'Chưa quan sát'}</span></li>)}</ul> : <p>Không có kỹ năng chưa làm được hoặc chưa được quan sát trong tình huống này.</p>}</section>
    {commentary && <section className="preview-overall-comment" aria-label="Nhận xét chung"><h3>Nhận xét chung</h3>
      {commentary.paragraphs.map(paragraph => <p key={paragraph.id}>{paragraph.text}</p>)}
      <div className="question-section-actions"><SpeakButton text={commentary.tts_text} /></div>
      <details className="commentary-sources"><summary>Căn cứ biên soạn nhận xét</summary><p>Nội dung tiếng Việt được biên soạn tham khảo tài liệu dưới đây; số liệu mô tả được lấy từ câu trả lời trong lần theo dõi này.</p><ul>{commentary.sources.map(source => <li key={source.id}><a href={source.url} target="_blank" rel="noreferrer">{source.organization} — {source.title}</a></li>)}</ul></details>
    </section>}
    {recommendation && <section className="preview-recommendation" aria-label={recommendation.title}>
      <h3>{recommendation.title}</h3>
      <div className="preview-guidance-prose">
        {recommendation.reasons.map(reason => <p key={reason}>{reason}</p>)}
        {recommendation.professional_advice && <p>{recommendation.professional_advice}</p>}
        {recommendation.observation_advice && <p>{recommendation.observation_advice}</p>}
        {recommendation.preparation.length > 0 && <>
          <p>{recommendation.preparation_title}</p>
          <ul className="preview-preparation-list">{recommendation.preparation.map(item => <li key={item}>{item}</li>)}</ul>
        </>}
      </div>
    </section>}
    {!commentary && <p className="preview-help">{view.disclaimer}</p>}
  </div>;
}
