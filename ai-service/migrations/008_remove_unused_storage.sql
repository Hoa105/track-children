-- Stop if this database still holds historical data in a retired table.
DO $$
DECLARE
    retired_table regclass;
    has_rows boolean;
BEGIN
    FOR retired_table IN
        SELECT to_regclass(name)
        FROM unnest(ARRAY[
            'ai_kb.kb_documents', 'ai_kb.kb_chunks', 'ai_kb.kb_index_jobs', 'ai_kb.candidate_criteria',
            'ai_chatbot.chat_conversations', 'ai_chatbot.chat_messages', 'ai_chatbot.chat_message_sources',
            'ai_chatbot.chat_request_logs', 'ai_chatbot.unanswered_questions',
            'ai_analysis.analysis_logs',
            'ai_vision.video_analysis_jobs', 'ai_vision.ai_evaluations', 'ai_vision.parent_feedback',
            'ai_vision.pose_sequences', 'ai_vision.expert_labels', 'ai_vision.model_registry'
        ]) AS tables(name)
        WHERE to_regclass(name) IS NOT NULL
    LOOP
        EXECUTE format('LOCK TABLE %s IN ACCESS EXCLUSIVE MODE', retired_table);
        EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', retired_table) INTO has_rows;
        IF has_rows THEN
            RAISE EXCEPTION 'Unused-storage migration would remove data from %', retired_table;
        END IF;
    END LOOP;
END $$;

DROP VIEW IF EXISTS ai_vision.labeling_agreement;
DROP TABLE IF EXISTS
    ai_kb.kb_documents, ai_kb.kb_chunks, ai_kb.kb_index_jobs, ai_kb.candidate_criteria,
    ai_chatbot.chat_conversations, ai_chatbot.chat_messages, ai_chatbot.chat_message_sources,
    ai_chatbot.chat_request_logs, ai_chatbot.unanswered_questions,
    ai_analysis.analysis_logs,
    ai_vision.video_analysis_jobs, ai_vision.ai_evaluations, ai_vision.parent_feedback,
    ai_vision.pose_sequences, ai_vision.expert_labels, ai_vision.model_registry;
DROP FUNCTION IF EXISTS ai_vision.check_one_active_model();
DROP SCHEMA IF EXISTS ai_kb, ai_chatbot, ai_analysis;
