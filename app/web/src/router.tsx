import {
  createHashHistory,
  createRootRoute,
  createRoute,
  createRouter,
  Link,
  Outlet,
} from "@tanstack/react-router";
import { Appearance } from "./components/appearance";
import { StatusBar } from "./components/status-bar";
import { Card } from "./components/ui/card";
import { useConnection, useSidecarConnection } from "./connection";
import { ArticlesPage } from "./features/articles/ArticlesPage";
import { ChecksPage } from "./features/checks/ChecksPage";

const home = { path: "/", label: "ホーム" } as const;
const pages = [
  { path: "/first-run", label: "初回" },
  { path: "/articles", label: "記事" },
  { path: "/ideas", label: "アイデア" },
  { path: "/schedule", label: "予定" },
  { path: "/checks", label: "チェック" },
  { path: "/settings", label: "設定" },
  { path: "/diagnostics", label: "診断" },
  { path: "/help", label: "ヘルプ" },
] as const;

function Placeholder({ title }: { title: string }) {
  return (
    <section className="page" aria-labelledby="page-title">
      <h1 id="page-title">{title}</h1>
      <Card className="empty-state">
        <p>準備中</p>
      </Card>
    </section>
  );
}

function Layout() {
  useSidecarConnection();
  const fatal = useConnection((connection) => connection.fatal);

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">auto-note</div>
        <nav aria-label="メインナビゲーション">
          {[home, ...pages].map(({ path, label }) => (
            <Link key={path} to={path} activeOptions={{ exact: true }}>{label}</Link>
          ))}
        </nav>
        <Appearance />
      </aside>
      <main className="workspace">
        {fatal && <div className="fatal-banner" role="alert">{fatal.message}</div>}
        <Outlet />
      </main>
    </div>
  );
}

const root = createRootRoute({ component: Layout });
const homeRoute = createRoute({
  getParentRoute: () => root,
  path: home.path,
  component: () => (
    <>
      <Placeholder title={home.label} />
      <StatusBar />
    </>
  ),
});
function pageFor(path: string, label: string) {
  if (path === "/articles") return ArticlesPage;
  if (path === "/checks") return ChecksPage;
  return () => <Placeholder title={label} />;
}
const routes = pages.map(({ path, label }) =>
  createRoute({
    getParentRoute: () => root,
    path,
    component: pageFor(path, label),
  }),
);

export const router = createRouter({
  routeTree: root.addChildren([homeRoute, ...routes]),
  history: createHashHistory(),
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
