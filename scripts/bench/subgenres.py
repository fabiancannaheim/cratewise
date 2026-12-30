# /// script
# requires-python = "==3.12.*"
# dependencies = ["numpy", "torch>=2.6", "huggingface-hub"]
# ///
"""LAION's ready-made classifier for 497 subgenres against the yardstick (docs/BENCHMARK_GENRES.md).

    uv run scripts/bench/subgenres.py DB VECTORS

It works on the vectors of CLAP2-M, so listen.py must have made clap2-m.npz in VECTORS. Its
names are looked up among the user's genres and their other names; nothing is learned.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path

import numpy as np
import torch
from huggingface_hub import hf_hub_download

REPO = "laion/clap2m-497-subgenre-classifier"
VERSION = "1b78641a5c072a601f3dc188e525fea853bd787d"  # the one that was looked at


def plain(name: str) -> str:
    return re.sub(r"[^\w]+|_+", " ", name.casefold().replace("&", " and ")).strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db", type=Path)
    ap.add_argument("vectors", type=Path)
    a = ap.parse_args()
    labels = json.loads(
        Path(hf_hub_download(REPO, "label_map_497.json", revision=VERSION)).read_text("utf-8")
    )
    slugs: list[str] = labels["slugs"]
    kept = torch.load(
        hf_hub_download(REPO, "clap2m_subgenre497_cce_frozen_mlp.pt", revision=VERSION),
        weights_only=True,
    )
    weights = {k.removeprefix("net."): v.float() for k, v in kept["mlp_state"].items()}
    net = torch.nn.Sequential(
        torch.nn.LayerNorm(640), torch.nn.Linear(640, 1024), torch.nn.GELU(), torch.nn.Dropout(),
        torch.nn.Linear(1024, 512), torch.nn.GELU(), torch.nn.Dropout(),
        torch.nn.Linear(512, len(slugs)),
    )  # fmt: skip
    net.load_state_dict(weights)
    net.eval()

    conn = sqlite3.connect(f"{a.db.resolve().as_uri()}?mode=ro", uri=True)
    mine = {plain(n): g for g, n in conn.execute("SELECT id, name FROM genres")}
    for g, n in conn.execute("SELECT genre_id, alias FROM genre_aliases"):
        mine.setdefault(plain(n), g)
    known = np.array([mine.get(plain(s), 0) for s in slugs])
    wider: dict[int, set[int]] = {}
    for up, down in conn.execute("SELECT ancestor_id, descendant_id FROM genre_closure"):
        wider.setdefault(down, set()).add(up)

    with np.load(a.vectors / "clap2-m.npz") as z:
        at = {int(t): i for i, t in enumerate(z["ids"])}
        x = torch.from_numpy(z["vectors"][:, 0].astype(np.float32))
    said = [
        r
        for r in conn.execute(
            "SELECT k.track_id, y.genre_id, y.second_id FROM yardstick y JOIN kept_songs k"
            " ON k.id = y.song_id WHERE y.genre_id IS NOT NULL AND y.why != 'again'"
            " AND k.track_id IS NOT NULL"
        )
        if r[0] in at
    ]
    with torch.inference_mode():
        out = net(x[[at[r[0]] for r in said]]).numpy()
    names = len({g for g in known if g})
    print(f"{names} of the user's {len(set(mine.values()))} genres are among its {len(slugs)}")
    can = np.array([bool({r[1], r[2]} & set(known.tolist()) - {None}) for r in said])
    print(f"{len(said)} answers, {can.sum()} of a genre it knows by name")

    first = known[out.argmax(1)]
    only = np.where(known > 0, out, -np.inf)
    order = known[np.argsort(-only, axis=1)]
    right = np.array([g in (r[1], r[2]) for g, r in zip(first, said, strict=True)])
    asked = np.array([o[0] in (r[1], r[2]) for o, r in zip(order, said, strict=True)])
    three = np.array([bool(set(o[:3]) & {r[1], r[2]}) for o, r in zip(order, said, strict=True)])
    near = np.array(
        [o[0] in wider.get(r[1], set()) or r[1] in wider.get(int(o[0]), set())
         for o, r in zip(order, said, strict=True)]
    )  # fmt: skip
    for text, hit in (
        ("first choice of all 497", right),
        ("first choice among the user's genres", asked),
        ("one of the first three of them", three),
        ("first choice same, wider or narrower", near | asked),
    ):
        print(f"  {text:38} {hit.mean():6.1%}   where it knows the genre {hit[can].mean():6.1%}")


if __name__ == "__main__":
    main()
