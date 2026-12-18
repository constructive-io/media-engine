"""Settings: every local choice in one place, read from the environment.

Nothing else in the engine reads an environment variable, expands a home
directory or names a database. A module that needs to know where something
lives, or which adapter to use, asks for a `Settings`.

| Variable                              | Meaning                                | Default                    |
| ------------------------------------- | -------------------------------------- | -------------------------- |
| `CONSTRUCTIVE_MEDIA_HOME`             | Root for everything the engine writes  | `~/.constructive-media`    |
| `CONSTRUCTIVE_MEDIA_WORK_DIR`         | Derived files; safe to delete          | `<home>/work`              |
| `CONSTRUCTIVE_MEDIA_MODELS_DIR`       | Models you downloaded                  | `<home>/models`            |
| `CONSTRUCTIVE_MEDIA_DATABASE_URL`     | `postgres://user:pass@host:port/name`  | the `PG*` variables        |
| `CONSTRUCTIVE_MEDIA_DEVICE`           | `auto`, `cpu`, `mps` or `cuda`         | `auto`                     |
| `CONSTRUCTIVE_MEDIA_ADAPTER_<SLOT>`   | Adapter to use for a slot              | the slot's default         |
| `CONSTRUCTIVE_MEDIA_MODEL_<SLOT>`     | Model that slot's adapter should load  | the adapter's default      |
| `CONSTRUCTIVE_MEDIA_URL_<SLOT>`       | Server that slot's adapter talks to    | none                       |
| `CONSTRUCTIVE_MEDIA_KEY_<SLOT>`       | Key to send that server, if it asks    | none                       |
| `CONSTRUCTIVE_MEDIA_EXTRA_<SLOT>`     | More to send it with each request, as a JSON object | none          |
| `CONSTRUCTIVE_MEDIA_READERS`          | The readers `media read` reads a page with, the main reader first, with commas between (`http:a-model,onnx`) | a served model, if the reading slot names one, and `onnx` |
| `CONSTRUCTIVE_MEDIA_LIBRARY_INDEX`    | Where libraries are found by name: folders or git addresses, with commas between; `none` for nowhere | `constructive-io/media-engine-libraries` |
| `CONSTRUCTIVE_MEDIA_BOILERPLATES`     | Where `media init` finds what a project starts from: a folder or a git address | `constructive-io/media-engine-boilerplates` |
| `CONSTRUCTIVE_MEDIA_HEARINGS`         | `off` to keep no hearing, so every recording is heard every time (`transcription.hearings`) | kept |
| `CONSTRUCTIVE_MEDIA_SCRATCH_DIR`      | Where temporary folders are made, each named for its process (`scratch`) | `constructive-media` in the system's temporary folder (`constructive-media-UID` in a shared one, as `/tmp`) |
| `CONSTRUCTIVE_MEDIA_SCRATCH_KEEP`     | `on` to leave every temporary folder where it is, to look into | off |
| `CONSTRUCTIVE_MEDIA_WORK_CAP_GB`      | How big each trimmed cache in the work folder may grow, in GB; `off` for no limit (`tidy`) | `20` |
| `CONSTRUCTIVE_MEDIA_WORK_CAP_<KIND>_GB` | The same for one cache, such as `WORK_CAP_PROXIES_GB` or `WORK_CAP_SPACES_GB` | `WORK_CAP_GB` |
| `CONSTRUCTIVE_MEDIA_SPACE`            | The space (`media space NAME`) that `render`, `export`, `pull`, `audition`, `ab` and `eval` with no `--out` write into: a name or a folder (`spaces`) | none: where each command always wrote |
| `CONSTRUCTIVE_MEDIA_AGENT`            | Who is running the engine, written into the spaces it makes; `AI_AGENT` is read too | none |
| `CONSTRUCTIVE_MEDIA_LISTEN_STOPPED_DB` | How loud the last moment of a line said by a voice is, in dB, above which the line was stopped and is said again (`audio.listen.ending`) | `-36` |
| `CONSTRUCTIVE_MEDIA_LISTEN_UNSURE_DB` | The level above which that last moment is noted as worth a listen; never over `LISTEN_STOPPED_DB` | `-45` |
| `CONSTRUCTIVE_MEDIA_LISTEN_SPEAKING_DB` | The level the moment before the last must be above for the line to have still been speech | `-40` |
| `CONSTRUCTIVE_MEDIA_LISTEN_PAUSE_S`   | How many seconds of quiet between two words is a pause worth a listen (`audio.listen.quiets`) | `0.2` |
| `CONSTRUCTIVE_MEDIA_LISTEN_PAUSE_DB`  | The level a line is under, in dB, to be quiet there | `-45` |
| `CONSTRUCTIVE_MEDIA_PERSON`           | Who a note added by hand is from (`media notes add`): a person's id, as `ada` or `person:ada` | `person:me` |
| `CONSTRUCTIVE_MEDIA_FLOOR`            | Where `media sweep` moves what was turned down (`notes.floor`): a folder; a file's place in it is its path from the folder the floor is in | the nearest `Cutting Room Floor` beside the folder swept or beside a folder it is in, else a new one beside it |
| `CONSTRUCTIVE_MEDIA_PHOTO_NOTES`      | Where a photograph's notes go when its faces are named (`faces.noted`): `store`, the engine's, by its hash, or `beside` it | `store` |

Without a database URL the standard `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`
and `PGDATABASE` are used, and the database is called `media`.
"""

from __future__ import annotations

import math
import os
import re
import stat
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any
from urllib.parse import unquote, urlsplit

ENV_PREFIX = "CONSTRUCTIVE_MEDIA_"
ADAPTER_PREFIX = ENV_PREFIX + "ADAPTER_"
MODEL_PREFIX = ENV_PREFIX + "MODEL_"
URL_PREFIX = ENV_PREFIX + "URL_"
KEY_PREFIX = ENV_PREFIX + "KEY_"
EXTRA_PREFIX = ENV_PREFIX + "EXTRA_"
DEFAULT_HOME = "~/.constructive-media"
DEFAULT_DATABASE = "media"
#: The index a library is looked for in by name, unless the environment says otherwise.
DEFAULT_INDEX = "constructive-io/media-engine-libraries"
#: Where `media init` finds its templates when it is not told.
DEFAULT_BOILERPLATES = "constructive-io/media-engine-boilerplates"
#: The folder in the system's temporary folder that every temporary folder is made in, unless told otherwise.
SCRATCH_NAME = "constructive-media"
#: Where an agent's session is named, when an agent runs the engine: what a space it made says made it.
SESSIONS = ("CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "CODEX_SESSION_ID")
#: How big each trimmed cache in the work folder may grow, in GB, unless told otherwise.
DEFAULT_WORK_CAP_GB = 20.0
_CAP = ENV_PREFIX + "WORK_CAP_"
_LISTEN = ENV_PREFIX + "LISTEN_"
#: What a line said by a voice is judged by when it is listened back to (`audio.listen`), unless told otherwise:
#: the levels of an ending, in dB under the top of the scale, and the length and the level of a pause.
DEFAULT_LISTEN: Mapping[str, float] = MappingProxyType({
    "stopped_db": -36.0, "unsure_db": -45.0, "speaking_db": -40.0, "pause_s": 0.2, "pause_db": -45.0})
#: The quietest level that can be asked for: under it is the silence a model pads a line with.
QUIETEST_DB = -90.0
_OFF = ("off", "no", "none", "0", "false")


def default_scratch() -> Path:
    """`constructive-media` in the system's temporary folder; in one every user shares (`/tmp`, with its sticky
    bit), `constructive-media-UID`, so one user's folder is never in another's way."""
    temp = Path(tempfile.gettempdir())
    try:
        shared = bool(temp.stat().st_mode & stat.S_ISVTX) and hasattr(os, "getuid")
    except OSError:
        shared = False
    return temp / (f"{SCRATCH_NAME}-{os.getuid()}" if shared else SCRATCH_NAME)


def _gb(name: str, raw: str | None, default: float | None) -> float | None:
    """A size in GB as it was written, None for no limit (`off`), or the default when nothing was written."""
    if raw is None or not raw.strip():
        return default
    if raw.strip().lower() in ("off", "none", "no"):
        return None
    try:
        gb = float(raw)
    except ValueError:
        raise SettingsError(f"{name} is a size in GB, or off; {raw!r} is neither") from None
    if not math.isfinite(gb) or gb < 0 or gb > 1 << 30:
        raise SettingsError(f"{name} is a size in GB, or off; {raw!r} is neither")
    return gb


def _listen(env: Mapping[str, str]) -> Mapping[str, float]:
    """What a line is judged by when it is listened back to: the defaults, with what `env` says laid over them."""
    marks = dict(DEFAULT_LISTEN)
    for mark in marks:
        name = _LISTEN + mark.upper()
        raw = env.get(name)
        if raw is None or not raw.strip():
            continue
        level = mark.endswith("_db")
        what = (f"a level in dB from {QUIETEST_DB:g} to 0, such as {DEFAULT_LISTEN[mark]:g}" if level
                else f"a length in seconds, more than 0, such as {DEFAULT_LISTEN[mark]:g}")
        try:
            value = float(raw)
        except ValueError:
            raise SettingsError(f"{name} is {what}; {raw!r} is not") from None
        if not math.isfinite(value) or not (QUIETEST_DB <= value <= 0 if level else value > 0):
            raise SettingsError(f"{name} is {what}; {raw!r} is not")
        marks[mark] = value
    if marks["unsure_db"] > marks["stopped_db"]:
        raise SettingsError(f"{_LISTEN}UNSURE_DB ({marks['unsure_db']:g}) is the lower of the two levels an ending "
                            f"is judged by, and is over {_LISTEN}STOPPED_DB ({marks['stopped_db']:g})")
    return MappingProxyType(marks)


class SettingsError(ValueError):
    """A setting has a value that cannot be used."""


@dataclass(frozen=True)
class Database:
    """Where the engine's PostgreSQL database is."""

    name: str = DEFAULT_DATABASE
    host: str = "localhost"
    port: int = 5432
    user: str = "postgres"
    password: str | None = field(default=None, repr=False)

    @classmethod
    def from_url(cls, url: str) -> Database:
        parts = urlsplit(url)
        if parts.scheme not in ("postgres", "postgresql"):
            raise SettingsError("the database URL must start with postgres:// or postgresql://")
        try:
            port = parts.port or 5432
        except ValueError:
            raise SettingsError("the database URL has a port that is not a number") from None
        return cls(
            name=unquote(parts.path.lstrip("/")) or DEFAULT_DATABASE,
            host=parts.hostname or "localhost",
            port=port,
            user=unquote(parts.username) if parts.username else "postgres",
            password=unquote(parts.password) if parts.password else None,
        )

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Database:
        port = env.get("PGPORT") or "5432"
        if not port.isdigit():
            raise SettingsError(f"PGPORT must be a number, got {port!r}")
        return cls(
            name=env.get("PGDATABASE") or DEFAULT_DATABASE,
            host=env.get("PGHOST") or "localhost",
            port=int(port),
            user=env.get("PGUSER") or "postgres",
            password=env.get("PGPASSWORD") or None,
        )


def _frozen() -> Mapping[str, str]:
    return MappingProxyType({})


@dataclass(frozen=True)
class Settings:
    """Where things live and which adapters and models are chosen."""

    home: Path
    work_dir: Path
    models_dir: Path
    database: Database = field(default_factory=Database)
    device: str = "auto"
    adapters: Mapping[str, str] = field(default_factory=_frozen)
    models: Mapping[str, str] = field(default_factory=_frozen)
    urls: Mapping[str, str] = field(default_factory=_frozen)
    #: Never shown: a key is a secret.
    keys: Mapping[str, str] = field(default_factory=_frozen, repr=False)
    extras: Mapping[str, str] = field(default_factory=_frozen)
    #: The indexes libraries are found in by name, the first to name one winning.
    indexes: tuple[str, ...] = ()
    #: Where `media init` finds what a project starts from.
    boilerplates: str = DEFAULT_BOILERPLATES
    #: The readers a page is read with, the main reader first, as `ADAPTER[:MODEL][@URL]`.
    readers: tuple[str, ...] = ()
    #: Whether each recording heard is kept, by its content, so it is never heard twice (`transcription.hearings`).
    #: Settings made by hand keep none unless told; those read from the environment do, unless it says `off`.
    hearings: bool = False
    #: Where temporary folders are made (`scratch`); None for `constructive-media` in the system's temporary folder.
    scratch_dir: Path | None = None
    #: Leave every temporary folder where it is, to look into, instead of removing it.
    scratch_keep: bool = False
    #: How big each trimmed cache in the work folder may grow, in GB (`tidy`); None for no limit.
    work_cap_gb: float | None = DEFAULT_WORK_CAP_GB
    #: The same for one cache by name (`proxies`), where it differs.
    work_caps: Mapping[str, float | None] = field(default_factory=_frozen)
    #: The space commands write their default outputs into (`spaces`): its name, or the path of its folder.
    space: str | None = None
    #: Who is running the engine, when it is an agent, and its session: written into the spaces it makes.
    agent: str | None = None
    session: str | None = None
    #: What a line said by a voice is judged by when it is listened back to: see `DEFAULT_LISTEN`.
    listen: Mapping[str, float] = field(default_factory=lambda: DEFAULT_LISTEN)
    #: Who a note added by hand is from (`media notes add`), as `ada` or `person:ada`.
    person: str | None = None
    #: Where a photograph's notes go when its faces are named: `store` (the engine's, by its hash) or `beside` it.
    photo_notes: str = "store"
    #: Where `media sweep` puts what was turned down (`notes.floor`); None for the nearest `Cutting Room Floor`.
    floor: Path | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Read settings from `env`, or from the process environment."""
        env = os.environ if env is None else env

        def value(name: str) -> str | None:
            return env.get(ENV_PREFIX + name) or None

        def path(name: str, default: Path) -> Path:
            raw = value(name)
            return Path(raw).expanduser() if raw else default

        def per_slot(prefix: str) -> Mapping[str, str]:
            return MappingProxyType({
                key[len(prefix):].lower(): chosen
                for key, chosen in env.items()
                if key.startswith(prefix) and chosen
            })

        home = Path(value("HOME") or DEFAULT_HOME).expanduser()
        index = value("LIBRARY_INDEX") or DEFAULT_INDEX
        indexes = () if index.strip().lower() in ("none", "off") else tuple(
            one.strip() for one in index.split(",") if one.strip())
        url = value("DATABASE_URL")
        return cls(
            home=home,
            work_dir=path("WORK_DIR", home / "work"),
            models_dir=path("MODELS_DIR", home / "models"),
            database=Database.from_url(url) if url else Database.from_env(env),
            device=(value("DEVICE") or "auto").lower(),
            adapters=per_slot(ADAPTER_PREFIX),
            models=per_slot(MODEL_PREFIX),
            urls=per_slot(URL_PREFIX),
            keys=per_slot(KEY_PREFIX),
            extras=per_slot(EXTRA_PREFIX),
            indexes=indexes,
            boilerplates=value("BOILERPLATES") or DEFAULT_BOILERPLATES,
            readers=tuple(one.strip() for one in (value("READERS") or "").split(",") if one.strip()),
            hearings=(value("HEARINGS") or "on").strip().lower() not in _OFF,
            **cls._scratch(env),
            space=value("SPACE"),
            agent=value("AGENT") or env.get("AI_AGENT") or ("claude-code" if env.get("CLAUDECODE") else None),
            person=value("PERSON"),
            photo_notes="beside" if (value("PHOTO_NOTES") or "").strip().lower() == "beside" else "store",
            floor=Path(value("FLOOR")).expanduser() if value("FLOOR") else None,
            session=next((env[name] for name in SESSIONS if env.get(name)), None),
            listen=_listen(env),
            work_cap_gb=_gb(_CAP + "GB", value("WORK_CAP_GB"), DEFAULT_WORK_CAP_GB),
            work_caps=MappingProxyType({
                key[len(_CAP):-len("_GB")].lower(): _gb(key, raw, None)
                for key, raw in env.items()
                if key.startswith(_CAP) and key.endswith("_GB") and len(key) > len(_CAP + "_GB") and raw.strip()
            }),
        )

    @staticmethod
    def _scratch(env: Mapping[str, str]) -> dict[str, Any]:
        raw = env.get(ENV_PREFIX + "SCRATCH_DIR") or None
        if raw and re.search(r"[\s'\"\\]", raw):
            # Programs the engine runs are handed paths in it inside their own command lines.
            raise SettingsError(f"{ENV_PREFIX}SCRATCH_DIR names a folder with no spaces, quotes or backslashes: {raw!r}")
        keep = (env.get(ENV_PREFIX + "SCRATCH_KEEP") or "off").strip().lower() not in _OFF
        return {"scratch_dir": Path(raw).expanduser() if raw else default_scratch(), "scratch_keep": keep}

    @classmethod
    def for_scratch(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Settings with only where temporary folders go read from `env`: for the scratch folder, when another
        setting is wrong and the command that reads it is the one to say so."""
        env = os.environ if env is None else env
        home = Path(DEFAULT_HOME).expanduser()
        return cls(home=home, work_dir=home / "work", models_dir=home / "models", **cls._scratch(env))

    @property
    def scratch(self) -> Path:
        """The folder every temporary folder is made in."""
        return self.scratch_dir or default_scratch()

    def cap(self, kind: str) -> int | None:
        """How many bytes the work folder's `kind` cache may hold, or None for no limit."""
        gb = self.work_caps[kind] if kind in self.work_caps else self.work_cap_gb
        return None if gb is None else int(gb * (1 << 30))

    def adapter(self, slot: str) -> str | None:
        """The adapter chosen for `slot`, or None to use the slot's default."""
        return self.adapters.get(slot)

    def model(self, slot: str) -> str | None:
        """The model chosen for `slot`, or None to use the adapter's default."""
        return self.models.get(slot)

    def url(self, slot: str) -> str | None:
        """The server the adapter for `slot` talks to, for adapters that talk to one."""
        return self.urls.get(slot)

    def key(self, slot: str) -> str | None:
        """The key to send that server, or None when it asks for none."""
        return self.keys.get(slot)

    def extra(self, slot: str) -> str | None:
        """What else that server is to be sent with each request, as it was written."""
        return self.extras.get(slot)
