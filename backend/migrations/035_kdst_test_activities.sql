-- =====================================================================
-- 035 – 12 hoạt động vận động thô gắn bài K-DST (A01…C04) để test ai-service
--   Mỗi hoạt động có kdst_item: video nhật ký của hoạt động được chấm bằng
--   model K-DST tự train (ai-service/app/kdst) thay vì LLM.
--   Độ tuổi theo nhóm dataset: A 20–35, B 36–53, C 54–71 tháng.
--   Sinh bằng script, id cố định (uuid5) nên chạy lại không trùng.
-- =====================================================================

-- A01: Leo cầu thang lấy đồ chơi
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT '42b1efc0-7ef3-5631-a7f8-30c047c12a5c', 'Leo cầu thang lấy đồ chơi', 'Bài vận động K-DST A01: Luôn có người lớn đứng phía sau trẻ, không chơi ở cầu thang không có tay vịn.', '**Kỹ năng phát triển:** Khả năng phối hợp cơ thể, Sức mạnh của đôi chân

## Chuẩn bị
- **Không gian:** Cầu thang có tay vịn, bậc thấp.
- **Tư thế:** Trẻ đứng ở chân cầu thang.
- **Đồ dùng:** Một món đồ chơi trẻ yêu thích.

## Các bước thực hiện
1. Đặt đồ chơi trẻ yêu thích ở bậc thứ 3–4 và gọi: “Con lên lấy đồ chơi nào!”
2. Trẻ vịn tay vịn hoặc tường, tự bước lên từng bậc. Bố mẹ đứng phía sau, sát bên trẻ để đỡ khi cần.
3. Khi trẻ lấy được đồ chơi, khen ngợi và cho trẻ thử lại 2–3 lượt.

## Hướng dẫn của chuyên gia
- Chỉ chơi khi trẻ đã đi vững trên mặt phẳng.
- Không kéo tay trẻ lên; để trẻ tự đặt chân lên bậc và chuyển trọng tâm.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Luôn có người lớn đứng phía sau trẻ, không chơi ở cầu thang không có tay vịn.

_Nguồn: bài vận động thô theo K-DST (A01), dữ liệu test dịch vụ AI._', 'play', 20, 35,
       'Một món đồ chơi trẻ yêu thích.', ARRAY['Một món đồ chơi trẻ yêu thích']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Khả năng phối hợp cơ thể, Sức mạnh của đôi chân.', 'Luôn có người lớn đứng phía sau trẻ, không chơi ở cầu thang không có tay vịn.', true, NULL, 10, 'A01'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '42b1efc0-7ef3-5631-a7f8-30c047c12a5c', 1, 'Đặt đồ chơi trẻ yêu thích ở bậc thứ 3–4 và gọi: “Con lên lấy đồ chơi nào!”', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '42b1efc0-7ef3-5631-a7f8-30c047c12a5c' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '42b1efc0-7ef3-5631-a7f8-30c047c12a5c', 2, 'Trẻ vịn tay vịn hoặc tường, tự bước lên từng bậc. Bố mẹ đứng phía sau, sát bên trẻ để đỡ khi cần.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '42b1efc0-7ef3-5631-a7f8-30c047c12a5c' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '42b1efc0-7ef3-5631-a7f8-30c047c12a5c', 3, 'Khi trẻ lấy được đồ chơi, khen ngợi và cho trẻ thử lại 2–3 lượt.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '42b1efc0-7ef3-5631-a7f8-30c047c12a5c' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT '42b1efc0-7ef3-5631-a7f8-30c047c12a5c', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- A02: Bước xuống cầu thang
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT '8804a518-da98-538b-b873-d2b91dfad7a5', 'Bước xuống cầu thang', 'Bài vận động K-DST A02: Người lớn luôn đứng phía trước, phía dưới trẻ để đỡ khi trẻ mất thăng bằng.', '**Kỹ năng phát triển:** Khả năng giữ thăng bằng, Sức mạnh của đôi chân

## Chuẩn bị
- **Không gian:** Cầu thang có tay vịn, bậc thấp.
- **Tư thế:** Trẻ đứng ở bậc thứ 3–4.
- **Đồ dùng:** Một món đồ chơi trẻ yêu thích.

## Các bước thực hiện
1. Bố mẹ đặt đồ chơi ở chân cầu thang, đứng phía trước, thấp hơn trẻ một bậc.
2. Trẻ vịn tay vịn, tự bước xuống từng bậc. Nhắc trẻ nhìn xuống chân: “Bước từ từ nhé!”
3. Trẻ xuống đến nơi thì lấy đồ chơi, bố mẹ khen ngợi và chơi lại vài lượt.

## Hướng dẫn của chuyên gia
- Bước xuống khó hơn bước lên, trẻ có thể dè dặt; hãy kiên nhẫn, không giục.
- Khi trẻ đã tự tin, bố mẹ lùi xa hơn một chút để trẻ tự đi.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Người lớn luôn đứng phía trước, phía dưới trẻ để đỡ khi trẻ mất thăng bằng.

_Nguồn: bài vận động thô theo K-DST (A02), dữ liệu test dịch vụ AI._', 'play', 20, 35,
       'Một món đồ chơi trẻ yêu thích.', ARRAY['Một món đồ chơi trẻ yêu thích']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Khả năng giữ thăng bằng, Sức mạnh của đôi chân.', 'Người lớn luôn đứng phía trước, phía dưới trẻ để đỡ khi trẻ mất thăng bằng.', true, NULL, 10, 'A02'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '8804a518-da98-538b-b873-d2b91dfad7a5', 1, 'Bố mẹ đặt đồ chơi ở chân cầu thang, đứng phía trước, thấp hơn trẻ một bậc.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '8804a518-da98-538b-b873-d2b91dfad7a5' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '8804a518-da98-538b-b873-d2b91dfad7a5', 2, 'Trẻ vịn tay vịn, tự bước xuống từng bậc. Nhắc trẻ nhìn xuống chân: “Bước từ từ nhé!”', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '8804a518-da98-538b-b873-d2b91dfad7a5' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '8804a518-da98-538b-b873-d2b91dfad7a5', 3, 'Trẻ xuống đến nơi thì lấy đồ chơi, bố mẹ khen ngợi và chơi lại vài lượt.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '8804a518-da98-538b-b873-d2b91dfad7a5' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT '8804a518-da98-538b-b873-d2b91dfad7a5', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- A03: Ném bóng qua đầu vào rổ
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT '3e35a34e-d0f1-578f-a80e-e0d0aa391aa6', 'Ném bóng qua đầu vào rổ', 'Bài vận động K-DST A03: Dùng bóng mềm, nhẹ; dọn đồ dễ vỡ quanh khu vực chơi.', '**Kỹ năng phát triển:** Phối hợp tay – mắt, Sức mạnh cánh tay

## Chuẩn bị
- **Không gian:** Sân hoặc phòng rộng, thoáng.
- **Tư thế:** Trẻ đứng.
- **Đồ dùng:** Một quả bóng nhẹ vừa tay, Một chiếc rổ hoặc thùng to.

## Các bước thực hiện
1. Đặt rổ cách trẻ khoảng 1 mét. Bố mẹ làm mẫu: đưa bóng ra sau đầu bằng hai tay rồi ném về phía trước.
2. Trẻ cầm bóng, đưa tay lên qua đầu và ném về phía rổ.
3. Nhặt bóng cùng trẻ, khen ngợi và cho trẻ ném lại; khi trẻ ném tốt, lùi rổ xa thêm.

## Hướng dẫn của chuyên gia
- Ném qua đầu khác với tung bóng từ dưới lên: chú ý tay trẻ phải đưa lên cao qua đầu.
- Không cần ném trúng rổ, quan trọng là động tác ném về phía trước.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Dùng bóng mềm, nhẹ; dọn đồ dễ vỡ quanh khu vực chơi.

_Nguồn: bài vận động thô theo K-DST (A03), dữ liệu test dịch vụ AI._', 'play', 20, 35,
       'Một quả bóng nhẹ vừa tay, Một chiếc rổ hoặc thùng to.', ARRAY['Một quả bóng nhẹ vừa tay', 'Một chiếc rổ hoặc thùng to']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Phối hợp tay – mắt, Sức mạnh cánh tay.', 'Dùng bóng mềm, nhẹ; dọn đồ dễ vỡ quanh khu vực chơi.', true, NULL, 10, 'A03'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '3e35a34e-d0f1-578f-a80e-e0d0aa391aa6', 1, 'Đặt rổ cách trẻ khoảng 1 mét. Bố mẹ làm mẫu: đưa bóng ra sau đầu bằng hai tay rồi ném về phía trước.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '3e35a34e-d0f1-578f-a80e-e0d0aa391aa6' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '3e35a34e-d0f1-578f-a80e-e0d0aa391aa6', 2, 'Trẻ cầm bóng, đưa tay lên qua đầu và ném về phía rổ.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '3e35a34e-d0f1-578f-a80e-e0d0aa391aa6' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '3e35a34e-d0f1-578f-a80e-e0d0aa391aa6', 3, 'Nhặt bóng cùng trẻ, khen ngợi và cho trẻ ném lại; khi trẻ ném tốt, lùi rổ xa thêm.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '3e35a34e-d0f1-578f-a80e-e0d0aa391aa6' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT '3e35a34e-d0f1-578f-a80e-e0d0aa391aa6', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- A04: Chú cò đứng một chân
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT 'f1d5e602-93ed-579a-abc5-9757c39bd9eb', 'Chú cò đứng một chân', 'Bài vận động K-DST A04: Đứng gần trẻ, dọn đồ cứng, sắc cạnh xung quanh.', '**Kỹ năng phát triển:** Khả năng giữ thăng bằng, Sức mạnh cổ chân

## Chuẩn bị
- **Không gian:** Sàn phẳng, không trơn.
- **Tư thế:** Trẻ đứng, hai tay dang ngang.
- **Đồ dùng:** Không cần đồ dùng.

## Các bước thực hiện
1. Bố mẹ kể: “Chú cò đứng một chân nghỉ trên ruộng!” và làm mẫu nhấc một chân lên.
2. Trẻ nhấc một chân khỏi sàn, giữ ít nhất 1 giây. Bố mẹ đếm to: “Một!”
3. Đổi chân và lặp lại 3–4 lượt mỗi bên.

## Hướng dẫn của chuyên gia
- Ban đầu cho trẻ vịn nhẹ một tay vào ghế, sau đó bỏ tay vịn.
- Cho trẻ đi chân trần để bàn chân bám sàn tốt hơn.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Đứng gần trẻ, dọn đồ cứng, sắc cạnh xung quanh.

_Nguồn: bài vận động thô theo K-DST (A04), dữ liệu test dịch vụ AI._', 'play', 20, 35,
       'Không cần đồ dùng.', ARRAY['Không cần đồ dùng']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Khả năng giữ thăng bằng, Sức mạnh cổ chân.', 'Đứng gần trẻ, dọn đồ cứng, sắc cạnh xung quanh.', true, NULL, 10, 'A04'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT 'f1d5e602-93ed-579a-abc5-9757c39bd9eb', 1, 'Bố mẹ kể: “Chú cò đứng một chân nghỉ trên ruộng!” và làm mẫu nhấc một chân lên.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = 'f1d5e602-93ed-579a-abc5-9757c39bd9eb' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT 'f1d5e602-93ed-579a-abc5-9757c39bd9eb', 2, 'Trẻ nhấc một chân khỏi sàn, giữ ít nhất 1 giây. Bố mẹ đếm to: “Một!”', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = 'f1d5e602-93ed-579a-abc5-9757c39bd9eb' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT 'f1d5e602-93ed-579a-abc5-9757c39bd9eb', 3, 'Đổi chân và lặp lại 3–4 lượt mỗi bên.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = 'f1d5e602-93ed-579a-abc5-9757c39bd9eb' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT 'f1d5e602-93ed-579a-abc5-9757c39bd9eb', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- B01: Tượng đứng một chân
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT '9ecfe646-02c2-5b5f-8888-4f8ee2e65469', 'Tượng đứng một chân', 'Bài vận động K-DST B01: Chơi trên thảm mỏng hoặc sàn không trơn, đứng cạnh trẻ.', '**Kỹ năng phát triển:** Khả năng giữ thăng bằng, Sự tập trung

## Chuẩn bị
- **Không gian:** Sàn phẳng, không trơn.
- **Tư thế:** Trẻ đứng, hai tay chống hông hoặc dang ngang.
- **Đồ dùng:** Không cần đồ dùng.

## Các bước thực hiện
1. Chơi trò “Đóng băng”: bố mẹ hô “Tượng!” thì trẻ đứng yên trên một chân.
2. Trẻ giữ một chân trên không từ 3 giây trở lên, bố mẹ đếm “Một – hai – ba!”
3. Đổi chân; mỗi bên chơi 3 lượt, ghi lại lượt trẻ giữ lâu nhất.

## Hướng dẫn của chuyên gia
- Mắt trẻ nhìn vào một điểm cố định phía trước sẽ giữ thăng bằng tốt hơn.
- Khi trẻ giữ được 5 giây, thử cho trẻ khoanh tay trước ngực.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Chơi trên thảm mỏng hoặc sàn không trơn, đứng cạnh trẻ.

_Nguồn: bài vận động thô theo K-DST (B01), dữ liệu test dịch vụ AI._', 'play', 36, 53,
       'Không cần đồ dùng.', ARRAY['Không cần đồ dùng']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Khả năng giữ thăng bằng, Sự tập trung.', 'Chơi trên thảm mỏng hoặc sàn không trơn, đứng cạnh trẻ.', true, NULL, 10, 'B01'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '9ecfe646-02c2-5b5f-8888-4f8ee2e65469', 1, 'Chơi trò “Đóng băng”: bố mẹ hô “Tượng!” thì trẻ đứng yên trên một chân.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '9ecfe646-02c2-5b5f-8888-4f8ee2e65469' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '9ecfe646-02c2-5b5f-8888-4f8ee2e65469', 2, 'Trẻ giữ một chân trên không từ 3 giây trở lên, bố mẹ đếm “Một – hai – ba!”', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '9ecfe646-02c2-5b5f-8888-4f8ee2e65469' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '9ecfe646-02c2-5b5f-8888-4f8ee2e65469', 3, 'Đổi chân; mỗi bên chơi 3 lượt, ghi lại lượt trẻ giữ lâu nhất.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '9ecfe646-02c2-5b5f-8888-4f8ee2e65469' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT '9ecfe646-02c2-5b5f-8888-4f8ee2e65469', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- B02: Thỏ con nhảy lò cò
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT '731881fc-02c4-5241-a789-f39cd8f2d878', 'Thỏ con nhảy lò cò', 'Bài vận động K-DST B02: Cho trẻ mang giày vừa chân hoặc đi chân trần trên sàn không trơn.', '**Kỹ năng phát triển:** Sức mạnh đôi chân, Khả năng giữ thăng bằng khi di chuyển

## Chuẩn bị
- **Không gian:** Sàn rộng, phẳng, khoảng 3 m.
- **Tư thế:** Trẻ đứng trên một chân.
- **Đồ dùng:** Băng dính hoặc phấn để vạch đích.

## Các bước thực hiện
1. Vạch một đường đích cách trẻ khoảng 2 m. Bố mẹ làm mẫu nhảy lò cò bằng một chân.
2. Trẻ co một chân, nhảy lò cò liên tiếp 2–3 bước về phía vạch đích.
3. Đổi chân và chơi lại; có thể thi xem ai đến đích trước.

## Hướng dẫn của chuyên gia
- Nếu trẻ chưa nhảy được, cho trẻ nắm tay bố mẹ nhảy tại chỗ trước.
- Nhảy 2–3 bước liên tiếp là đạt; không cần nhảy xa.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Cho trẻ mang giày vừa chân hoặc đi chân trần trên sàn không trơn.

_Nguồn: bài vận động thô theo K-DST (B02), dữ liệu test dịch vụ AI._', 'play', 36, 53,
       'Băng dính hoặc phấn để vạch đích.', ARRAY['Băng dính hoặc phấn để vạch đích']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Sức mạnh đôi chân, Khả năng giữ thăng bằng khi di chuyển.', 'Cho trẻ mang giày vừa chân hoặc đi chân trần trên sàn không trơn.', true, NULL, 10, 'B02'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '731881fc-02c4-5241-a789-f39cd8f2d878', 1, 'Vạch một đường đích cách trẻ khoảng 2 m. Bố mẹ làm mẫu nhảy lò cò bằng một chân.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '731881fc-02c4-5241-a789-f39cd8f2d878' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '731881fc-02c4-5241-a789-f39cd8f2d878', 2, 'Trẻ co một chân, nhảy lò cò liên tiếp 2–3 bước về phía vạch đích.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '731881fc-02c4-5241-a789-f39cd8f2d878' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '731881fc-02c4-5241-a789-f39cd8f2d878', 3, 'Đổi chân và chơi lại; có thể thi xem ai đến đích trước.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '731881fc-02c4-5241-a789-f39cd8f2d878' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT '731881fc-02c4-5241-a789-f39cd8f2d878', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- B03: Ếch con bật xa
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT '08417d78-b46a-5e18-922f-44f3a9d352c3', 'Ếch con bật xa', 'Bài vận động K-DST B03: Chơi trên thảm xốp, tránh nền cứng để bảo vệ đầu gối.', '**Kỹ năng phát triển:** Sức mạnh đôi chân, Phối hợp toàn thân

## Chuẩn bị
- **Không gian:** Sàn phẳng hoặc thảm xốp.
- **Tư thế:** Trẻ đứng hai chân sát nhau sau vạch.
- **Đồ dùng:** Băng dính hoặc phấn để vạch xuất phát.

## Các bước thực hiện
1. Vạch một đường xuất phát. Bố mẹ làm mẫu: khuỵu gối, vung tay rồi bật xa bằng hai chân.
2. Trẻ đứng sau vạch, khuỵu gối, vung tay và bật về phía trước, tiếp đất bằng cả hai chân.
3. Đánh dấu chỗ trẻ tiếp đất, khen ngợi và cho trẻ thử vượt mốc của mình.

## Hướng dẫn của chuyên gia
- Nhắc trẻ bật và tiếp đất bằng hai chân cùng lúc, không bước một chân trước.
- Dùng hình con ếch hoặc lá sen dán sàn để trẻ hào hứng hơn.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Chơi trên thảm xốp, tránh nền cứng để bảo vệ đầu gối.

_Nguồn: bài vận động thô theo K-DST (B03), dữ liệu test dịch vụ AI._', 'play', 36, 53,
       'Băng dính hoặc phấn để vạch xuất phát.', ARRAY['Băng dính hoặc phấn để vạch xuất phát']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Sức mạnh đôi chân, Phối hợp toàn thân.', 'Chơi trên thảm xốp, tránh nền cứng để bảo vệ đầu gối.', true, NULL, 10, 'B03'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '08417d78-b46a-5e18-922f-44f3a9d352c3', 1, 'Vạch một đường xuất phát. Bố mẹ làm mẫu: khuỵu gối, vung tay rồi bật xa bằng hai chân.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '08417d78-b46a-5e18-922f-44f3a9d352c3' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '08417d78-b46a-5e18-922f-44f3a9d352c3', 2, 'Trẻ đứng sau vạch, khuỵu gối, vung tay và bật về phía trước, tiếp đất bằng cả hai chân.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '08417d78-b46a-5e18-922f-44f3a9d352c3' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '08417d78-b46a-5e18-922f-44f3a9d352c3', 3, 'Đánh dấu chỗ trẻ tiếp đất, khen ngợi và cho trẻ thử vượt mốc của mình.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '08417d78-b46a-5e18-922f-44f3a9d352c3' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT '08417d78-b46a-5e18-922f-44f3a9d352c3', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- B04: Bắt bóng cùng bố mẹ
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT '0dc70156-28e2-54ee-9036-4c67c265b800', 'Bắt bóng cùng bố mẹ', 'Bài vận động K-DST B04: Dùng bóng mềm, không tung mạnh vào mặt trẻ.', '**Kỹ năng phát triển:** Phối hợp tay – mắt, Phản xạ

## Chuẩn bị
- **Không gian:** Phòng rộng, thoáng.
- **Tư thế:** Trẻ đứng, hai tay đưa ra trước.
- **Đồ dùng:** Một quả bóng mềm cỡ vừa (đường kính 15–20 cm).

## Các bước thực hiện
1. Bố mẹ đứng cách trẻ khoảng 1,5–2 m, nhắc trẻ đưa hai tay ra trước, mắt nhìn bóng.
2. Tung bóng nhẹ từ dưới lên về phía ngực trẻ để trẻ bắt bằng hai tay.
3. Trẻ ném trả bóng; lặp lại 5–10 lượt, khen ngợi mỗi lần trẻ bắt được.

## Hướng dẫn của chuyên gia
- Bóng to dễ bắt hơn; khi trẻ bắt tốt thì đổi bóng nhỏ hơn hoặc lùi xa hơn.
- Đếm “Một – hai – ba!” trước khi tung để trẻ chuẩn bị.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Dùng bóng mềm, không tung mạnh vào mặt trẻ.

_Nguồn: bài vận động thô theo K-DST (B04), dữ liệu test dịch vụ AI._', 'play', 36, 53,
       'Một quả bóng mềm cỡ vừa (đường kính 15–20 cm).', ARRAY['Một quả bóng mềm cỡ vừa (đường kính 15–20 cm)']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Phối hợp tay – mắt, Phản xạ.', 'Dùng bóng mềm, không tung mạnh vào mặt trẻ.', true, NULL, 10, 'B04'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '0dc70156-28e2-54ee-9036-4c67c265b800', 1, 'Bố mẹ đứng cách trẻ khoảng 1,5–2 m, nhắc trẻ đưa hai tay ra trước, mắt nhìn bóng.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '0dc70156-28e2-54ee-9036-4c67c265b800' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '0dc70156-28e2-54ee-9036-4c67c265b800', 2, 'Tung bóng nhẹ từ dưới lên về phía ngực trẻ để trẻ bắt bằng hai tay.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '0dc70156-28e2-54ee-9036-4c67c265b800' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '0dc70156-28e2-54ee-9036-4c67c265b800', 3, 'Trẻ ném trả bóng; lặp lại 5–10 lượt, khen ngợi mỗi lần trẻ bắt được.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '0dc70156-28e2-54ee-9036-4c67c265b800' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT '0dc70156-28e2-54ee-9036-4c67c265b800', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- C01: Thủ môn nhí chặn bóng
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT '48c0c366-5e0a-5c09-beb4-cc2372163aa8', 'Thủ môn nhí chặn bóng', 'Bài vận động K-DST C01: Chơi trên sàn không trơn, dọn đồ vật xung quanh.', '**Kỹ năng phát triển:** Phối hợp chân – mắt, Khả năng giữ thăng bằng

## Chuẩn bị
- **Không gian:** Sân hoặc hành lang rộng, phẳng.
- **Tư thế:** Trẻ đứng, hai chân rộng bằng vai.
- **Đồ dùng:** Một quả bóng cỡ vừa.

## Các bước thực hiện
1. Bố mẹ đứng cách trẻ khoảng 3 m, lăn bóng chậm trên sàn về phía trẻ.
2. Trẻ nhấc một chân, đặt lòng bàn chân lên bóng để chặn bóng dừng lại.
3. Trẻ lăn hoặc đá nhẹ bóng trả lại; lặp lại, thay đổi lăn bóng sang trái, sang phải.

## Hướng dẫn của chuyên gia
- Ban đầu lăn bóng thẳng và chậm, sau đó tăng tốc độ.
- Cho trẻ luân phiên chặn bằng chân phải và chân trái.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Chơi trên sàn không trơn, dọn đồ vật xung quanh.

_Nguồn: bài vận động thô theo K-DST (C01), dữ liệu test dịch vụ AI._', 'play', 54, 71,
       'Một quả bóng cỡ vừa.', ARRAY['Một quả bóng cỡ vừa']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Phối hợp chân – mắt, Khả năng giữ thăng bằng.', 'Chơi trên sàn không trơn, dọn đồ vật xung quanh.', true, NULL, 10, 'C01'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '48c0c366-5e0a-5c09-beb4-cc2372163aa8', 1, 'Bố mẹ đứng cách trẻ khoảng 3 m, lăn bóng chậm trên sàn về phía trẻ.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '48c0c366-5e0a-5c09-beb4-cc2372163aa8' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '48c0c366-5e0a-5c09-beb4-cc2372163aa8', 2, 'Trẻ nhấc một chân, đặt lòng bàn chân lên bóng để chặn bóng dừng lại.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '48c0c366-5e0a-5c09-beb4-cc2372163aa8' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '48c0c366-5e0a-5c09-beb4-cc2372163aa8', 3, 'Trẻ lăn hoặc đá nhẹ bóng trả lại; lặp lại, thay đổi lăn bóng sang trái, sang phải.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '48c0c366-5e0a-5c09-beb4-cc2372163aa8' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT '48c0c366-5e0a-5c09-beb4-cc2372163aa8', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- C02: Đập bóng nảy
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT '3b3c9a7b-7155-5ce5-8735-730d0b49312b', 'Đập bóng nảy', 'Bài vận động K-DST C02: Chọn nơi rộng, tránh xa cửa kính và đồ dễ vỡ.', '**Kỹ năng phát triển:** Phối hợp tay – mắt, Kiểm soát lực tay

## Chuẩn bị
- **Không gian:** Sàn cứng, phẳng (gạch hoặc xi măng).
- **Tư thế:** Trẻ đứng.
- **Đồ dùng:** Một quả bóng nảy tốt cỡ vừa.

## Các bước thực hiện
1. Bố mẹ làm mẫu: dùng hai tay đập bóng xuống sàn rồi bắt lại.
2. Trẻ đập bóng xuống sàn bằng hai tay (hoặc một tay) và bắt lại khi bóng nảy lên.
3. Đếm số lần trẻ đập bóng liên tiếp; khuyến khích trẻ tăng dần số lần.

## Hướng dẫn của chuyên gia
- Nhắc trẻ đập bóng ngay trước mặt, không quá xa người.
- Khi trẻ làm tốt, cho trẻ thử đập bóng liên tục bằng một tay như dẫn bóng.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Chọn nơi rộng, tránh xa cửa kính và đồ dễ vỡ.

_Nguồn: bài vận động thô theo K-DST (C02), dữ liệu test dịch vụ AI._', 'play', 54, 71,
       'Một quả bóng nảy tốt cỡ vừa.', ARRAY['Một quả bóng nảy tốt cỡ vừa']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Phối hợp tay – mắt, Kiểm soát lực tay.', 'Chọn nơi rộng, tránh xa cửa kính và đồ dễ vỡ.', true, NULL, 10, 'C02'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '3b3c9a7b-7155-5ce5-8735-730d0b49312b', 1, 'Bố mẹ làm mẫu: dùng hai tay đập bóng xuống sàn rồi bắt lại.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '3b3c9a7b-7155-5ce5-8735-730d0b49312b' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '3b3c9a7b-7155-5ce5-8735-730d0b49312b', 2, 'Trẻ đập bóng xuống sàn bằng hai tay (hoặc một tay) và bắt lại khi bóng nảy lên.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '3b3c9a7b-7155-5ce5-8735-730d0b49312b' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '3b3c9a7b-7155-5ce5-8735-730d0b49312b', 3, 'Đếm số lần trẻ đập bóng liên tiếp; khuyến khích trẻ tăng dần số lần.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '3b3c9a7b-7155-5ce5-8735-730d0b49312b' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT '3b3c9a7b-7155-5ce5-8735-730d0b49312b', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- C03: Nhảy qua sông nhỏ
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT '28a76d37-299b-5a15-9ea0-661c5c8cbeb8', 'Nhảy qua sông nhỏ', 'Bài vận động K-DST C03: Không buộc cố định dây; chơi trên thảm xốp để tránh ngã đau.', '**Kỹ năng phát triển:** Sức mạnh đôi chân, Phối hợp toàn thân

## Chuẩn bị
- **Không gian:** Sàn phẳng hoặc thảm xốp.
- **Tư thế:** Trẻ đứng hai chân sát nhau trước sợi dây.
- **Đồ dùng:** Một sợi dây dài hoặc dây thừng mềm.

## Các bước thực hiện
1. Đặt sợi dây thẳng trên sàn, nói với trẻ: “Đây là con sông nhỏ, con nhảy qua nhé!”
2. Trẻ khuỵu gối, bật bằng hai chân qua sợi dây và tiếp đất bằng hai chân.
3. Khi trẻ nhảy tốt, hai người cầm dây nâng lên cách sàn 5–10 cm để trẻ nhảy qua.

## Hướng dẫn của chuyên gia
- Dây nâng lên phải được cầm lỏng tay để rơi ngay khi trẻ vướng chân.
- Nhắc trẻ bật cùng lúc hai chân, không bước qua.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Không buộc cố định dây; chơi trên thảm xốp để tránh ngã đau.

_Nguồn: bài vận động thô theo K-DST (C03), dữ liệu test dịch vụ AI._', 'play', 54, 71,
       'Một sợi dây dài hoặc dây thừng mềm.', ARRAY['Một sợi dây dài hoặc dây thừng mềm']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Sức mạnh đôi chân, Phối hợp toàn thân.', 'Không buộc cố định dây; chơi trên thảm xốp để tránh ngã đau.', true, NULL, 10, 'C03'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '28a76d37-299b-5a15-9ea0-661c5c8cbeb8', 1, 'Đặt sợi dây thẳng trên sàn, nói với trẻ: “Đây là con sông nhỏ, con nhảy qua nhé!”', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '28a76d37-299b-5a15-9ea0-661c5c8cbeb8' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '28a76d37-299b-5a15-9ea0-661c5c8cbeb8', 2, 'Trẻ khuỵu gối, bật bằng hai chân qua sợi dây và tiếp đất bằng hai chân.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '28a76d37-299b-5a15-9ea0-661c5c8cbeb8' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT '28a76d37-299b-5a15-9ea0-661c5c8cbeb8', 3, 'Khi trẻ nhảy tốt, hai người cầm dây nâng lên cách sàn 5–10 cm để trẻ nhảy qua.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = '28a76d37-299b-5a15-9ea0-661c5c8cbeb8' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT '28a76d37-299b-5a15-9ea0-661c5c8cbeb8', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;

-- C04: Bé tập nhảy dây
INSERT INTO activity.activities (id, title, summary, content, activity_type, age_from_months, age_to_months, materials, material_items, thumbnail_url, status, published_at, group_id, goal, safety_note, needs_adult, lyrics, duration_minutes, kdst_item)
SELECT 'e8d3f925-9083-5d0b-a74a-748b7f93586f', 'Bé tập nhảy dây', 'Bài vận động K-DST C04: Dùng dây có tay cầm, không quấn dây quanh cổ hoặc tay trẻ.', '**Kỹ năng phát triển:** Phối hợp tay – chân, Nhịp điệu, Sức bền

## Chuẩn bị
- **Không gian:** Sân rộng, phẳng, trần nhà đủ cao.
- **Tư thế:** Trẻ đứng, hai tay cầm hai đầu dây, dây ở phía sau chân.
- **Đồ dùng:** Một sợi dây nhảy vừa chiều cao trẻ.

## Các bước thực hiện
1. Chỉnh dây vừa người: trẻ đứng giữa dây, hai đầu dây kéo lên ngang nách.
2. Trẻ quay dây từ phía sau qua đầu ra phía trước; khi dây chạm sàn trước mặt thì bật nhảy qua bằng hai chân.
3. Lặp lại từng lần một; khi trẻ nhảy qua được 1 lần, khuyến khích nhảy liên tiếp 2–3 lần.

## Hướng dẫn của chuyên gia
- Tách động tác: tập quay dây ra trước rồi dừng, sau đó mới tập nhảy qua.
- Nhảy qua dây một lần là đạt yêu cầu của bài.

## Quay video để AI nhận xét
- Đặt điện thoại cố định ngang tầm hông bé, cách 2–3 m, quay ngang để thấy trọn người bé từ đầu đến chân.
- Quay 5–15 giây, mỗi video chỉ một lượt thực hiện, đủ sáng và chỉ có bé trong khung hình nếu được.
- Người lớn hỗ trợ đứng ngoài khung hình hoặc phía sau bé để không che cơ thể bé.

> Dùng dây có tay cầm, không quấn dây quanh cổ hoặc tay trẻ.

_Nguồn: bài vận động thô theo K-DST (C04), dữ liệu test dịch vụ AI._', 'play', 54, 71,
       'Một sợi dây nhảy vừa chiều cao trẻ.', ARRAY['Một sợi dây nhảy vừa chiều cao trẻ']::text[], NULL, 'published', now(),
       (SELECT id FROM activity.activity_groups WHERE code = 'gross_motor'), 'Kỹ năng phát triển: Phối hợp tay – chân, Nhịp điệu, Sức bền.', 'Dùng dây có tay cầm, không quấn dây quanh cổ hoặc tay trẻ.', true, NULL, 10, 'C04'
ON CONFLICT (id) DO NOTHING;
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT 'e8d3f925-9083-5d0b-a74a-748b7f93586f', 1, 'Chỉnh dây vừa người: trẻ đứng giữa dây, hai đầu dây kéo lên ngang nách.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = 'e8d3f925-9083-5d0b-a74a-748b7f93586f' AND step_number = 1);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT 'e8d3f925-9083-5d0b-a74a-748b7f93586f', 2, 'Trẻ quay dây từ phía sau qua đầu ra phía trước; khi dây chạm sàn trước mặt thì bật nhảy qua bằng hai chân.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = 'e8d3f925-9083-5d0b-a74a-748b7f93586f' AND step_number = 2);
INSERT INTO activity.activity_steps (activity_id, step_number, instruction, image_url) SELECT 'e8d3f925-9083-5d0b-a74a-748b7f93586f', 3, 'Lặp lại từng lần một; khi trẻ nhảy qua được 1 lần, khuyến khích nhảy liên tiếp 2–3 lần.', NULL WHERE NOT EXISTS (SELECT 1 FROM activity.activity_steps WHERE activity_id = 'e8d3f925-9083-5d0b-a74a-748b7f93586f' AND step_number = 3);
INSERT INTO activity.activity_domains (activity_id, domain_id) SELECT 'e8d3f925-9083-5d0b-a74a-748b7f93586f', id FROM criteria.developmental_domains WHERE code IN ('gross_motor') ON CONFLICT DO NOTHING;
