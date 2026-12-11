-- The activity links seeded by 009, 010 and 035 are reproducible.
-- Protect custom links and recorded diary-step data.
LOCK TABLE activity.activity_domains, diary.diary_entry_steps IN ACCESS EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (
        WITH seed_groups(activity_ids, domain_codes) AS (VALUES
            (ARRAY[
                '7bfcceca-66ba-5d97-91c6-a6cb31ee248c', '110a56c8-7f7d-511a-81c2-bc0daa349b9f', 'd4b18848-52fa-5f2a-84a0-1e28fc39f287',
                'b32990cf-32c8-5f8b-99a3-26d4143374c5', 'b5efa029-54b0-50ed-aa36-1a2b9efc06d9', '6c9a788a-d79b-5278-aaee-1f4b374c852e',
                'e3264e27-8bed-5cdf-9a80-452521c03e3d', 'a9c48905-5c28-59f1-a79e-41c5f9b842a3', '42355f52-5764-562b-a165-e0df9e2d3985',
                '4a94801f-488d-5164-b373-42aa0607cd4d', '988f008e-9371-5934-b712-1bf5012867b3', 'dfd7945f-257b-500e-a9bd-87e9fb4f0209',
                '42a4263b-01b1-52b6-a07b-03e80ba2a636', '9e48968a-f50e-5834-bbf9-1c53ab52e37a', 'a7fa0751-d1bd-520d-906d-2ddfbb1d8b31',
                '27a4031c-27b6-5923-9938-ad674bff5814', '524eb5e4-c60a-5bcb-a8d4-b95bca04e147', '91d4d697-83e9-5383-b352-d1855ecb970f',
                'c4e7a3f5-6813-5398-a21f-e4cc5a17fb2f', '3858566c-6204-55bb-8aef-46379d45eca9', '82a5ce7e-ff35-5b96-9cfe-4553768c2538',
                'daeda74b-9aee-54ab-9a68-f32ecc9a651a', '29d0982b-23c1-5b7a-936b-f2a9c9aa9f2f', '491ce9ab-5420-5337-8252-208608dc95fc',
                '2f13d12c-b203-5e61-8036-3792225f8044', '0d45012b-989a-58fc-a16a-ca47c7ef2750', '21dc0c68-75f3-5cfe-bb7e-28da17a6ebad',
                'b7afb09c-07a3-5258-8fda-ca99cca9842e', '650567f6-6240-53e8-9cc0-30c6bc332d51', 'b41e43ad-b8b4-5fe2-a89f-759f34956579',
                'f19babaf-bd1f-57af-891c-e84ae4a14e34', '96a6c541-def5-584e-bb6d-f1382ad0a6a3', 'e7c0c96e-adce-5592-bb64-38e9aa83157b',
                '0c0b47af-2573-5913-ae5e-8d78d99135f1', '47341a10-39ce-514b-8d4e-68714f99ee00', '0555b8db-e666-555f-94d7-53f5df7a7c74',
                '4955989e-67aa-50b8-a7f8-0f582197d01b', 'ea165f17-24a3-5203-b080-c8c19902c94d', '31d014fe-1b9b-5636-9b54-6a4cee1047c7',
                'a8710acf-d747-5b11-8f26-28565b5a830f', '8f02a929-bce5-539a-b4ed-54341cad7056', 'cad5665d-4d62-5745-a3d8-8fc9866669d9',
                '61cace45-44ee-5d47-b456-74ae3cdd1db0', 'c5a71418-a6a6-5948-a330-8f2559a9379f', '6064599a-e6c6-5846-9a0e-93044096fd34',
                '1cc5abbf-d460-51a8-bdd9-44e945d8e5cd', 'bdd95ea9-4ddc-5b4c-8a40-ca46c5794d92', '14da2d80-112b-5f3c-a22f-9a14e4483704',
                '35b9a175-147f-59a3-bd16-9dd2a38591b4', '1896da2e-81b5-540e-93ae-e68a10da38b8', 'c6e8a71d-4bd0-519d-a07f-466c2dc5515f',
                '78e78aeb-f4d8-5574-9399-cfdf67020905', '104c8531-58ae-5f7c-be35-a6a069433796', '1d13af51-1c24-5130-9b3d-7e679ccd7c97',
                'b6bc6e82-78cc-55a4-934e-6f7a70433dac', 'bec2dc6e-a4b9-58b1-b8eb-c35a53e26fc6', 'db527b3a-c74a-57bc-89cf-2932bf5f91d0',
                '06b27b21-d4a7-544e-a9b9-ac02446f2618', '5b9bfd5f-d1ee-5b2f-a9d5-ed06408970c5', '817c889c-4dc1-5419-893e-259546db1952',
                '22f41601-f146-5322-9650-a5d298f012cc'
            ]::uuid[], ARRAY['cognitive', 'social_emotional']),
            (ARRAY[
                'eccde27a-f919-5c92-836b-7f43edf10c43', '7a06ef9f-dfe9-56d6-a9e3-ff0915156c91', '492a5367-f717-5c28-a12a-5cf8471f13a3',
                '850fa4b8-0141-54a8-9198-3e70ff67e026', '4f1a46a9-898b-590d-9f34-6bf63aaed40f', '8064e660-59a4-5e44-a77b-f947c1815eff',
                'e47e37c8-a1ac-538e-baa4-e8ce00b76ef6', '362baf73-cd3d-51df-9190-b40f1357724e', '8922b2be-76f2-5161-be81-31791007a92c',
                '79aed92e-67db-5856-ac58-adb39b563807', '10afa5d1-db1c-5b73-8de5-b533926d8e6a', '4bdce87f-1829-5bad-8c24-867d54723dc1',
                'c0f4aa82-5c13-512a-b26d-b11e1a52ad81', 'c622b2be-9e2a-5606-832e-2573b40b0981', '40b1e345-8fa1-5bee-bfa4-65aee08c1e54',
                '79e756ac-e5ab-5d74-a900-be4657b95e5a', '7124c711-8601-5ea0-ad14-b79e0964c704', 'e87a8711-ef9b-5c53-a1da-86fab101c922',
                '7a5bbd0a-c843-518e-a160-591f8a3fbc07', '3a46931a-61c3-5bdd-bdf6-83a2a43fc30a', 'c7d6daff-c8a7-5513-a0f4-f822b5454760',
                '0691cb42-e11a-5858-af96-09c08be1b7b8', 'a6613ff7-3b8d-5dfe-bff3-b945f642abd7', '6f46d768-e53a-5773-8d64-63bcc513bce3',
                'e2b30c80-5c06-5159-89e9-dff6c4cfd3a6', 'bde33c6d-42c7-5c1c-b035-55c802df9b3e', '3aae1994-edd8-53ab-9f37-7eefea94e306',
                '3a96a5d1-367b-54ac-9318-be3812c69dc9', 'd8c36b57-6ff6-5f27-968a-c941a79654fb', 'c74b869d-ce00-5d16-ae09-f76ec0d43f87',
                '3cd4f24e-6150-50c3-bdaf-eaf1a438e88a', '42b1efc0-7ef3-5631-a7f8-30c047c12a5c', '8804a518-da98-538b-b873-d2b91dfad7a5',
                '3e35a34e-d0f1-578f-a80e-e0d0aa391aa6', 'f1d5e602-93ed-579a-abc5-9757c39bd9eb', '9ecfe646-02c2-5b5f-8888-4f8ee2e65469',
                '731881fc-02c4-5241-a789-f39cd8f2d878', '08417d78-b46a-5e18-922f-44f3a9d352c3', '0dc70156-28e2-54ee-9036-4c67c265b800',
                '48c0c366-5e0a-5c09-beb4-cc2372163aa8', '3b3c9a7b-7155-5ce5-8735-730d0b49312b', '28a76d37-299b-5a15-9ea0-661c5c8cbeb8',
                'e8d3f925-9083-5d0b-a74a-748b7f93586f'
            ]::uuid[], ARRAY['gross_motor']),
            (ARRAY[
                '3baf1128-345a-51eb-bed5-80a14ab5c391', 'c50bf1ca-cc3e-5da6-9caa-74efb648c2e1', 'e4e9f695-c66d-5c03-bb6e-e788667d33e9',
                '2a1d6453-610b-5798-aba2-7161b5c0d7b3', '8ad1c32e-7f46-5675-b8cc-094cbe860776', '3332f986-d73d-5725-b702-e6e9013776da',
                'e0e889f5-e5d9-52d6-8189-727f505ddaf7', '6e755d9a-ea4e-5970-b093-c29f90a94465', '3130250d-d164-5a31-baca-5ba3f6841299',
                'b05a097f-5348-521b-a1ab-9c63231836c8', '05e5e8a5-f4dc-503e-a23d-9c2cf8423e57', 'bcb67b6d-2f99-59a8-b27a-be0efce12b0d',
                'af172e2f-8fa0-5765-9aec-ee9d55d2ff84', 'f9b3e809-2fa4-5658-9228-b3eb4fb47e63', 'f04449ad-d057-5bbb-8055-176513176408',
                'fbb1c403-4d31-5384-b9f1-358e245aaef3', '71e841d7-5c98-50a3-b956-1d8b17fba121', '0a572624-5602-5e7e-a856-82d1f68560e0',
                '684bfa42-f522-5768-8c25-0478dafc6826', '0f081e47-7513-5a85-99d2-b42b4c4e244d', 'eea1c1a2-39aa-5e43-b42e-db20a83b4382',
                '315da117-2f96-566f-a22e-d2d1a19cd611', 'c195990b-c031-5e2e-9d30-5b3e386b27fc', '7dc6d64e-7384-58ef-9043-e0d8960ff51b',
                '53db1c68-9f7f-5325-8130-f1933289d6f5'
            ]::uuid[], ARRAY['fine_motor']),
            (ARRAY[
                'f784e78d-ae83-561a-a7fe-b39bdbd1713f', 'fd8c38eb-27c7-5018-be3d-ef6d4575b20a', 'f7a98908-fd5d-5864-8293-5ed5da90f02e',
                '78364687-b5d7-567d-8a73-2dca13921180', '0e57938a-659c-534b-be3f-2c7b8e8df14a', 'bfb37bc4-cee4-578a-9b91-b7a6e088360b',
                'a9f89f3f-b1ef-5068-98c0-cbe5c812c2f0', 'c5decbac-8dba-5dc6-a933-a503ea100774', 'c025486d-41e8-5fca-a73b-9cb46bb3850e',
                '8fd100d0-d127-5663-a77e-e39be65251ab', 'e34e0071-a2b6-55a2-b0a2-343f1e60c26b', '22d04655-d492-5078-8929-82448ee1328e',
                '54361dff-9765-561d-9b92-8a270102084e', '108e44bd-8e46-5373-bd59-a77328adb40f', 'd85c9206-85a7-5d3d-9f67-a72c32b33b76',
                'ffbf322b-8594-5754-8837-849f70c8037c', 'e4f23110-fe1b-542e-b259-9fe36d64077b', 'dfef5cd2-581a-5510-a974-a245a1a244eb',
                '8e5dc006-8667-54aa-aba0-d5b82d0643a1'
            ]::uuid[], ARRAY['language'])
        ), seed_links AS (
            SELECT activity.id, domain.code
            FROM seed_groups
            CROSS JOIN LATERAL unnest(activity_ids) AS activity(id)
            CROSS JOIN LATERAL unnest(domain_codes) AS domain(code)
        )
        SELECT 1
        FROM activity.activity_domains AS link
        JOIN criteria.developmental_domains AS domain ON domain.id = link.domain_id
        WHERE NOT EXISTS (
            SELECT 1
            FROM seed_links AS seed
            WHERE seed.id = link.activity_id AND seed.code = domain.code
        )
    ) THEN
        RAISE EXCEPTION 'Unused-table migration would remove custom links from activity.activity_domains';
    END IF;

    IF EXISTS (SELECT 1 FROM diary.diary_entry_steps) THEN
        RAISE EXCEPTION 'Unused-table migration would remove data from diary.diary_entry_steps';
    END IF;
END $$;

-- This trigger is attached to a retained table. Preserve the separate trigger
-- that clears self_rating when the associated activity is removed.
DROP TRIGGER trg_diary_entries_cleanup_steps ON diary.diary_entries;
DROP FUNCTION diary.cleanup_entry_steps();
DROP TABLE activity.activity_domains, diary.diary_entry_steps;
DROP FUNCTION diary.check_entry_step_activity();
