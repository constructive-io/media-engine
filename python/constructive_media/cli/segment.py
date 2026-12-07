"""media segment: a picture told apart into the ground it shows, by name, as shapes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

#: The colours the names are drawn in, in the order they were given.
COLOURS = ((96, 190, 92), (24, 110, 48), (205, 205, 205), (40, 130, 240), (236, 200, 128), (92, 92, 92),
           (230, 60, 200), (250, 130, 40), (110, 220, 220), (150, 100, 60))


def register(commands: Any) -> None:
    command = commands.add_parser(
        "segment", help="tell a picture apart into the ground it shows, by name, and write the shapes",
        description="Colour in a picture by the names it is given, with a model on this machine, and write the "
                    "patches of each name as GeoJSON polygons. Every name competes for every pixel, so name what "
                    "is to be told from what is wanted as well, and keep only what is wanted with --keep. With "
                    "--bbox, the corners of a picture taken from above, the shapes are placed on the map. As in "
                    "`media segment block.png --find \"grass lawn, trees, paved sidewalk, sand, road\" "
                    "--keep \"grass lawn, trees, sand\" --bbox=-122.419,37.7783,-122.4162,37.7805 --tile 400 "
                    "--out block.geojson`.",
    )
    command.add_argument("image", help="a picture")
    command.add_argument("--find", required=True, metavar="NAMES",
                         help="what to tell apart, by name, with commas between")
    command.add_argument("--keep", metavar="NAMES", help="the names whose shapes are written (default: all of them)")
    command.add_argument("--bbox", metavar="W,S,E,N",
                         help="the picture's corners in degrees: west, south, east, north; shapes are then placed "
                              "in longitude and latitude, not as shares of the picture. Written with an equals sign "
                              "where west is below zero: --bbox=-122.419,37.7783,-122.4162,37.7805")
    command.add_argument("--tile", type=int, metavar="PIXELS",
                         help="look at the picture in overlapping squares this many pixels a side, for a large "
                              "picture with small things in it (default: the whole picture at once)")
    command.add_argument("--confidence", type=float, default=0.3,
                         help="the least well a name may fit a pixel (default %(default)s)")
    command.add_argument("--cell", type=int, default=8, metavar="PIXELS",
                         help="the side of the squares the shapes are drawn from (default %(default)s)")
    command.add_argument("--smallest", type=float, default=6.0, metavar="CELLS",
                         help="patches and holes of fewer cells than this are left out (default %(default)s)")
    command.add_argument("--out", metavar="FILE", help="where to write the GeoJSON (default: printed)")
    command.add_argument("--picture", metavar="FILE", help="also write the picture with each name's ground coloured in")
    command.add_argument("--adapter", help="the segmentation adapter to use")
    command.set_defaults(run=run)


def run(arguments: argparse.Namespace) -> int:
    from ..detection.words import names
    from ..segmentation import SegmentationError, segmenter, shapes

    find = names(arguments.find)
    if not find:
        raise SegmentationError("--find takes the names to tell apart, with commas between")
    keep = names(arguments.keep) or find
    unknown = [name for name in keep if name not in find]
    if unknown:
        raise SegmentationError(f"--keep names what --find does not: {', '.join(unknown)}")
    bbox = None
    if arguments.bbox:
        try:
            bbox = [float(value) for value in arguments.bbox.split(",")]
        except ValueError:
            bbox = []
        if len(bbox) != 4:
            raise SegmentationError(f"--bbox is west,south,east,north in degrees, not {arguments.bbox!r}")
    if not Path(arguments.image).is_file():
        raise SegmentationError(f"no picture at {arguments.image}")
    made = [Path(target).resolve() for target in (arguments.out, arguments.picture) if target]
    if Path(arguments.image).resolve() in made or len(set(made)) < len(made):
        raise SegmentationError("--out and --picture are files of their own: not the picture, and not each other")
    chosen = segmenter(arguments.adapter)
    told = chosen.segment(Path(arguments.image), find, arguments.tile)
    labels = told.labels(arguments.confidence)
    collection = shapes.geojson(labels, told.names, cell=arguments.cell, smallest=arguments.smallest, bbox=bbox)
    collection["features"] = [one for one in collection["features"] if one["properties"]["name"] in keep]
    collection["model"] = chosen.model
    if arguments.picture:
        _coloured(arguments.image, labels, arguments.picture)
    written = json.dumps(collection, ensure_ascii=False)
    if arguments.out:
        Path(arguments.out).write_text(written + "\n", encoding="utf-8")
        report = sys.stdout
    else:
        print(written)
        report = sys.stderr
    for name in keep:
        mine = [one["properties"] for one in collection["features"] if one["properties"]["name"] == name]
        covered = sum(one["share"] for one in mine)
        size = f", {sum(one['area_m2'] for one in mine):,.0f} m2" if bbox else ""
        print(f"  {name}: {len(mine)} patches, {covered:.1%} of the picture{size}", file=report)
    if arguments.out:
        print(f"{arguments.out}: {len(collection['features'])} shapes, told apart by {chosen.name} ({chosen.model})")
    return 0


def _coloured(image: str, labels: Any, target: str) -> None:
    import numpy as np
    from PIL import Image

    with Image.open(image) as opened:
        picture = opened.convert("RGB")
    paint = np.asarray(picture).copy()
    for label in range(int(labels.max()) + 1):
        paint[labels == label] = COLOURS[label % len(COLOURS)]
    Image.blend(picture, Image.fromarray(paint), 0.55).save(target)
