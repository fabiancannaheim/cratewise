"""The own genre tree, the genre map and track genres (M15, docs/PLAN_GENRES.md 10)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db
from cratewise.core import (
    genre_address,
    genre_history,
    genre_space,
    genre_time,
    genres,
    record_bags,
)
from cratewise.core.tracks import LIST_COLUMNS

Layer = Literal["shown", "public"]
router = APIRouter(prefix="/api", tags=["genres"])

Conn = Annotated[sqlite3.Connection, Depends(db)]


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except genres.LoopError as e:
        raise HTTPException(409, {"message": str(e), "path": e.path}) from e
    except genres.GenreError as e:
        raise HTTPException(400, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


class NewGenre(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    parents: list[int] = []
    aliases: list[str] = []


class GenreChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=1000)
    bpm_hint: tuple[float, float] | None = None
    clear_bpm_hint: bool = False


class Move(BaseModel):
    model_config = ConfigDict(extra="forbid")
    old_parent: int | None = None
    new_parent: int | None = None


class Alias(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alias: str = Field(min_length=1, max_length=80)


class Merge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    into: int


class Mapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = "tag"
    raw: str = Field(min_length=1, max_length=200)
    kind: Literal["genre", "ignore", "label"] = "genre"
    targets: list[int] = []


class TrackGenre(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(min_length=1, max_length=5000)
    genre_id: int
    verdict: Literal["accepted", "rejected"] | None
    fit: Literal["core", "borderline", "near"] | None = None


class Place(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_id: int
    genres: list[int] = Field(min_length=1, max_length=2)
    share: float = Field(0.5, gt=0, lt=1)


class Packed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: int
    name: str = Field(min_length=1, max_length=80)
    parents: list[int] = Field(default=[], max_length=20)
    bag: bool = False


class Word(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["tag", "discogs"]
    raw: str = Field(min_length=1, max_length=200)
    to: int | None


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    genres: list[Packed] = Field(min_length=1, max_length=1000)
    words: list[Word] = Field(default=[], max_length=2000)
    same: list[tuple[int, int]] = Field(default=[], max_length=200)


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid")
    other: int
    kind: Literal["influenced", "confused"]
    note: str | None = Field(default=None, max_length=1000)


class Address(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["same", "kind_of", "mix", "mine"]
    names: list[str] = Field(default=[], max_length=2)


def _run(fn: Callable[[], Any]) -> Any:
    with _errors():
        return fn()


def _change(conn: sqlite3.Connection, fn: Callable[[], Any]) -> tuple[Any, int]:
    """Runs a change of the tree. Also its number in the history, to undo it with; 0 if
    nothing changed."""
    before = genre_history.latest(conn)
    out = _run(fn)
    now = genre_history.latest(conn)
    return out, now if now > before else 0


@router.get("/genres")
def genre_tree(conn: Conn, layer: Layer = "shown") -> dict[str, Any]:
    return genres.tree_payload(conn, layer)


@router.post("/genres")
def genre_create(body: Annotated[NewGenre, Body()], conn: Conn) -> dict[str, int]:
    gid, step = _change(conn, lambda: genres.create(conn, body.name, body.parents, body.aliases))
    return {"id": gid, "step": step}


@router.get("/genres/unmapped")
def genre_unmapped(conn: Conn, source: str = "tag") -> list[dict[str, Any]]:
    return genres.unmapped(conn, source)


@router.get("/genres/suggestions")
def genre_suggestions(
    conn: Conn,
    genre_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    return genres.suggestion_items(conn, genre_id, limit, offset)


@router.get("/genres/suggestions/groups")
def genre_suggestion_groups(conn: Conn) -> list[dict[str, Any]]:
    return genres.suggestion_groups(conn)


@router.get("/genres/history")
def genre_steps(conn: Conn) -> list[dict[str, Any]]:
    return genre_history.history(conn)


@router.get("/genres/moments")
def genre_moments(conn: Conn) -> list[dict[str, Any]]:
    return genre_time.moments(conn)


@router.get("/genres/moments/{number}")
def genre_moment(number: int, request: Request) -> dict[str, Any]:
    """The genres as they were right after this step; 0: before the first one."""
    return _run(lambda: genre_time.at(app_paths(request).db_file, number))  # type: ignore[no-any-return]


@router.post("/genres/history/{number}/undo")
def genre_undo(number: int, conn: Conn) -> dict[str, Any]:
    return _run(lambda: genre_history.undo(conn, number))  # type: ignore[no-any-return]


@router.post("/genres/history/{number}/return")
def genre_return(number: int, conn: Conn) -> dict[str, Any]:
    """The tree as it was right after this step; 0: before the first one."""
    return _run(lambda: genre_history.back_to(conn, number))  # type: ignore[no-any-return]


@router.get("/genres/{gid}/stats")
def genre_stats(gid: int, conn: Conn, only: bool = False, layer: Layer = "shown") -> dict[str, Any]:
    return _run(lambda: genres.genre_stats(conn, gid, only, layer))  # type: ignore[no-any-return]


@router.get("/genres/{gid}")
def genre_get(gid: int, conn: Conn) -> dict[str, Any]:
    return _run(lambda: genres.genre_detail(conn, gid))  # type: ignore[no-any-return]


@router.patch("/genres/{gid}")
def genre_patch(gid: int, body: Annotated[GenreChange, Body()], conn: Conn) -> dict[str, int]:
    hint: tuple[float, float] | bool | None = (
        None if body.clear_bpm_hint else body.bpm_hint if body.bpm_hint else False
    )
    _, step = _change(
        conn,
        lambda: genres.update(
            conn, gid, name=body.name, description=body.description, bpm_hint=hint
        ),
    )
    return {"step": step}


@router.delete("/genres/{gid}")
def genre_delete(
    gid: int, conn: Conn, tracks: Annotated[Literal["up", "drop"], Query()] = "up"
) -> dict[str, int]:
    return {"step": _change(conn, lambda: genres.delete(conn, gid, tracks))[1]}


@router.post("/genres/{gid}/merge")
def genre_merge(gid: int, body: Annotated[Merge, Body()], conn: Conn) -> dict[str, int]:
    return {"step": _change(conn, lambda: genres.merge(conn, gid, body.into))[1]}


@router.post("/genres/{gid}/parents/{parent}")
def genre_add_parent(gid: int, parent: int, conn: Conn) -> dict[str, int]:
    return {"step": _change(conn, lambda: genres.add_parent(conn, gid, parent))[1]}


@router.delete("/genres/{gid}/parents/{parent}")
def genre_remove_parent(gid: int, parent: int, conn: Conn) -> dict[str, int]:
    return {"step": _change(conn, lambda: genres.remove_parent(conn, gid, parent))[1]}


@router.post("/genres/{gid}/move")
def genre_move(gid: int, body: Annotated[Move, Body()], conn: Conn) -> dict[str, int]:
    return {
        "step": _change(conn, lambda: genres.move(conn, gid, body.old_parent, body.new_parent))[1]
    }


@router.post("/genres/{gid}/aliases")
def genre_add_alias(gid: int, body: Annotated[Alias, Body()], conn: Conn) -> dict[str, int]:
    return {"step": _change(conn, lambda: genres.add_alias(conn, gid, body.alias))[1]}


@router.delete("/genres/{gid}/aliases")
def genre_remove_alias(gid: int, conn: Conn, alias: str) -> dict[str, int]:
    return {"step": _change(conn, lambda: genres.remove_alias(conn, gid, alias))[1]}


@router.put("/genres/{gid}/links")
def genre_link(gid: int, body: Annotated[Link, Body()], conn: Conn) -> dict[str, int]:
    """`gid` comes from `other`, or the two are often confused."""
    _, step = _change(conn, lambda: genres.set_link(conn, gid, body.other, body.kind, body.note))
    return {"step": step}


@router.delete("/genres/{gid}/links/{other}")
def genre_unlink(
    gid: int, other: int, conn: Conn, kind: Literal["influenced", "confused"]
) -> dict[str, int]:
    return {"step": _change(conn, lambda: genres.remove_link(conn, gid, other, kind))[1]}


@router.put("/genres/{gid}/address")
def genre_address_set(gid: int, body: Annotated[Address, Body()], conn: Conn) -> dict[str, int]:
    """Where others find this genre (D-128)."""
    say = genre_address.set_address
    return {"step": _change(conn, lambda: say(conn, gid, body.kind, body.names))[1]}


@router.delete("/genres/{gid}/address")
def genre_address_remove(gid: int, conn: Conn) -> dict[str, int]:
    return {"step": _change(conn, lambda: genre_address.remove(conn, gid))[1]}


@router.get("/record-bags")
def record_bags_draft(conn: Conn) -> dict[str, Any]:
    """A first idea of how the user's music could be packed (D-132). Changes nothing."""
    return record_bags.draft(conn)


@router.get("/record-bags/status")
def record_bags_status(conn: Conn) -> dict[str, Any]:
    return record_bags.status(conn)


@router.post("/record-bags")
def record_bags_apply(body: Plan, conn: Conn) -> dict[str, Any]:
    out, step = _change(conn, lambda: record_bags.apply(conn, body.model_dump()))
    return {**out, "step": step}


@router.get("/genre-map")
def genre_map(conn: Conn) -> list[dict[str, Any]]:
    return genres.mappings(conn)


@router.post("/genre-map")
def genre_map_set(body: Annotated[Mapping, Body()], conn: Conn) -> dict[str, int]:
    n, step = _change(
        conn, lambda: genres.set_mapping(conn, body.source, body.raw, body.targets, body.kind)
    )
    return {"changed": n, "step": step}


@router.post("/genre-map/preview")
def genre_map_preview(body: Annotated[Mapping, Body()], conn: Conn) -> dict[str, int]:
    n = _run(lambda: genres.preview_mapping(conn, body.source, body.raw, body.targets, body.kind))
    return {"changed": n}


@router.delete("/genre-map")
def genre_map_delete(conn: Conn, raw: str, source: str = "tag") -> dict[str, int]:
    n, step = _change(conn, lambda: genres.remove_mapping(conn, source, raw))
    return {"changed": n, "step": step}


@router.get("/tracks/{track_id}/genres")
def track_genres(track_id: int, conn: Conn) -> dict[str, Any]:
    if conn.execute("SELECT 1 FROM tracks WHERE id = ?", (track_id,)).fetchone() is None:
        raise HTTPException(404, f"No track {track_id}.")
    return genres.track_genres(conn, track_id)


@router.put("/tracks/genres")
def set_track_genres(body: Annotated[TrackGenre, Body()], conn: Conn) -> dict[str, int]:
    n = _run(
        lambda: genres.set_track_genre(conn, body.track_ids, body.genre_id, body.verdict, body.fit)
    )
    return {"changed": n}


@router.get("/genres-overview")
def genre_overview(conn: Conn) -> list[dict[str, Any]]:
    return genres.top_level_counts(conn)


@router.get("/genres-compare")
def genres_compare(conn: Conn) -> dict[str, Any]:
    return genres.compare_layers(conn)


@router.get("/genres-compare/songs")
def genres_compare_songs(conn: Conn, mine: int, world: int) -> list[dict[str, Any]]:
    """At most 200 songs, as the track list gives them."""
    some = genres.compare_songs(conn, mine, world)[:200]
    rows = conn.execute(
        f"SELECT {', '.join(LIST_COLUMNS)} FROM tracks WHERE id IN ({','.join('?' * len(some))})"
        " ORDER BY artist COLLATE NOCASE, title COLLATE NOCASE, id",
        some,
    )
    return [dict(r) for r in rows]


@router.get("/genre-space")
def genre_space_songs(conn: Conn, layer: Layer = "shown") -> dict[str, Any]:
    return genre_space.songs(conn, layer)


@router.put("/genre-space")
def genre_space_move(body: Annotated[Place, Body()], conn: Conn) -> dict[str, int]:
    move = genre_space.move
    return {"step": _change(conn, lambda: move(conn, body.track_id, body.genres, body.share))[1]}


@router.get("/genre-universe")
def genre_universe(conn: Conn, layer: Layer = "shown") -> dict[str, Any]:
    return genres.universe(conn, layer=layer)
