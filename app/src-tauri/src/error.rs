use serde::{Deserialize, Serialize};
use serde_json::Value;
use uuid::Uuid;

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum ErrorKind {
    Parse,
    Validation,
    NotFound,
    Conflict,
    ArticleParse,
    Io,
    BrowserLoginRequired,
    BrowserSelector,
    BrowserTimeout,
    Cancelled,
    SidecarRestarted,
    Internal,
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct RpcErrorData {
    pub kind: ErrorKind,
    pub message: String,
    pub hint: Option<String>,
    pub retryable: bool,
    pub trace_id: String,
    pub details: Option<Value>,
}

impl RpcErrorData {
    pub(crate) fn new(kind: ErrorKind, message: &str, retryable: bool) -> Self {
        Self {
            kind,
            message: message.into(),
            hint: None,
            retryable,
            trace_id: Uuid::new_v4().simple().to_string(),
            details: None,
        }
    }

    pub(crate) fn restarted() -> Self {
        Self::new(
            ErrorKind::SidecarRestarted,
            "サイドカーが再起動しました",
            true,
        )
    }

    pub(crate) fn no_response() -> Self {
        Self::new(ErrorKind::Internal, "応答がありませんでした", true)
    }

    pub(crate) fn closed() -> Self {
        Self::new(ErrorKind::Cancelled, "サイドカーを終了しています", false)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn io_error_round_trips() {
        let wire = json!({
            "kind": "io",
            "message": "ファイル操作に失敗しました。",
            "hint": null,
            "retryable": true,
            "traceId": "1234567890abcdef1234567890abcdef",
            "details": null
        });

        let error: RpcErrorData = serde_json::from_value(wire.clone()).unwrap();

        assert_eq!(error.kind, ErrorKind::Io);
        assert!(error.retryable);
        assert_eq!(serde_json::to_value(error).unwrap(), wire);
    }
}
