"""Load config/site.toml and check that every key of the contract (§11) exists."""

import tomllib

REQUIRED = {
    "site": ["name", "base_url", "language", "timezone", "contact_email"],
    "owner": ["name", "tax_id", "address"],
    "adsense": ["publisher_id"],
    "ai": [
        "provider",
        "model",
        "max_articles_per_day",
        "max_tokens_per_day",
        "min_seconds_between_calls",
    ],
    "sources": ["placsp_max_pages", "bdns_max_pages", "bdns_max_detail", "timeout_seconds"],
    "deploy": ["provider", "project_name", "production_branch"],
    "github": ["repository", "workflow"],
}


class ConfigError(Exception):
    def __init__(self, message, missing=()):
        super().__init__(message)
        self.missing = list(missing)


def load(path):
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except OSError as e:
        raise ConfigError(f"cannot read config {path}: {e}") from e
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"invalid TOML in {path}: {e}") from e
    missing = []
    for table, keys in REQUIRED.items():
        section = data.get(table)
        for key in keys:
            if not isinstance(section, dict) or key not in section:
                missing.append(f"{table}.{key}")
    if missing:
        raise ConfigError(f"missing keys in {path}: {', '.join(missing)}", missing)
    return data
