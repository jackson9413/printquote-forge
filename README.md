# Print Quote Forge

A local-first quoting and capacity workbench for 3D print jobs. Load an STL,
paste the job brief, and you get a real print time computed from the geometry,
a cost breakdown built from your own rates, a lead time that knows about your
queue, a price ladder with the volume break points, and about sixty findings
that explain what would quietly cost you money.

No API keys, no network calls, no LLM. The mesh maths, the slicing, the
costing and the rules all run in this repository.

## What it does

- **Reads the model.** Binary and ASCII STL. Signed volume, surface area,
  bounding box, watertight and manifold checks, degenerate faces, disconnected
  shells, and the area of the faces that hang over the bed and need supports.
- **Slices it for real.** The engine cuts the model at up to 60 heights and
  measures each cross section (area and perimeter). The print time comes from
  the real path length per layer, not from a rule of thumb.
- **Costs the job.** Filament by the gram from the real part volume plus
  supports and purge, machine time from the real print time, setup amortised
  over the order, finishing labour, packaging, shipping, waste, payment fees
  and your margin.
- **Plans the lead time.** Machine hours, queue, daily capacity, finishing
  days and transit give a ship date, which is compared with the date you
  promised.
- **Scores the quote.** A 0-100 score across five axes with structural caps
  that stop a quote looking healthy by skipping the hard part.
- **Finds the problems.** Every finding carries the evidence that triggered
  it, why it matters and a concrete fix.

## Why it matters

A print shop that quotes by eye has two failure modes. It quotes too low,
because nobody priced the setup, the queue or the failed first layer, and it
quotes too high, because nobody worked out that four copies fit in one build.
Both come from the same place: the numbers are guessed rather than computed.

Print Quote Forge computes them. The geometry is measured, the layers are
counted, the material is weighed on paper to the gram, and the date is
derived from the hours the shop actually has. Then it tells you the ten
things that are most likely to make the job late, unprofitable or impossible
to print at all.

## Quick start

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    python3 run.py

Then open http://127.0.0.1:5000 in a browser.

## The job brief

The brief is plain text with bracketed sections and pipe separated keys. Every
key has aliases (Qty, Quantity, Parts and Units all work), and anything you
leave out falls back to a documented default that the review flags as assumed.

    [Meta]
    Job name | L bracket 80mm
    Customer | Northline Fabrication
    Quantity | 25
    Material | PLA
    Color | black
    Infill pct | 25
    Layer height mm | 0.2
    Due date | 2026-12-20

    [Machine]
    Machine | Bambu X1C
    Hourly rate | 12
    Build volume mm | 256,256,256
    Setup minutes | 8
    Available hours per day | 16
    Queue hours ahead | 6

    [Costs]
    Material price per kg | 22
    Labor hourly | 28
    Packaging each | 0.80
    Shipping each | 4.50
    Margin pct | 35
    Payment fee pct | 3
    Waste pct | 6
    Postprocess minutes each | 5
    Postprocess days | 1
    Shipping days | 3

    [Part]
    Width mm | 80
    Depth mm | 60
    Height mm | 60
    Notes | Black PLA bracket, 6mm walls

If you load an STL, the model answers the geometry questions and the [Part]
block becomes optional. If you do not load a model, the [Part] block needs the
dimensions, and the engine will say so.

Sections: [Meta], [Machine], [Costs], [Part], [Finishing].

## How the numbers are computed

Everything is computed locally, and every estimate states its assumption.

- **Geometry.** The signed volume comes from the divergence theorem over the
  triangles, the area from the cross products. Watertightness is an edge
  census: every edge must be used by exactly two triangles, once in each
  direction.
- **Slicing.** The model is cut at up to 60 planes. Each cross section gives
  an area and a perimeter; the perimeter is the shell path and the area drives
  the infill. The print time is the real extruded length per layer at your
  speed, plus a layer overhead and travel, plus a first layer at 2.5 times
  the normal layer, plus a minute of cooldown.
- **Material.** Shell volume plus infill volume plus the solid top and bottom
  layers, plus supports estimated from the overhang area, plus a purge. Then
  grams from the material density, and cost from your price per kilo.
- **Cost.** Machine cost is print hours times your hourly rate. Setup is
  charged once and amortised over the order, so the price ladder falls
  naturally as quantity rises. The price is the cost divided by one minus
  (margin plus payment fee), so the fee is never quietly eaten by the margin.
- **Lead time.** Machine hours for the whole order, plus the queue, divided
  by the hours available a day, plus finishing days, plus transit. That ship
  date is compared with the due date in the brief.
- **Accuracy.** The time and material figures are estimates, as any pre-slice
  estimate is. They are built from the actual geometry rather than from a
  bounding box, so they land close, and they are honest about the layer,
  nozzle, speed, perimeter and infill settings they assume.

## Scoring

Five axes, weighted by the review profile:

| Axis | General | What it measures |
| --- | --- | --- |
| Printability | 30% | Can this model actually be printed as quoted |
| Cost integrity | 25% | Does the price cover the real cost |
| Capacity and lead time | 20% | Can the shop make it on the date |
| Material and finish | 15% | Material, supports, temperatures, finishing |
| Quality of the brief | 10% | Is the brief complete enough to quote |

Profiles: general, production_run, rush_job, prototype, cost_floor,
quality_finish.

Structural caps stop a quote from scoring well by skipping the hard part. A
model that is not watertight caps printability at 30 and the whole review at
45. A part larger than the build volume caps the review at 30. No machine
rate caps the review at 55. A date more than a week late caps it at 50. Any
critical finding caps it at 45.

Verdicts: ready_to_quote (90+), quote_with_notes (75+), revise_the_quote
(60+), not_ready (below 60).

## The rules

Around sixty rules in five areas, each with evidence, why it matters and a
fix:

- **Model.** Not watertight, non-manifold edges, inconsistent winding, inside
  out, degenerate faces, larger than the build volume, a feature thinner than
  the nozzle, tall and thin parts, heavy overhangs, a small footprint, several
  shells in one file, and models exported in the wrong units.
- **Print settings.** Layer height below what the material bonds at, coarse
  layers on a finished part, zero infill, very high infill, too few perimeters.
- **Cost.** No machine rate, no material, no filament price, a price below
  cost, a thin margin, an absurd margin, shipping dominating the price, unpaid
  finishing labour, a missing labour rate, an underpriced machine hour or
  spool, an order below the shop minimum, no waste allowance, a volume
  discount left on the table, a single part order, no quantity.
- **Capacity.** No due date, a date in the past, a date that cannot be met,
  no machine capacity stated, more than a week of machine time, a queue that
  is not counted, copies that could be batched into one build, transit that is
  not in the lead time, a date with no slack.
- **Material and finish.** Materials that need an enclosure, a nozzle
  temperature below the material, supports switched off on a part that needs
  them, resin without wash and cure time, no brim on a small footprint, an
  uncosted colour change, TPU printed at rigid speeds, no finish requirement,
  no colour on a multi part order.
- **Brief.** No job name, no customer, an empty cost block, an empty machine
  block.

## Exports

- Markdown quote (scorecard, model, plan, cost breakdown, price ladder,
  capacity, checklist, findings)
- JSON
- Findings CSV
- Cost lines CSV
- Price ladder CSV
- Bench job card (plain text: settings, cost and the date to print by)

## HTTP API

    GET  /api/health
    GET  /api/profiles
    GET  /api/axes
    GET  /api/materials
    GET  /api/machines
    GET  /api/samples
    GET  /api/samples/<id>
    POST /api/mesh        {"stl_base64": "..."}
    POST /api/quote       {"brief": "...", "profile": "general", "stl_base64": "..."}
    POST /api/export      {"brief": "...", "format": "md"}
    GET  /api/quotes
    POST /api/quotes      {"brief": "...", "stl_base64": "...", "rating": 5}
    GET  /api/quotes/<id>
    DELETE /api/quotes/<id>
    POST /api/quotes/<id>/rating  {"rating": 4}

## Command line

    python3 -m printquote.cli samples
    python3 -m printquote.cli sample bracket_batch
    python3 -m printquote.cli sample bracket_batch --format card
    python3 -m printquote.cli quote --brief job.txt --stl part.stl --format md
    python3 -m printquote.cli quote --brief job.txt --profile rush_job

## Samples

Six built-in jobs, each with a generated model:

| Sample | What it shows |
| --- | --- |
| bracket_batch | A complete brief. The control case: 100/100, no findings |
| rush_prototype | One part, a long queue and a date two days out |
| hook_run | Sixty hook caps whose flange hangs over the bed with supports off |
| metre_export | A two metre bracket exported at the wrong scale |
| open_shell | A mesh with a missing face and a brief missing its rates |
| volume_batch | Two hundred gears with a thin margin and shipping in the price |

## Tech stack

Python 3 with Flask for the API and the web app, SQLite for the saved quote
log, vanilla HTML, CSS and JavaScript for the front end, and the standard
library for everything else: the STL parser, the mesh analysis, the slicing,
the costing and the rules. One dependency: Flask.

## Tests

    python3 -m unittest discover -s tests -v

65 tests: the STL parser and mesh maths, the brief parser, the costing and
the rules, the HTTP API, the front end contract, and a runtime test that
executes the real front end script against a DOM stub in Node and renders a
quote through it (skipped when Node is not installed).

## Privacy

Everything happens on your machine. The model, the brief and the quote never
leave the box. The saved quote log is a local SQLite file you can delete.

## License

MIT. See LICENSE.
