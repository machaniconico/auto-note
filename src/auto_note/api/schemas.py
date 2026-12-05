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
