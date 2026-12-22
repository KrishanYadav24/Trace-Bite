from dataclasses import dataclass
from pathlib import Path
import os


@dataclass(frozen=True)
class Settings:
    database_url: str | None
    environment: str
    origin: str
    private_directory: Path
    max_upload_size: int = 5 * 1024 * 1024

    @property
    def secure_cookies(self) -> bool:
        return self.environment != "development"

    @classmethod
    def from_environment(cls):
        return cls(
            os.getenv("TRACE_BITE_DATABASE_URL"),
            os.getenv("TRACE_BITE_ENV", "production"),
            os.getenv("TRACE_BITE_ORIGIN", "https://localhost").rstrip("/"),
            Path(os.getenv("TRACE_BITE_PRIVATE_DIR", ".private")),
        )
