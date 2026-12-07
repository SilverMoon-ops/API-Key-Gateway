import socket
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://gateway:gateway@localhost:5432/gateway"
    redis_url: str = "redis://localhost:6379/0"
    # Secrets have no default on purpose: the app must not start without them.
    key_pepper: str = Field(min_length=16)
    admin_token: str = Field(min_length=16)
    # Shown by /healthz so we can see the load balancer spreading requests.
    instance_id: str = Field(default_factory=socket.gethostname)


@lru_cache
def get_settings() -> Settings:
    return Settings()
