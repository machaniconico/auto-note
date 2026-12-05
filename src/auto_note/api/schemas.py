from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class HelloParams(Params):
    client_protocol: int = Field(alias="clientProtocol")
    client_version: str = Field(alias="clientVersion")


class DemoJobParams(Params):
    steps: int = Field(ge=1, le=100)
    interval_ms: int = Field(alias="intervalMs", ge=0, le=1000)


class CancelJobParams(Params):
    job_id: str = Field(alias="jobId")


class EchoParams(Params):
    text: str


Status = Literal["draft", "ready", "scheduled", "published"]
Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class ListArticlesParams(Params):
    query: str = ""
    status: Status | Literal["all"] = "all"
    sort: Literal["mtime_desc", "mtime_asc", "title_asc"] = "mtime_desc"
    limit: int = Field(default=500, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)


class ArticlePathParams(Params):
    path: str


class ArticleTextParams(ArticlePathParams):
    text: str


class SaveArticleParams(ArticleTextParams):
    base_hash: Hash | None = Field(alias="baseHash")


class CreateArticleParams(Params):
    title: str
    tags: list[str] | None = None
    template: str = "standard"


class ArticleHashParams(ArticlePathParams):
    base_hash: Hash = Field(alias="baseHash")


class SetStatusParams(ArticleHashParams):
    status: Status


class MarkPublishedParams(ArticleHashParams):
    url: str = ""


class CopyTextParams(ArticlePathParams):
    part: Literal["body", "tags", "full"]


class ListHistoryParams(ArticlePathParams):
    ensure_dir: bool = Field(default=False, alias="ensureDir")


class RevisionParams(ArticlePathParams):
    id: str


class PauseParams(Params):
    point: Literal["history.restore"]


class PublishReadyCheckParams(ArticlePathParams):
    helper: bool = False


class PublishReadyNextParams(ArticlePathParams):
    article_focus: bool = Field(default=False, alias="articleFocus")


class UpdateMetaParams(ArticleHashParams):
    title: str
    summary: str
    tags: str
    cover: str


class InsertImageParams(ArticlePathParams):
    source_abs_path: str = Field(alias="sourceAbsPath")
    alt_text: str = Field(alias="altText")
    optimize: bool = False


class SetCoverParams(ArticleHashParams):
    relative_path: str = Field(alias="relativePath")
