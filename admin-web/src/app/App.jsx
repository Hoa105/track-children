import React, { useEffect, useState } from "react";
import { navGroups, allNavItems, accountItem } from "./navigation.js";
import { navigate, useHashRoute } from "../core/useHashRoute.js";
import { AuthProvider, useAuth } from "../core/auth.jsx";
import { can, initialsOf, roleLabel } from "../core/session.js";
import Icon from "../shared/Icon.jsx";
import { FirstLoginPasswordPage, LoginPage } from "../features/auth/AuthPages.jsx";
import DashboardPage from "../features/dashboard/DashboardPage.jsx";
import AccountPage from "../features/account/AccountPage.jsx";
import VaccinationPage from "../features/health/VaccinationPage.jsx";
import ActivitiesPage from "../features/activities/ActivitiesPage.jsx";
import ActivityDetailPage from "../features/activities/ActivityDetailPage.jsx";
import AssessmentPage from "../features/assessment/AssessmentPage.jsx";

const pages = {
  "/": DashboardPage,
  "/activities": ActivitiesPage,
  "/health": VaccinationPage,
  "/assessment": AssessmentPage,
  "/criteria": AssessmentPage,
  "/account": AccountPage,
};

// Trang chi tiết: #/activities/:id … — cần quyền của mục cha, cộng thêm permission riêng nếu có
const detailPages = {
  "/assessment": { Page: AssessmentPage },
  "/activities": { Page: ActivityDetailPage },
};

// Trang không cần đăng nhập
const publicPaths = ["/login"];

export default function App() {
  return <AuthProvider><Router /></AuthProvider>;
}

function Router() {
  const { path } = useHashRoute();
  const { admin, loading } = useAuth();
  const isPublic = publicPaths.includes(path);

  useEffect(() => {
    if (loading) return;
    if (!admin && !isPublic) navigate("/login");
    if (admin && path === "/login") navigate("/");
  }, [admin, loading, isPublic, path]);

  if (loading) return <div className="auth-shell" role="status">Đang kiểm tra phiên đăng nhập…</div>;
  if (!admin) return <LoginPage />;
  if (admin.mustChangePassword) return <FirstLoginPasswordPage />;
  return <Shell path={path} />;
}

function Shell({ path: requestedPath }) {
  const path = /^\/(?:assessment-advice|assessment\/advice)(?:\/|$)/.test(requestedPath) ? "/assessment" : requestedPath;
  const { admin, logout } = useAuth();
  const [toast, setToast] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);

  const exact = [...allNavItems, accountItem].find((navItem) => navItem.path === path);
  const parent = exact ? null : allNavItems.find((navItem) => navItem.path !== "/" && path.startsWith(`${navItem.path}/`));
  const item = exact ?? parent ?? allNavItems[0];
  const detailId = parent && detailPages[parent.path] ? decodeURIComponent(path.slice(parent.path.length + 1)) : null;
  const detail = detailId ? detailPages[item.path] : null;
  const missingPermission = [item.permission, detail?.permission].find((permission) => !can(admin, permission));
  const Page = detail ? detail.Page : pages[item.path] ?? DashboardPage;

  function notify(message) {
    setToast(message);
    window.setTimeout(() => setToast(""), 2800);
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><span>+</span></div>
          <div><strong>track<span>children</span></strong><small>ADMIN CONSOLE</small></div>
        </div>
        <nav>
          {navGroups.map((group) => {
            const items = group.items.filter((navItem) => can(admin, navItem.permission));
            if (items.length === 0) return null;
            return <div className="nav-group" key={group.label}><p>{group.label}</p>{items.map((navItem) => <button className={`nav-item ${item.path === navItem.path ? "active" : ""}`} key={navItem.path} onClick={() => navigate(navItem.path)}><Icon name={navItem.icon} /><span>{navItem.label}</span></button>)}</div>;
          })}
        </nav>
        <div className="sidebar-footer">
          {menuOpen && <div className="account-menu" onMouseLeave={() => setMenuOpen(false)}>
            <button onClick={() => { setMenuOpen(false); navigate("/account"); }}><Icon name="settings" size={15} />Tài khoản của tôi</button>
            <button className="danger" onClick={logout}><Icon name="arrow" size={15} />Đăng xuất</button>
          </div>}
          <div className="admin-mini"><div className="avatar avatar-blue">{initialsOf(admin.fullName)}</div><div><b>{admin.fullName}</b><span>{roleLabel(admin.role)}</span></div><button aria-label="Tùy chọn tài khoản" aria-expanded={menuOpen} onClick={() => setMenuOpen((open) => !open)}><Icon name="more" size={17} /></button></div>
        </div>
      </aside>
      <main className="main-content">
        <header className="topbar"><div className="breadcrumb"><span>Quản trị</span><i>/</i>{detailId ? <><button className="breadcrumb-link" onClick={() => navigate(item.path)}>{item.label}</button><i>/</i><b>Chi tiết</b></> : <b>{item.label}</b>}</div><div className="top-actions"><button className="top-avatar avatar-blue" title="Tài khoản của tôi" onClick={() => navigate("/account")}>{initialsOf(admin.fullName)}</button></div></header>
        <div className="page">
          {!missingPermission
            ? <Page key={detailId ?? item.path} item={item} id={detailId} onNotify={notify} />
            : <div className="panel empty-state"><h2>Không có quyền truy cập</h2><p>Vai trò của bạn chưa được cấp quyền <code>{missingPermission}</code>.</p></div>}
        </div>
      </main>
      {toast && <div className="toast"><span>✓</span>{toast}</div>}
    </div>
  );
}
