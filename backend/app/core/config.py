from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = 'development'
    postgres_db: str = 'aivoa'
    postgres_user: str = 'aivoa_user'
    postgres_password: str = 'aivoa_password'
    postgres_host: str = 'localhost'
    postgres_port: int = 5433
    groq_api_key: str = ''
    groq_model: str = 'gemma2-9b-it'

    jwt_secret_key: str = ''
    jwt_algorithm: str = 'HS256'
    jwt_expire_minutes: int = 60 * 8

    initial_admin_email: str = ''
    initial_admin_password: str = ''
    initial_admin_name: str = 'System Administrator'

    upload_dir: str = './uploads'
    max_upload_size_mb: int = 10

    cors_origins: str = 'http://localhost:5173'

    model_config = SettingsConfigDict(env_file='.env', extra='ignore')


@lru_cache
def get_settings() -> Settings:
    return Settings()
