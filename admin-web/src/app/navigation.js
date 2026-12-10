// Menu admin. Mỗi mục gắn với:
//  - permission: mã trong admin.permissions — admin thiếu quyền sẽ không thấy mục đó
//  - tables: bảng DB mà màn hình quản lý (ai_* nằm ở database AI, gọi qua backend)
//  - actions: chức năng cần có — màn chưa dựng sẽ hiển thị danh sách này làm đặc tả
export const navGroups = [
  {
    label: "TỔNG QUAN",
    items: [
      { path: "/", label: "Dashboard", icon: "grid" },
    ],
  },
  {
    label: "NỘI DUNG CHUYÊN MÔN",
    items: [
      {
        path: "/assessment", label: "Bộ câu hỏi", icon: "clipboard", permission: "assessment.read",
        description: "Bộ câu hỏi đánh giá theo mốc tuổi.",
        tables: ["assessment.question_sets", "assessment.content_items", "assessment.content_revisions"],
        actions: ["Tạo bộ câu hỏi nháp", "Xem nội dung theo bộ và phiên bản", "Quản lý trạng thái hiển thị"],
      },
      {
        path: "/activities", label: "Hoạt động & nhóm", icon: "spark", permission: "activity.write",
        description: "Thư viện hoạt động hỗ trợ phát triển và 6 nhóm hiển thị trên mobile (F09, F20).",
        tables: ["activity.activity_groups", "activity.activities", "activity.activity_domains", "activity.activity_steps", "activity.activity_media"],
        actions: ["Quản lý nhóm: tên, emoji, màu, kiểu màn chi tiết (move / music / story)", "Soạn hoạt động: độ tuổi, thời lượng, mục tiêu, chuẩn bị, các bước, lưu ý an toàn", "Lời bài hát (music), đoạn truyện + câu hỏi gợi ý (story)", "Gắn lĩnh vực phát triển, upload ảnh / video / audio", "Draft → published → hidden"],
      },
      {
        path: "/health", label: "Tiêm chủng", icon: "heart", permission: "health.write",
        description: "Danh mục vắc xin, lịch tiêm TCMR",
        tables: ["health.vaccines", "health.vaccine_schedules", "health.tooth_references"],
        actions: ["Danh mục vắc xin TCMR / dịch vụ", "Lịch tiêm: mũi, nhãn liều, độ tuổi, khoảng cách tối thiểu"],
      },
    ],
  },
];

export const allNavItems = navGroups.flatMap((group) => group.items);

// Không nằm trong menu — mở từ góc tài khoản ở sidebar
export const accountItem = { path: "/account", label: "Tài khoản của tôi", icon: "settings" };
