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
