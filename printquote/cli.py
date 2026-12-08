"""Command line interface for Print Quote Forge."""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys

from .engine import PROFILE_LABELS, PROFILES, build_quote
from .exporters import cost_lines_csv, findings_csv, job_card, price_ladder_csv, to_json, to_markdown
from .samples import get_sample, sample_list
from .stl import Mesh, MeshError


def _load_mesh(path):
    with open(path, "rb") as handle:
        data = handle.read()
    return Mesh.from_bytes(data, name=os.path.basename(path))


def _render(quote, fmt):
    if fmt == "json":
        return to_json(quote)
    if fmt == "findings_csv":
        return findings_csv(quote)
    if fmt == "cost_csv":
        return cost_lines_csv(quote)
    if fmt == "ladder_csv":
        return price_ladder_csv(quote)
    if fmt == "card":
        return job_card(quote)
    return to_markdown(quote)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="printquote", description="Quote a 3D print job from a brief and a model."
    )
    sub = parser.add_subparsers(dest="command")

    quote_parser = sub.add_parser("quote", help="quote a job brief")
    quote_parser.add_argument("--brief", help="path to the job brief text file")
    quote_parser.add_argument("--stl", help="path to an STL model")
    quote_parser.add_argument("--profile", default="general", choices=sorted(PROFILES))
    quote_parser.add_argument(
        "--format", default="md", choices=["md", "json", "findings_csv", "cost_csv", "ladder_csv", "card"]
    )

    sample_parser = sub.add_parser("sample", help="quote one of the built-in samples")
    sample_parser.add_argument("id", help="sample id")
    sample_parser.add_argument("--profile", default="general", choices=sorted(PROFILES))
    sample_parser.add_argument(
        "--format", default="md", choices=["md", "json", "findings_csv", "cost_csv", "ladder_csv", "card"]
    )

    sub.add_parser("samples", help="list the built-in samples")
    sub.add_parser("profiles", help="list the review profiles")

    args = parser.parse_args(argv)

    if args.command == "samples":
        for sample in sample_list():
            print("%-16s %s - %s" % (sample["id"], sample["title"], sample["summary"]))
        return 0

    if args.command == "profiles":
        for key in sorted(PROFILES):
            print("%-16s %s" % (key, PROFILE_LABELS[key]))
        return 0

    if args.command == "sample":
        data = get_sample(args.id)
        if not data:
            print("unknown sample: %s" % args.id, file=sys.stderr)
            return 2
        mesh = Mesh.from_bytes(base64.b64decode(data["stl_base64"]), name=data["title"])
        quote = build_quote(data["brief"], mesh=mesh, profile=args.profile)
        print(_render(quote, args.format))
        return 0

    if args.command == "quote":
        brief_text = ""
        if args.brief:
            with open(args.brief, "r") as handle:
                brief_text = handle.read()
        else:
            brief_text = sys.stdin.read()
        mesh = None
        if args.stl:
            try:
                mesh = _load_mesh(args.stl)
            except (MeshError, IOError) as error:
                print("could not read the model: %s" % error, file=sys.stderr)
                return 2
        quote = build_quote(brief_text, mesh=mesh, profile=args.profile)
        if args.format == "json":
            print(_render(quote, args.format))
        else:
            print(_render(quote, args.format))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
