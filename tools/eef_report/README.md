# Derived EEF reports

Reports, figures (SVG) and tables (CSV) made from preserved evidence, offline. The shared EEF kit is not changed, and
original evidence is only read: a source that differs from its checksum stops the extraction.

```sh
python -m tools.eef_report extract --evidence ~/.pdr/evidence --github SNAPSHOT --out DIR/facts   # needs the originals
python -m tools.eef_report report --facts DIR/facts --out DIR                                     # from the committed facts
python -m tools.eef_report fixture --out DIR/fixture                                              # the simulated run
python -m tools.eef_report png --dir DIR --out PNG_DIR      # pip install -r tools/eef_report/requirements-png.txt
python -m tools.eef_report verify --dir DIR/v0.8.0-rc.7     # HTML, SVG, PNG, CSV and the contract document agree
python -m tools.eef_report package --dir DIR --out FILE.zip # refuses anything the sanitizer would change
```

- `attempts.json`: which files belong to each attempt, with the cause and correction from its record.
- `extract.py`, `cicd.py`: originals to facts. `cec.py`: the derived `pdr.cec/1.0` document.
- `svg.py`: one width, type scale and palette. A label that leaves the canvas or covers another raises an error.
- `figures.py`, `page.py`: the figures and the HTML, without scripts or external references.

The GitHub snapshot is `runs.csv`, `prs.json`, `jobs/<run>.json` and `approvals/<run>.json`, taken with read-only `gh api`
calls. A figure is drawn only from a recorded value: a missing value is written as missing, never as zero. After a change to
the generator, raise `VERSION`, run `report` and `fixture` again, and commit the result; a test compares them.
