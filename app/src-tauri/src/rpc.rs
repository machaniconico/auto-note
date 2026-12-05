use std::{
    collections::{HashMap, HashSet},
    fmt, io, mem,
    sync::{
        Arc, Mutex,
        atomic::{AtomicU64, Ordering},
    },
    time::Duration,
};

use serde::{
    Deserialize, Deserializer, Serialize,
    de::{IgnoredAny, MapAccess, Visitor},
};
use serde_json::{Value, json};
use tokio::{
    io::{AsyncBufRead, AsyncBufReadExt, AsyncWrite, AsyncWriteExt},
    sync::{mpsc, oneshot},
    time::timeout,
};

use crate::error::{ErrorKind, RpcErrorData};

const MAX_LINE_BYTES: usize = 16 * 1024 * 1024;
type Reply = Result<Value, RpcErrorData>;

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
pub struct Notification {
    pub method: String,
    pub params: Value,
}

#[derive(Debug, PartialEq, Eq)]
enum Frame {
    Line(Vec<u8>),
    Oversized,
}

async fn read_frame(reader: &mut (impl AsyncBufRead + Unpin)) -> io::Result<Option<Frame>> {
    let mut line = Vec::new();
    let mut oversized = false;
    loop {
        let chunk = reader.fill_buf().await?;
        if chunk.is_empty() {
            return Ok(if oversized {
                Some(Frame::Oversized)
            } else if line.is_empty() {
                None
            } else {
                Some(Frame::Line(line))
            });
        }

        let newline = chunk.iter().position(|&byte| byte == b'\n');
        let len = newline.unwrap_or(chunk.len());
        if !oversized && line.len() + len <= MAX_LINE_BYTES {
            line.extend_from_slice(&chunk[..len]);
        } else {
            oversized = true;
            line.clear();
        }
        reader.consume(len + usize::from(newline.is_some()));
        if newline.is_some() {
            return Ok(Some(if oversized {
                Frame::Oversized
            } else {
                Frame::Line(line)
            }));
        }
    }
}

#[derive(Default)]
struct Requests {
    pending: HashMap<u64, oneshot::Sender<Reply>>,
    closed: Option<RpcErrorData>,
    running_jobs: HashSet<String>,
}

struct Pending<'a> {
    id: u64,
    requests: &'a Mutex<Requests>,
}

impl Drop for Pending<'_> {
    fn drop(&mut self) {
        self.requests.lock().unwrap().pending.remove(&self.id);
    }
}

#[derive(Clone)]
pub(crate) struct Rpc {
    next_id: Arc<AtomicU64>,
    requests: Arc<Mutex<Requests>>,
    output: mpsc::Sender<Vec<u8>>,
}

impl Rpc {
    pub(crate) fn new() -> (Self, mpsc::Receiver<Vec<u8>>) {
        let (output, outgoing) = mpsc::channel(16);
        let rpc = Self {
            next_id: Arc::new(AtomicU64::new(1)),
            requests: Arc::default(),
            output,
        };
        (rpc, outgoing)
    }

    pub(crate) async fn request(&self, method: &str, params: Value, limit: Duration) -> Reply {
        if !params.is_object() {
            return Err(RpcErrorData::new(
                ErrorKind::Validation,
                "params はオブジェクトで指定してください",
                false,
            ));
        }

        let id = self.next_id.fetch_add(1, Ordering::Relaxed);
        let message = encode_line(&json!({
            "jsonrpc": "2.0", "id": id, "method": method, "params": params
        }));
        if message.len() > MAX_LINE_BYTES + 1 {
            return Err(RpcErrorData::new(
                ErrorKind::Parse,
                "リクエストが 16 MiB を超えています",
                false,
            ));
        }

        let (sender, receiver) = oneshot::channel();
        {
            let mut requests = self.requests.lock().unwrap();
            if let Some(error) = &requests.closed {
                return Err(error.clone());
            }
            requests.pending.insert(id, sender);
        }
        let _pending = Pending {
            id,
            requests: &self.requests,
        };

        timeout(limit, async {
            if self.output.send(message).await.is_err() {
                self.close(RpcErrorData::restarted());
            }
            receiver
                .await
                .unwrap_or_else(|_| Err(RpcErrorData::restarted()))
        })
        .await
        .unwrap_or_else(|_| Err(RpcErrorData::no_response()))
    }

    pub(crate) fn close(&self, error: RpcErrorData) {
        let mut requests = self.requests.lock().unwrap();
        if requests.closed.is_some() {
            return;
        }
        for (_, sender) in requests.pending.drain() {
            let _ = sender.send(Err(error.clone()));
        }
        requests.closed = Some(error);
    }

    pub(crate) async fn read(
        &self,
        mut reader: impl AsyncBufRead + Unpin,
        notify: impl Fn(Notification),
    ) {
        loop {
            let message = match read_frame(&mut reader).await {
                Ok(Some(Frame::Line(line))) => match serde_json::from_slice::<Value>(&line) {
                    Ok(message) => {
                        self.dispatch(&message, &notify);
                        continue;
                    }
                    Err(error) => {
                        let message = "サイドカーの応答を JSON として読み取れません";
                        tracing::warn!(%error, "{message}");
                        if let Some(id) = response_id(&line)
                            && self.complete(
                                id,
                                Err(RpcErrorData::new(ErrorKind::Internal, message, false)),
                            )
                        {
                            continue;
                        }
                        message
                    }
                },
                Ok(Some(Frame::Oversized)) => {
                    let message = "サイドカーの応答が 16 MiB を超えています";
                    tracing::warn!(message);
                    message
                }
                Ok(None) => break,
                Err(error) => {
                    tracing::warn!(%error, "sidecar stdout read failed");
                    break;
                }
            };

            let data = RpcErrorData::new(ErrorKind::Parse, message, false);
            let frame = encode_line(&json!({
                "jsonrpc": "2.0", "id": null,
                "error": { "code": -32700, "message": message, "data": data }
            }));
            if let Err(error) = self.output.send(frame).await {
                tracing::warn!(%error, "could not send parse error to sidecar");
            }
        }
        self.close(RpcErrorData::restarted());
    }

    fn complete(&self, id: u64, reply: Reply) -> bool {
        let mut requests = self.requests.lock().unwrap();
        let Some(sender) = requests.pending.remove(&id) else {
            return false;
        };
        if let Ok(result) = &reply
            && let Some(job_id) = result.get("jobId").and_then(Value::as_str)
        {
            requests.running_jobs.insert(job_id.to_owned());
        }
        let _ = sender.send(reply);
        true
    }

    pub(crate) fn take_running_jobs(&self) -> HashSet<String> {
        mem::take(&mut self.requests.lock().unwrap().running_jobs)
    }

    fn dispatch(&self, message: &Value, notify: &impl Fn(Notification)) {
        if message["jsonrpc"] != "2.0" {
            tracing::warn!("sidecar sent an invalid JSON-RPC envelope");
            return;
        }
        if let Some(id) = message["id"].as_u64() {
            let reply = match (message.get("result"), message.get("error")) {
                (Some(result), None) => Ok(result.clone()),
                (None, Some(error)) => {
                    let data = serde_json::from_value(error["data"].clone()).unwrap_or_else(|_| {
                        RpcErrorData::new(
                            ErrorKind::Internal,
                            "サイドカーのエラー応答が不正です",
                            false,
                        )
                    });
                    Err(data)
                }
                _ => Err(RpcErrorData::new(
                    ErrorKind::Internal,
                    "サイドカーの応答が不正です",
                    false,
                )),
            };
            self.complete(id, reply);
        } else if message.get("id").is_none()
            && let Some(method) = message["method"].as_str()
        {
            let params = message.get("params").cloned().unwrap_or_else(|| json!({}));
            if method == "job.done"
                && let Some(job_id) = params["jobId"].as_str()
            {
                self.requests.lock().unwrap().running_jobs.remove(job_id);
            }
            notify(Notification {
                method: method.into(),
                params,
            });
        }
    }

    pub(crate) async fn write(
        &self,
        mut writer: impl AsyncWrite + Unpin,
        mut outgoing: mpsc::Receiver<Vec<u8>>,
    ) {
        while let Some(message) = outgoing.recv().await {
            if let Err(error) = writer.write_all(&message).await {
                tracing::warn!(%error, "sidecar stdin write failed");
                self.close(RpcErrorData::restarted());
                break;
            }
        }
    }
}

// Recover a top-level ID when the response body cannot be decoded.
fn response_id(line: &[u8]) -> Option<u64> {
    struct ResponseId(Option<u64>);

    impl<'de> Visitor<'de> for &mut ResponseId {
        type Value = ();

        fn expecting(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
            formatter.write_str("a JSON-RPC response object")
        }

        fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<(), A::Error> {
            while let Some(key) = map.next_key::<String>()? {
                if key == "id" {
                    self.0 = Some(map.next_value()?);
                    break;
                }
                map.next_value::<IgnoredAny>()?;
            }
            Ok(())
        }
    }

    let mut id = ResponseId(None);
    // The parser can reject the remainder of the object after the visitor finds the ID.
    let _ = serde_json::Deserializer::from_slice(line).deserialize_map(&mut id);
    id.0
}

fn encode_line(value: &Value) -> Vec<u8> {
    let mut line = serde_json::to_vec(value).expect("a JSON value is serializable");
    line.push(b'\n');
    line
}

#[cfg(test)]
mod tests {
    use tokio::io::BufReader;

    use super::*;

    #[tokio::test]
    async fn framing_splits_multibyte_across_chunks() {
        let line = "{\"message\":\"日本語🌿\"}";
        let input = format!("{line}\n");
        let mut reader = BufReader::with_capacity(1, input.as_bytes());
        let Some(Frame::Line(frame)) = read_frame(&mut reader).await.unwrap() else {
            panic!("expected a line");
        };
        assert_eq!(std::str::from_utf8(&frame).unwrap(), line);
        assert_eq!(read_frame(&mut reader).await.unwrap(), None);
    }

    #[tokio::test]
    async fn framing_drops_oversized_line() {
        let mut input = vec![b'x'; MAX_LINE_BYTES];
        input.push(b'\n');
        input.extend(std::iter::repeat_n(b'x', MAX_LINE_BYTES + 1));
        input.extend_from_slice(b"\n{}\n");
        let mut reader = BufReader::new(input.as_slice());

        assert!(matches!(
            read_frame(&mut reader).await.unwrap(),
            Some(Frame::Line(line)) if line.len() == MAX_LINE_BYTES
        ));
        assert_eq!(
            read_frame(&mut reader).await.unwrap(),
            Some(Frame::Oversized)
        );
        assert_eq!(
            read_frame(&mut reader).await.unwrap(),
            Some(Frame::Line(b"{}".to_vec()))
        );
        assert_eq!(read_frame(&mut reader).await.unwrap(), None);
    }
}
