-- Keep the assessment API and stored result snapshots on their existing codes.
ALTER TABLE criteria.developmental_domains
    ADD COLUMN assessment_code text GENERATED ALWAYS AS (
        CASE WHEN code = 'language' THEN 'language_communication' ELSE code END
    ) STORED,
    ADD CONSTRAINT developmental_domains_assessment_code_key UNIQUE (assessment_code);

ALTER TABLE assessment.content_items
    ADD CONSTRAINT assessment_content_items_domain_fk
        FOREIGN KEY (app_domain)
        REFERENCES criteria.developmental_domains (assessment_code)
        ON UPDATE RESTRICT ON DELETE RESTRICT;
