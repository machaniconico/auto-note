import { queryOptions, useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { create } from "zustand";
import { onFatal, rpc, type Hello, type RpcError } from "./rpc/client";

interface Connection {
  status: "connecting" | "connected" | "disconnected";
  fatal: RpcError | null;
}

export const useConnection = create<Connection>(() => ({
  status: "connecting",
  fatal: null,
}));

export const sidecarStatusQuery = queryOptions<Hello, RpcError>({
  queryKey: ["system.status"],
  queryFn: () => rpc<Hello>("system.status"),
  retry: false,
  staleTime: 4000,
  refetchInterval: (query) => (query.state.error?.details?.fatal === true ? false : 5000),
});

function showFatal(error: RpcError) {
  useConnection.setState({ status: "disconnected", fatal: error });
}

export function useSidecarConnection() {
  const { status, error } = useQuery(sidecarStatusQuery);

  useEffect(() => {
    let active = true;
    const subscription = onFatal((fatal) => {
      if (active) showFatal(fatal);
    }).catch(() => undefined);

    return () => {
      active = false;
      void subscription.then((unlisten) => unlisten?.()).catch(() => undefined);
    };
  }, []);

  useEffect(() => {
    if (error?.details?.fatal === true) {
      showFatal(error);
    } else if (!useConnection.getState().fatal) {
      const connection = { pending: "connecting", success: "connected", error: "disconnected" } as const;
      useConnection.setState({ status: connection[status] });
    }
  }, [error, status]);
}
