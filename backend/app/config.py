from pathlib import Path
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def split_list(text: str) -> list[str]:
    """Turn a comma-separated setting into a list without blanks."""
    return [item.strip() for item in text.split(",") if item.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", ".env.local"), extra="ignore", case_sensitive=False)

    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'database' / 'hospital.db').as_posix()}"
    jwt_secret: str
    jwt_expire_minutes: int = 480
    session_idle_minutes: int = 30
    cookie_secure: bool = True
    password_scrypt_n: int = 32768
    cors_origins: str = "http://localhost:8501,http://127.0.0.1:8501"
    hospital_name: str = "City General Hospital"
    hospital_code: str = "CGH"
    admin_username: str = "admin"
    admin_password: str | None = None
    ocr_space_api_key: str | None = None
    ocr_space_url: str = "https://api.ocr.space/parse/image"
    ocr_space_engine: int = 3
    ocr_space_max_kb: int = 1000
    upload_dir: str = "backend/uploads"
    max_upload_mb: int = 20
    fhir_validator_jar: str = "backend/tools/validator_cli.jar"
    java_path: str | None = None
    fhir_tx_server: str = "https://tx.fhir.org"
    abdm_hip_id: str | None = None
    abdm_hiu_id: str | None = None
    allow_staff_consent_simulation: bool = False
    record_sealing_key: str | None = None
    record_sealing_old_keys: str = ""
    portal_password: str | None = None

    @field_validator("jwt_secret")
    @classmethod
    def check_jwt_secret(cls, value: str) -> str:
        if len(value) < 32 or value.lower().startswith("change-me"):
            raise ValueError("JWT_SECRET must be at least 32 characters and cannot use the example value")
        return value

    @field_validator("password_scrypt_n")
    @classmethod
    def check_scrypt_cost(cls, value: int) -> int:
        # A power of two has exactly one bit set, so value & (value - 1) is zero.
        if value < 16384 or (value & (value - 1)) != 0:
            raise ValueError("PASSWORD_SCRYPT_N must be a power of two and at least 16384")
        return value

    @field_validator("record_sealing_key")
    @classmethod
    def check_sealing_key(cls, value: str | None) -> str | None:
        if value and len(value) < 32:
            raise ValueError("RECORD_SEALING_KEY must contain at least 32 characters")
        return value

    @field_validator("record_sealing_old_keys")
    @classmethod
    def check_old_sealing_keys(cls, value: str) -> str:
        for key in split_list(value):
            if len(key) < 32:
                raise ValueError("Every RECORD_SEALING_OLD_KEYS entry must contain at least 32 characters")
        return value

    @property
    def record_sealing_old_key_list(self) -> list[str]:
        return split_list(self.record_sealing_old_keys)

    @property
    def cors_origin_list(self) -> list[str]:
        return split_list(self.cors_origins)


settings = Settings()
