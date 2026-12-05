import { useQuery } from "@tanstack/react-query";
import { sidecarStatusQuery, useConnection } from "@/connection";

const labels = {
  connecting: "接続中",
  connected: "接続済み",
  disconnected: "切断",
};

export function StatusBar() {
  const { data } = useQuery(sidecarStatusQuery);
  const status = useConnection((connection) => connection.status);

  return (
    <footer className="status-bar" aria-label="サイドカーの状態">
      <span className="status-connection" role="status">
        <span className="status-dot" data-status={status} aria-hidden="true" />
        {labels[status]}
      </span>
      {data && <span className="status-version">バージョン {data.appVersion}</span>}
    </footer>
  );
}
